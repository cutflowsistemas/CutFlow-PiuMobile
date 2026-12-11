"""Rotas de backup, módulos e licença: só da própria máquina, senha nunca sai, restauro limpa os caches,
modo compilado só carrega pacote assinado e licenciado. Chave de teste gerada aqui (NEST_PUBKEY_TEST)."""

import base64
import contextlib
import datetime
import http.client
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
os.environ.setdefault("NEST_DATA", tempfile.mkdtemp(prefix="nest-rotas-"))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from http.server import ThreadingHTTPServer

import assinatura
import backup
import licenca
import modpack
import _remoto
import server

SENHA = "Senha-Secreta-xyz-981"
API = "STATIC = ('demo.js',)\nPAGE = ('demo.js',)\n\ndef handle(method, rest, body, ctx):\n    return {'ok': True}\n"
LAN = (server.lan_addresses() or [None])[0]


def limpar_caches():
    for c in (server._LOCAL_MODS, server._VERIF, server._LIC, server._AVISOS, server.DOC_REVS, server._REV_CACHE):
        c.clear()
    server.BACKUP_LAST = None


class Base(unittest.TestCase):
    host = "127.0.0.1"

    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer((cls.host, 0), server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        server.NET_ON = False
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        self.priv = Ed25519PrivateKey.generate().private_bytes_raw()
        self.tmp = Path(tempfile.mkdtemp(prefix="nest-rotas-"))
        self.data, self.mods, self.dest = self.tmp / "data", self.tmp / "modulos", self.tmp / "destino"
        for d in (self.data, self.mods, self.dest):
            d.mkdir()
        env = {"NEST_DATA": str(self.data), "NEST_LOCAL_DIR": str(self.mods),
               assinatura.ENV_TESTE: assinatura.publica_de(self.priv).hex()}
        self._env = mock.patch.dict(os.environ, env)
        self._env.start()
        for k in ("NEST_MODULES", "NEST_LICENSE", "NEST_LOCAL"):
            os.environ.pop(k, None)
        limpar_caches()
        self._bytecode = sys.dont_write_bytecode

    def tearDown(self):
        self._env.stop()
        limpar_caches()
        sys.dont_write_bytecode = self._bytecode

    def req(self, method, path, body=None, headers=None, raw=None):
        c = http.client.HTTPConnection(self.host, self.port, timeout=30)
        try:
            c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            h = {"Host": "127.0.0.1:%d" % self.port}
            h.update(headers or {})
            raw = raw if body is None else json.dumps(body).encode()
            if raw is not None:
                h.update({"Content-Type": "application/json", "Content-Length": str(len(raw))})
            for k, v in h.items():
                c.putheader(k, v)
            c.endheaders(raw)
            r = c.getresponse()
            return r.status, r.read()
        finally:
            c.close()

    def get(self, path, **kw):
        return self.req("GET", path, **kw)

    def post(self, path, body=None, **kw):
        return self.req("POST", path, {} if body is None else body, **kw)

    def ok(self, resp):
        st, raw = resp
        self.assertEqual(st, 200, raw)
        return json.loads(raw)

    def pacote(self, nome="demo", versao="1.0", api=API):
        src = self.tmp / "src" / nome
        src.mkdir(parents=True, exist_ok=True)
        (src / "api.py").write_text(api, encoding="utf-8")
        (src / "demo.js").write_text("console.log(%r)\n" % versao, encoding="utf-8")
        out = self.tmp / ("%s-%s.cfmod" % (nome, versao))
        modpack.empacotar(src, self.priv, versao, out)
        return out

    def instalar(self, pkg):
        return self.post("/api/modulos/instalar", {"nome_arquivo": pkg.name, "dados": base64.b64encode(pkg.read_bytes()).decode()})

    def licenca(self, modulos=("demo",), chave=None):
        dados = {"cliente": "Marcenaria X", "maquina": licenca.codigo_maquina(), "modulos": list(modulos),
                 "validade": (datetime.date.today() + datetime.timedelta(days=30)).isoformat()}
        return licenca.emitir(dados, chave or self.priv).encode()


class BackupRoutes(Base):
    def config(self, **kw):
        body = {"auto": False, "intervalo_h": 24, "manter": 5, "destino": str(self.dest), "senha": SENHA}
        body.update(kw)
        return self.post("/api/backup/config", body)

    def test_config_agora_lista_e_restaurar(self):
        out = self.ok(self.config())
        self.assertEqual(out["config"]["destino"], str(self.dest.resolve()))
        self.assertTrue(out["config"]["tem_senha"])
        self.assertEqual((out["arquivos"], out["ultimo"]), ([], None))
        self.assertNotIn(SENHA, (self.data / "backup.json").read_text(encoding="utf-8"))
        # senha ausente ou "" mantém a guardada
        self.assertTrue(self.ok(self.config(senha="", manter=3))["config"]["tem_senha"])
        body = self.config()
        self.assertTrue(self.ok(self.post("/api/backup/config", {k: v for k, v in json.loads(body[1])["config"].items()
                                                                  if k != "tem_senha"}))["config"]["tem_senha"])

        self.assertEqual(self.ok(self.post("/api/project/p1", {"parts": [], "files": [], "nome": "A"})), {"ok": True, "rev": 1})
        arq = self.ok(self.post("/api/backup/agora"))["arquivo"]   # senha guardada
        self.assertRegex(arq, backup.FILE_RE)
        self.assertEqual([b["arquivo"] for b in self.ok(self.get("/api/backup"))["arquivos"]], [arq])
        for nome in ("B", "C"):
            rev = json.loads(self.get("/api/project/p1")[1])["rev"]
            self.ok(self.post("/api/project/p1", {"parts": [], "files": [], "nome": nome, "rev": rev}))
        watch = {"tab": "aaaaaaaa-1111", "watch": {"kind": "project", "id": "p1"}}
        self.assertEqual(self.ok(self.post("/api/presence", watch))["watchRev"], 3)

        self.assertEqual(self.post("/api/backup/restaurar", {"arquivo": arq, "senha": "errada"})[0], 400)
        out = self.ok(self.post("/api/backup/restaurar", {"arquivo": arq, "senha": SENHA}))
        self.assertTrue(out["ok"])
        self.assertRegex(out["antes"], r"^antes-restaurar-[\d-]+$")   # só o nome da pasta
        self.assertTrue((self.data / "backups" / out["antes"]).is_dir())
        # o GET e o watchRev veem os dados restaurados, não a cópia em memória
        doc = json.loads(self.get("/api/project/p1")[1])
        self.assertEqual((doc["nome"], doc["rev"]), ("A", 1))
        self.assertEqual(self.ok(self.post("/api/presence", watch))["watchRev"], 1)

    def test_fiscal_com_problema_o_backup_sai_sem_ele_e_avisa(self):
        self.ok(self.config())
        self.ok(self.post("/api/history", {"kind": "nota", "detail": {}}))
        self.assertIsNone(self.ok(self.post("/api/backup/agora"))["aviso"])
        for p in self.dest.iterdir():
            p.unlink()
        (self.data / "fiscal.db").write_bytes(b"lixo" * 1000)
        out = self.ok(self.post("/api/backup/agora"))
        self.assertTrue(out["arquivo"].endswith("-sem-fiscal.cfbak"), out)
        self.assertIn("ficou de fora", out["aviso"])
        self.assertEqual([(b["arquivo"], b["sem_fiscal"]) for b in self.ok(self.get("/api/backup"))["arquivos"]],
                         [(out["arquivo"], True)])
        self.ok(self.post("/api/backup/restaurar", {"arquivo": out["arquivo"], "senha": SENHA}))
        self.assertEqual((self.data / "fiscal.db").read_bytes(), b"lixo" * 1000)

    def test_backup_automatico_sem_o_fiscal_avisa_uma_vez_no_registro(self):
        self.ok(self.config(auto=True, intervalo_h=24))
        self.ok(self.post("/api/history", {"kind": "nota", "detail": {}}))
        (self.data / "fiscal.db").write_bytes(b"lixo" * 1000)
        agora = time.time()
        self.assertTrue(server.backup_tick(agora))
        ultimo = self.ok(self.get("/api/backup"))["ultimo"]
        self.assertEqual((ultimo["ok"], ultimo["erro"]), (True, None))
        self.assertIn("ficou de fora", ultimo["aviso"])
        self.assertTrue(server.backup_tick(agora + 25 * 3600))   # o mesmo problema não enche o registro
        registro = (self.data / "logs" / "server.log").read_text(encoding="utf-8")
        self.assertEqual(registro.count("backup automático sem o Fiscal:"), 1)
        (self.data / "fiscal.db").unlink()   # resolvido: o aviso some
        self.assertTrue(server.backup_tick(agora + 50 * 3600))
        self.assertIsNone(self.ok(self.get("/api/backup"))["ultimo"]["aviso"])

    def test_restaurar_limpa_sessoes(self):
        self.ok(self.config())
        self.ok(self.post("/api/history", {"kind": "nota", "detail": {}}))   # backup sem nenhum dado é recusado
        arq = self.ok(self.post("/api/backup/agora", {"senha": SENHA}))["arquivo"]
        tok = _remoto.token("10.0.0.5")
        self.assertTrue(server.session_info("%s=%s" % (server.COOKIE, tok)))
        self.ok(self.post("/api/backup/restaurar", {"arquivo": arq, "senha": SENHA}))
        self.assertIsNone(server.session_info("%s=%s" % (server.COOKIE, tok)))

    def test_restaurar_so_nome_da_lista(self):
        self.ok(self.config())
        arq = self.ok(self.post("/api/backup/agora"))["arquivo"]
        fora = self.tmp / "outro"
        fora.mkdir()
        (fora / arq).write_bytes((self.dest / arq).read_bytes())
        for nome in ("../outro/" + arq, str(fora / arq), "cutflow-2020-01-01-000000.cfbak", "..", "", None, ["x"], {"a": 1},
                     "..\\outro\\" + arq, arq + "\x00"):
            st, raw = self.post("/api/backup/restaurar", {"arquivo": nome, "senha": SENHA})
            self.assertEqual(st, 400, (nome, raw))
        self.assertEqual(self.post("/api/backup/restaurar", {"arquivo": arq})[0], 400)   # sem senha

    def test_destino_invalido(self):
        for d in ("relativa/pasta", str(self.tmp / "nao-existe"), str(ROOT), str(ROOT / "tests"), str(self.data)):
            st, raw = self.config(destino=d)
            self.assertEqual(st, 400, (d, raw))
        self.assertEqual(self.config(destino=7)[0], 400)
        self.assertEqual(self.config(manter=0)[0], 400)
        self.assertEqual(self.config(auto=True, destino="")[0], 400)
        self.assertEqual(self.post("/api/backup/agora", {"senha": SENHA})[0], 400)   # nada configurado
        self.assertEqual(self.req("POST", "/api/backup/config", raw=b"{x}")[0], 400)
        self.assertEqual(self.req("POST", "/api/backup/config", raw=b"[]")[0], 400)

    def test_senha_nunca_aparece(self):
        out, err = io.StringIO(), io.StringIO()
        bodies = []
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            for resp in (self.config(), self.post("/api/backup/agora", {"senha": SENHA}), self.get("/api/backup"),
                         self.post("/api/backup/restaurar", {"arquivo": "x", "senha": SENHA}),
                         self.post("/api/backup/agora", {"senha": SENHA + "\ud800"}),
                         self.config(intervalo_h="x", senha=SENHA)):
                bodies.append(resp[1])
            arq = json.loads(bodies[1])["arquivo"]
            bodies.append(self.post("/api/backup/restaurar", {"arquivo": arq, "senha": SENHA + "!"})[1])
            self.ok(self.config(auto=True, senha=SENHA))
            (self.dest / arq).unlink()
            server.backup_tick()
            bodies.append(self.get("/api/backup")[1])
        logs = (self.data / "logs" / "server.log").read_text(encoding="utf-8") if (self.data / "logs" / "server.log").exists() else ""
        for text in bodies + [out.getvalue().encode(), err.getvalue().encode(), logs.encode(),
                              (self.data / "backup.json").read_bytes()]:
            self.assertNotIn(SENHA.encode(), text)

    def test_backup_automatico(self):
        for i in (1, 2, 3):   # antigos: a poda deve deixar só `manter`
            (self.dest / ("cutflow-2020-01-0%d-000000.cfbak" % i)).write_bytes(b"x")
        self.assertFalse(server.backup_tick())   # desligado
        self.ok(self.config(auto=True, intervalo_h=24, manter=2))
        self.assertTrue(server.backup_tick())
        nomes = [b["arquivo"] for b in backup.listar(self.dest)]
        self.assertEqual(len(nomes), 2)
        self.assertEqual(nomes[1], "cutflow-2020-01-03-000000.cfbak")
        self.assertFalse(server.backup_tick())   # acabou de gravar: espera o intervalo
        self.assertTrue(server.backup_tick(time.time() + 25 * 3600))
        ultimo = self.ok(self.get("/api/backup"))["ultimo"]
        self.assertEqual((ultimo["ok"], ultimo["erro"]), (True, None))
        for p in self.dest.iterdir():
            p.unlink()
        self.dest.rmdir()   # pen drive tirado
        self.assertFalse(server.backup_tick())
        ultimo = self.ok(self.get("/api/backup"))["ultimo"]
        self.assertFalse(ultimo["ok"])
        self.assertIn("não encontrada", ultimo["erro"])


class ModuleRoutes(Base):
    def test_instalar_listar_remover(self):
        out = self.ok(self.instalar(self.pacote(versao="1.2")))
        self.assertEqual(out, {"nome": "demo", "versao": "1.2"})
        self.assertTrue(modpack.verificar_instalado(self.mods / "demo"))
        self.assertEqual(list((self.mods / "pendentes").iterdir()), [])   # temporário apagado
        os.environ["NEST_LOCAL"] = "1"
        out = self.ok(self.get("/api/modulos"))
        self.assertFalse(out["compilado"])
        self.assertEqual(out["modulos"], [{"nome": "demo", "versao": None, "ok": True}])
        self.assertIn("maquina", out["licenca"])
        self.assertEqual(self.ok(self.post("/api/modulos/remover", {"nome": "demo"})), {"ok": True})
        self.assertFalse((self.mods / "demo").exists())
        movidos = list((self.mods / "removidos").iterdir())
        self.assertEqual(len(movidos), 1)
        self.assertTrue((movidos[0] / "api.py").is_file())   # nunca apagado
        self.assertEqual(self.ok(self.get("/api/modulos"))["modulos"], [])
        self.assertEqual(self.post("/api/modulos/remover", {"nome": "demo"})[0], 404)

    def test_versao_mais_antiga_recusada(self):
        self.ok(self.instalar(self.pacote(versao="1.10")))
        st, raw = self.instalar(self.pacote(versao="1.9"))
        self.assertEqual(st, 400)
        self.assertIn("mais antiga", raw.decode())
        self.assertEqual(modpack.verificar_instalado(self.mods / "demo")["version"], "1.10")
        self.ok(self.instalar(self.pacote(versao="1.10")))   # mesma versão: reinstala
        self.ok(self.instalar(self.pacote(versao="2.0")))
        self.assertEqual(self.instalar(self.pacote(versao="beta"))[0], 400)

    def test_pacote_ruim(self):
        pkg = self.pacote()
        outra = Ed25519PrivateKey.generate().private_bytes_raw()
        ruim = self.tmp / "ruim.cfmod"
        modpack.empacotar(self.tmp / "src" / "demo", outra, "1.0", ruim)
        for body in ({"nome_arquivo": "x.cfmod", "dados": base64.b64encode(ruim.read_bytes()).decode()},
                     {"nome_arquivo": "x.cfmod", "dados": base64.b64encode(b"nao e zip").decode()},
                     {"nome_arquivo": "x.cfmod", "dados": "@@@"},
                     {"nome_arquivo": "x.cfmod"},
                     {"nome_arquivo": "x.zip", "dados": base64.b64encode(pkg.read_bytes()).decode()}):
            st, raw = self.post("/api/modulos/instalar", body)
            self.assertEqual(st, 400, raw)
            self.assertNotIn(str(self.tmp), raw.decode())
        with self.assertRaises(ValueError):   # subpasta reservada de local_dir(): nem empacota
            self.pacote("removidos")
        self.assertFalse((self.mods / "demo").exists())

    def test_teto_do_upload(self):
        with self.assertRaises(ValueError) as cm:
            server._b64(base64.b64encode(b"x" * 101).decode(), 100)
        self.assertEqual(cm.exception.status, 413)
        with self.assertRaises(ValueError):
            server._b64("A" * 200, 100)   # recusado antes de decodificar
        self.assertEqual(server._b64(base64.b64encode(b"x" * 100).decode(), 100), b"x" * 100)

    def test_remover_nome_invalido(self):
        (self.tmp / "fora").mkdir()
        for nome in ("../fora", "..", "pendentes", "removidos", "Demo", "demo\n", "", None, "a/b", "a\\b", ["demo"]):
            st, raw = self.post("/api/modulos/remover", {"nome": nome})
            self.assertEqual(st, 400, (nome, raw))
        self.assertTrue((self.tmp / "fora").is_dir())


class LicencaRoutes(Base):
    def test_sem_licenca_depois_valida(self):
        out = self.ok(self.get("/api/licenca"))
        self.assertFalse(out["ok"])
        self.assertEqual(out["maquina"], licenca.codigo_maquina())
        self.assertIn("erro", out)
        out = self.ok(self.post("/api/licenca", {"dados": base64.b64encode(self.licenca()).decode()}))
        self.assertTrue(out["ok"])
        self.assertEqual((out["cliente"], out["modulos"]), ("Marcenaria X", ["demo"]))
        self.assertTrue((self.data / "licenca.cflic").is_file())   # sem NEST_LICENSE: fica em data/

    def test_licenca_ruim_nao_troca_a_boa(self):
        alvo = self.tmp / "lic" / "licenca.cflic"
        os.environ["NEST_LICENSE"] = str(alvo)
        self.ok(self.post("/api/licenca", {"dados": base64.b64encode(self.licenca()).decode()}))
        boa = alvo.read_bytes()
        outra = Ed25519PrivateKey.generate().private_bytes_raw()
        for dados in (base64.b64encode(self.licenca(chave=outra)).decode(), base64.b64encode(b"{}").decode(), "!!", ""):
            self.assertEqual(self.post("/api/licenca", {"dados": dados})[0], 400, dados)
        self.assertEqual(self.post("/api/licenca", {"dados": base64.b64encode(b" " * (64 * 1024 + 1)).decode()})[0], 413)
        self.assertEqual(alvo.read_bytes(), boa)
        self.assertEqual(sorted(p.name for p in alvo.parent.iterdir()), ["licenca.cflic"])
        self.assertTrue(self.ok(self.get("/api/licenca"))["ok"])


class Compilado(Base):
    """Executável do Nuitka simulado: compilado() True e a chave do programa trocada pela de teste."""
    def setUp(self):
        super().setUp()
        pub = assinatura.publica_de(self.priv).hex()
        self._p = [mock.patch.object(assinatura, "compilado", return_value=True),
                   mock.patch.object(assinatura, "CHAVE_PUBLICA", pub)]
        for p in self._p:
            p.start()
        os.environ["NEST_LICENSE"] = str(self.tmp / "licenca.cflic")
        os.environ["NEST_LOCAL"] = "1"   # ignorada no compilado

    def tearDown(self):
        for p in self._p:
            p.stop()
        super().tearDown()

    def locais(self):
        return [m["name"] for m in self.ok(self.get("/api/modules"))["local"]]

    def test_pagina_de_ativacao_sem_licenca(self):
        st, raw = self.get("/")
        self.assertEqual(st, 200)
        self.assertIn(licenca.codigo_maquina().encode(), raw)
        self.assertIn(b'src="/ativar.js"', raw)
        self.assertNotIn(b"<script>", raw)   # a CSP barra script inline
        st, raw = self.get("/ativar.js")
        self.assertEqual(st, 200)
        self.assertIn(b"/api/licenca", raw)
        for path in ("/api/store", "/api/modules", "/api/backup", "/api/modulos"):
            self.assertEqual(self.get(path), (403, "Licença ausente ou inválida.".encode()), path)
        self.assertEqual(self.post("/api/history", {"kind": "x"})[0], 403)
        self.assertFalse(self.ok(self.get("/api/licenca"))["ok"])
        self.ok(self.post("/api/licenca", {"dados": base64.b64encode(self.licenca()).decode()}))
        self.assertEqual(self.get("/api/store")[0], 200)
        self.assertIn(b"<main", self.get("/")[1])
        self.assertEqual(self.get("/ativar.js")[0], 404)

    def test_so_carrega_assinado_e_licenciado(self):
        (self.tmp / "licenca.cflic").write_bytes(self.licenca(modulos=["demo", "cru"]))
        self.ok(self.instalar(self.pacote("demo")))
        self.ok(self.instalar(self.pacote("outro")))   # assinado, mas fora da licença
        cru = self.mods / "cru"   # licenciado, mas sem pacote assinado
        cru.mkdir()
        (cru / "api.py").write_text(API, encoding="utf-8")
        (cru / "demo.js").write_text("x", encoding="utf-8")
        self.assertEqual(self.locais(), ["demo"])
        self.assertTrue(sys.dont_write_bytecode)
        self.assertFalse((self.mods / "demo" / "__pycache__").exists())
        out = self.ok(self.get("/api/modulos"))
        self.assertTrue(out["compilado"])
        mods = {m["nome"]: m for m in out["modulos"]}
        self.assertEqual(mods["demo"], {"nome": "demo", "versao": "1.0", "ok": True})
        self.assertFalse(mods["outro"]["ok"])
        self.assertIn("licença", mods["outro"]["erro"])
        self.assertFalse(mods["cru"]["ok"])
        self.assertNotIn(str(self.tmp), json.dumps(out, ensure_ascii=False))
        for _ in range(3):
            self.locais()
        log = (self.data / "logs" / "server.log").read_text(encoding="utf-8")
        self.assertEqual(log.count("módulo outro fora da licença"), 1)   # registrado uma vez, não a cada pedido
        self.assertEqual(log.count("módulo cru recusado"), 1)

    def test_arquivo_adulterado_recusado(self):
        (self.tmp / "licenca.cflic").write_bytes(self.licenca())
        self.ok(self.instalar(self.pacote("demo")))
        self.assertEqual(self.locais(), ["demo"])
        self.assertEqual(self.get("/local/demo/demo.js")[0], 200)
        js = self.mods / "demo" / "demo.js"
        js.write_text("alert('trocado')\n", encoding="utf-8")
        self.assertEqual(self.locais(), [])
        self.assertEqual(self.get("/local/demo/demo.js")[0], 404)
        self.assertIn("adulterado", self.ok(self.get("/api/modulos"))["modulos"][0]["erro"])

    def test_licenca_vencida_ou_outra_maquina(self):
        dados = {"cliente": "X", "maquina": "00000-00000-00000-00000", "modulos": ["demo"], "validade": "2999-01-01"}
        (self.tmp / "licenca.cflic").write_text(licenca.emitir(dados, self.priv), encoding="utf-8")
        self.assertIn(b"outra m", self.get("/")[1])
        self.assertEqual(self.get("/api/store")[0], 403)


class ComPin(Base):
    ip = "200.1.2.3"

    def setUp(self):
        super().setUp()
        server.NET_ON = True
        server.SESSIONS.clear()
        self.cookie = _remoto.cookie(self.ip)

    def tearDown(self):
        server.NET_ON = False
        server.SESSIONS.clear()
        super().tearDown()

    def rotas(self, headers):
        self.assertEqual(self.get("/api/store", headers=headers)[0], 200)   # o PIN vale para o resto
        for method, path in server.ADMIN:
            body = {"arquivo": "x", "nome": "demo", "dados": "", "senha": SENHA} if method == "POST" else None
            st, raw = self.req(method, path, body, headers)
            self.assertEqual(st, 403, (method, path, raw))


class RedeRecusada(ComPin):
    """Aparelho da rede com PIN válido (pelo túnel, que chega de 127.0.0.1) não mexe em backup, módulo nem licença."""
    def test_tunel_com_pin(self):
        self.rotas({"Host": "abc-def.trycloudflare.com", "Cf-Connecting-Ip": "200.1.2.3", "Cookie": self.cookie})
        self.rotas({"Cf-Connecting-Ip": "200.1.2.3", "Cookie": self.cookie})   # Host local não fura

    def test_host_de_rede_na_propria_maquina(self):
        for method, path in server.ADMIN:   # IP da rede no Host: pode ser outro aparelho atrás de proxy
            self.assertEqual(self.req(method, path, {} if method == "POST" else None, {"Host": "192.168.0.50:%d" % self.port})[0],
                             403, path)

    def test_origem_estranha(self):
        for path in ("/api/backup/config", "/api/modulos/remover", "/api/licenca"):
            self.assertEqual(self.post(path, {"nome": "demo"}, headers={"Origin": "http://evil.example"})[0], 403, path)


@unittest.skipIf(LAN is None, "sem endereço de rede nesta máquina")
class RedeLan(ComPin):
    host = ip = LAN

    def test_lan_com_pin(self):
        self.rotas({"Host": "%s:%d" % (LAN, self.port), "Cookie": self.cookie})


if __name__ == "__main__":
    unittest.main()

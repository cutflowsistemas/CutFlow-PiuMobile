"""Fiscal pelo servidor (módulo local): liga só com NEST_LOCAL=1, serve só os arquivos da tela, exige sessão pela rede,
vale o acesso por usuário do Piu Core mais o vínculo do módulo, e recusa o aparelho do chão de fábrica.

Usa o server.py e o api.py reais, com os dados num diretório temporário (NEST_DATA).
"""
import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from email.utils import formatdate
from http.server import ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
os.environ.setdefault("NEST_DATA", tempfile.mkdtemp(prefix="nest-fis-"))
import _remoto
import server
import usuarios

B = "/api/local/fiscal"
PAGINA = ["/local/fiscal/fiscal-fontes.css", "/local/fiscal/fiscal.js"]
IP = "200.1.2.3"
TUNEL = {"Host": "abc-def.trycloudflare.com", "Cf-Connecting-Ip": IP}
CLIENTE = {"name": "Empresa Exemplo", "cnpj": "11222333000181", "regime": "LUCRO_REAL"}


class FiscalGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        server.NET_ON = False
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        self._env = {k: os.environ.get(k) for k in ("NEST_LOCAL", "NEST_LOCAL_DIR", "NEST_DATA")}
        self.data = Path(tempfile.mkdtemp(prefix="nest-fis-gate-"))
        os.environ.update(NEST_DATA=str(self.data), NEST_LOCAL="1", NEST_LOCAL_DIR=str(HERE.parent))
        server.NET_ON = False
        server._lm_zerar()
        usuarios._CACHE.clear()
        mod = server.local_modules()["fiscal"]
        mod.reset_rate_limits()
        self.addCleanup(self._limpar)

    def _limpar(self):
        server.NET_ON = False
        server.SESSIONS.clear()
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        usuarios._CACHE.clear()
        server._lm_zerar()

    def req(self, method, path, headers=None, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            h = {"Host": "127.0.0.1:%d" % self.port, **(headers or {})}
            for k, v in h.items():
                c.putheader(k, v)
            c.endheaders(body)
            r = c.getresponse()
            return r.status, r.read(), dict(r.getheaders())
        finally:
            c.close()

    def get(self, path, headers=None):
        return self.req("GET", path, headers)[:2]

    def post(self, path, obj, headers=None):
        body = json.dumps(obj).encode()
        h = {"Content-Type": "application/json", "Content-Length": str(len(body)), **(headers or {})}
        return self.req("POST", path, h, body)[:2]

    def fis(self, m, rota, b=None, headers=None):
        """Chamada como a tela faz: (status, data ou o texto do erro)."""
        st, raw = self.post(B + "/" + rota, {"m": m, "q": {}, "b": b}, headers)
        return st, json.loads(raw)["data"] if st == 200 else raw.decode("utf-8")

    def sessao(self, login, **kw):
        """Cabeçalhos de quem entrou pelo domínio com um usuário do Piu Core criado agora."""
        _remoto.usuario(login, **kw)
        token, estado = server.login_usuario(IP, login, _remoto.SENHA)
        self.assertTrue(token, estado)
        return {**TUNEL, "Cookie": "%s=%s" % (server.COOKIE, token)}

    def modulos(self, headers=None):
        st, raw = self.get("/api/modules", headers)
        self.assertEqual(st, 200, raw)
        return [m["name"] for m in json.loads(raw)["local"]]

    # ---------- carga e arquivos ----------
    def test_fechado_sem_env(self):
        os.environ.pop("NEST_LOCAL")
        server._lm_zerar()
        self.assertEqual(json.loads(self.get("/api/modules")[1])["local"], [])
        for arquivo in PAGINA:
            self.assertEqual(self.get(arquivo)[0], 404, arquivo)
        self.assertEqual(self.get(B)[0], 404)
        self.assertEqual(self.fis("GET", "me")[0], 404)
        self.assertFalse((self.data / "fiscal.db").exists())

    def test_pagina_e_arquivos(self):
        mods = json.loads(self.get("/api/modules")[1])["local"]
        self.assertIn({"name": "fiscal", "page": PAGINA}, mods)
        tipos = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".woff2": "font/woff2"}
        estaticos = sorted(f.name for f in HERE.iterdir() if f.suffix in tipos)
        self.assertIn("fiscal-inter.woff2", estaticos)
        for nome in estaticos:
            st, corpo, h = self.req("GET", "/local/fiscal/" + nome)
            self.assertEqual((st, h["Content-Type"], len(corpo)),
                             (200, tipos[Path(nome).suffix], (HERE / nome).stat().st_size), nome)
        # toda fonte que a folha de estilo cita sai pelo servidor
        css = (HERE / "fiscal-fontes.css").read_text(encoding="utf-8")
        citadas = {t.split(")")[0] for t in css.split("url(/local/fiscal/")[1:]}
        self.assertTrue(citadas)
        self.assertLessEqual(citadas, set(estaticos))
        lm = formatdate(int((HERE / "fiscal.js").stat().st_mtime), usegmt=True)
        self.assertEqual(self.get("/local/fiscal/fiscal.js", {"If-Modified-Since": lm}), (304, b""))
        self.assertEqual(self.get("/local/fiscal/fiscal.js",
                                  {"If-Modified-Since": "Thu, 01 Jan 1998 00:00:00 GMT"})[0], 200)

    def test_codigo_testes_e_contrato_nunca_saem(self):
        nomes = [f.name for f in HERE.iterdir() if f.suffix in (".py", ".json", ".md")]
        self.assertIn("test_fiscal_gate.py", nomes)
        for path in ["/local/fiscal/" + n for n in nomes] + [
                "/local/fiscal/../../server.py", "/local/fiscal/%2e%2e/%2e%2e/server.py",
                "/local/fiscal/..%2f..%2fusuarios.py", "/local/fiscal/", "/local/fiscal/fiscal.db"]:
            self.assertEqual(self.get(path)[0], 404, path)

    # ---------- acesso ----------
    def test_computador_principal_entra_como_dono_e_so_grava_o_que_e_dele(self):
        self.assertEqual(self.get(B), (200, b'{"rev": 0}'))
        st, eu = self.fis("GET", "me")
        self.assertEqual((st, eu["role"], eu["id"]), (200, "OWNER", "maquina"))
        self.assertEqual(self.fis("POST", "clients", CLIENTE)[0], 200)
        self.assertEqual(json.loads(self.get(B)[1]), {"rev": 1})
        self.assertEqual(json.loads(self.post("/api/presence", {"tab": "aaaaaaaa-1111"})[1])["local"]["fiscal"], 1)
        novos = {p.name for p in self.data.iterdir() if p.is_file()}
        self.assertLessEqual(novos, {"fiscal.db", "fiscal.db-wal", "fiscal.db-shm", "fiscal_rev.json",
                                     "fiscal_rev.json.bak"})

    def test_origem_de_outro_site_e_recusada(self):
        self.assertEqual(self.fis("POST", "clients", CLIENTE, {"Origin": "http://mal.example"})[0], 403)
        self.assertFalse((self.data / "fiscal.db").exists())

    def test_sessao_exigida_pela_rede(self):
        server.NET_ON = True
        server.SESSIONS.clear()
        self.assertEqual(self.get(B, TUNEL)[0], 401)
        self.assertEqual(self.fis("POST", "clients", CLIENTE, TUNEL)[0], 401)
        self.assertEqual(self.get("/local/fiscal/fiscal.js", TUNEL)[0], 401)
        self.assertFalse((self.data / "fiscal.db").exists())
        dono = self.sessao("chefe", admin=True)
        self.assertEqual(self.get(B, dono)[0], 200)
        self.assertEqual(self.get("/local/fiscal/fiscal.js", dono)[0], 200)
        self.assertEqual(self.fis("GET", "me", headers=dono)[1]["role"], "OWNER")

    def test_sem_o_modulo_no_cadastro_nao_entra(self):
        server.NET_ON = True
        server.SESSIONS.clear()
        fora = self.sessao("custo", modulos=["custos"])
        self.assertNotIn("fiscal", self.modulos(fora))
        self.assertEqual(self.get(B, fora)[0], 403)
        self.assertEqual(self.get("/local/fiscal/fiscal.js", fora)[0], 403)
        for m, rota in (("GET", "me"), ("GET", "clients"), ("POST", "clients")):
            self.assertEqual(self.fis(m, rota, CLIENTE, fora)[0], 403, rota)
        self.assertFalse((self.data / "fiscal.db").exists())

    def test_com_o_modulo_so_entra_depois_do_vinculo_e_so_no_que_o_perfil_libera(self):
        server.NET_ON = True
        server.SESSIONS.clear()
        ana = self.sessao("ana", modulos=["fiscal"])
        self.assertEqual(self.modulos(ana), ["fiscal"])
        st, eu = self.fis("GET", "me", headers=ana)
        self.assertEqual((st, eu["permissions"]), (200, []))
        self.assertEqual(self.get(B, ana)[0], 403)
        self.assertEqual(self.fis("GET", "clients", headers=ana)[0], 403)
        # o computador principal libera pela Gestão; vale no pedido seguinte, sem entrar de novo
        perfil = self.fis("POST", "admin/profiles", {"name": "Conferente", "permissions": ["notas"]})[1]
        uid = [u for u in self.fis("GET", "admin/users")[1] if u["email"] == "ana"][0]["id"]
        self.assertEqual(self.fis("PATCH", "admin/users/" + uid, {"role": "ANALISTA", "profileId": perfil["id"]})[0], 200)
        self.assertEqual(self.get(B, ana)[0], 200)
        self.assertEqual(self.fis("GET", "clients", headers=ana), (200, []))
        for m, rota in (("POST", "clients"), ("DELETE", "data/documents"), ("GET", "admin/users")):
            self.assertEqual(self.fis(m, rota, CLIENTE, ana)[0], 403, rota)
        # o que o pedido disser sobre quem é não vale
        st, raw = self.post(B + "/data/documents", {"m": "DELETE", "q": {}, "b": {"confirm": "APAGAR"},
                                                    "usuario": "chefe", "admin": True, "papel": "maquina"}, ana)
        self.assertEqual(st, 403, raw)

    def test_aparelho_do_chao_recusado(self):
        server.NET_ON = True
        server.SESSIONS.clear()
        chao = self.sessao("tablet", chao=True, modulos=["producao", "fiscal"])
        self.assertNotIn("fiscal", self.modulos(chao))
        self.assertEqual(self.get(B, chao)[0], 403)
        self.assertEqual(self.get("/local/fiscal/fiscal.js", chao)[0], 403)
        for m, rota in (("GET", "me"), ("GET", "health"), ("POST", "uploads")):
            self.assertEqual(self.fis(m, rota, None, chao)[0], 403, rota)
        self.assertFalse((self.data / "fiscal.db").exists())


if __name__ == "__main__":
    unittest.main()

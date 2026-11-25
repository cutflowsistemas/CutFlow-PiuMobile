"""PIN do chão de fábrica: a sessão "operador" só alcança o apontamento da produção e a tela de operador das
demandas; o resto (inclusive as rotas de ADM das demandas) é 403 no servidor.

O túnel (Host *.trycloudflare.com + Cf-Connecting-Ip) faz o pedido contar como remoto. Os módulos são stubs
num NEST_LOCAL_DIR temporário: o teste é da trava do servidor, não da produção (essa tem o próprio teste).
"""

import hashlib
import http.client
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
os.environ.setdefault("NEST_DATA", tempfile.mkdtemp(prefix="nest-oper-"))
from http.server import ThreadingHTTPServer

import server

STUB = """
STATIC = ("{n}.js",)
PAGE = ("{n}.js",)
REV_FILE = "{n}.json"

def handle(method, rest, body, ctx):
    return {{"mod": "{n}", "method": method, "rest": rest, "papel": ctx.get("papel")}}
"""
NEGADO = server.OPERADOR_MSG.encode("utf-8")
TUNEL = {"Host": "abc-def.trycloudflare.com", "Cf-Connecting-Ip": "200.1.2.3"}
TAB = "aaaaaaaa-1111"


class Base(unittest.TestCase):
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
        tmp = Path(tempfile.mkdtemp(prefix="nest-oper-"))
        self.data, mods = tmp / "data", tmp / "local"
        self.data.mkdir()
        for n in ("producao", "custos", "indicadores", "orcamento", "demandas"):
            (mods / n).mkdir(parents=True)
            (mods / n / "api.py").write_text(STUB.format(n=n), encoding="utf-8")
            (mods / n / ("%s.js" % n)).write_text("// %s\n" % n, encoding="utf-8")
        self._env = mock.patch.dict(os.environ, {"NEST_DATA": str(self.data), "NEST_LOCAL_DIR": str(mods), "NEST_LOCAL": "1"})
        self._env.start()
        os.environ.pop("NEST_MODULES", None)
        for c in (server._LOCAL_MODS, server._REV_CACHE, server.LEASES, server.SESSIONS, server.FAILS):
            c.clear()
        server.NET_ON = True

    def tearDown(self):
        server.NET_ON = False
        for c in (server._LOCAL_MODS, server._REV_CACHE, server.LEASES, server.SESSIONS, server.FAILS):
            c.clear()
        self._env.stop()

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            h = {"Host": "127.0.0.1:%d" % self.port}
            h.update(headers or {})
            raw = None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
            if raw is not None:
                h.setdefault("Content-Type", "application/json")
                h["Content-Length"] = str(len(raw))
            elif method == "POST":
                h["Content-Length"] = "0"
            for k, v in h.items():
                c.putheader(k, v)
            c.endheaders(raw)
            r = c.getresponse()
            return r.status, r.headers, r.read()
        finally:
            c.close()

    def login(self, pin):
        form = {"Content-Type": "application/x-www-form-urlencoded", "Origin": "https://abc-def.trycloudflare.com", **TUNEL}
        st, h, _ = self.req("POST", "/api/login", ("pin=" + pin).encode(), form)
        self.assertEqual(st, 303)
        return dict(TUNEL, Cookie=h["Set-Cookie"].split(";")[0])

    def eu(self, headers=None):
        st, _, raw = self.req("GET", "/api/eu", headers=headers)
        self.assertEqual(st, 200, raw)
        return json.loads(raw)["papel"]


class Pins(Base):
    def test_rede_json_antigo_ganha_pin_do_chao(self):
        (self.data / "rede.json").write_text(json.dumps({"on": True, "pin": "123456"}), encoding="utf-8")
        cfg = server.net_config()
        self.assertEqual(cfg["pin"], "123456")
        self.assertRegex(cfg["pin_chao"], r"^[0-9]{6}$")
        self.assertNotEqual(cfg["pin_chao"], cfg["pin"])
        self.assertEqual(json.loads((self.data / "rede.json").read_text(encoding="utf-8"))["pin_chao"], cfg["pin_chao"])
        self.assertEqual(server.net_config(), cfg)   # gravado: a segunda leitura não troca
        (self.data / "rede.json").write_text(json.dumps({"on": True, "pin": "123456", "pin_chao": "123456"}), encoding="utf-8")
        self.assertNotEqual(server.net_config()["pin_chao"], "123456")   # igual ao completo: gera outro

    def test_pin_novo_nunca_igual_ao_outro(self):
        with mock.patch.object(server.secrets, "randbelow", side_effect=[111111, 111111, 222222]):
            self.assertEqual(server._pin_novo("111111"), "222222")

    def test_cada_pin_cria_seu_perfil(self):
        cfg = server.net_config()
        tc, to = server.check_pin("10.0.0.1", cfg["pin"]), server.check_pin("10.0.0.1", cfg["pin_chao"])
        self.assertEqual(server.session_ok("%s=%s" % (server.COOKIE, tc)), "completo")
        self.assertEqual(server.session_ok("%s=%s" % (server.COOKIE, to)), "operador")
        self.assertIsNone(server.session_ok("%s=inventado" % server.COOKIE))
        self.assertEqual(self.eu(self.login(cfg["pin_chao"])), "operador")
        self.assertEqual(self.eu(self.login(cfg["pin"])), "completo")
        self.assertEqual(self.eu(), "maquina")

    def test_pin_errado_conta_no_bloqueio(self):
        cfg = server.net_config()
        for _ in range(5):
            self.assertIsNone(server.check_pin("10.0.0.9", "999999x", now=1000))
        self.assertIsNone(server.check_pin("10.0.0.9", cfg["pin_chao"], now=1100))   # bloqueado vale para os dois
        self.assertIsNone(server.check_pin("10.0.0.9", cfg["pin"], now=1100))
        self.assertTrue(server.check_pin("10.0.0.9", cfg["pin_chao"], now=1301))

    def test_sessoes_json_antigo_carrega_como_completo(self):
        h_old, h_new, h_bad = (hashlib.sha256(x).hexdigest() for x in (b"a", b"b", b"c"))
        exp = time.time() + 3600
        raw = {h_old: exp, h_new: {"exp": exp, "papel": "operador"}, h_bad: {"exp": exp, "papel": "admin"}}
        (self.data / "sessoes.json").write_text(json.dumps(raw), encoding="utf-8")
        server.sessions_load()
        self.assertEqual(server.SESSIONS, {h_old: {"exp": exp, "papel": "completo"}, h_new: {"exp": exp, "papel": "operador"}})
        self.assertEqual(server.session_ok("%s=a" % server.COOKIE), "completo")
        self.assertEqual(server.session_ok("%s=b" % server.COOKIE), "operador")
        self.assertIsNone(server.session_ok("%s=c" % server.COOKIE))   # perfil desconhecido não entra

    def test_pin_do_chao_novo_derruba_so_operador(self):
        cfg = server.net_config()
        tc, to = server.check_pin("10.0.0.1", cfg["pin"]), server.check_pin("10.0.0.1", cfg["pin_chao"])
        st, _, raw = self.req("POST", "/api/rede", {"newpin_chao": True})
        self.assertEqual(st, 200, raw)
        novo = json.loads(raw)
        self.assertEqual(novo["pin"], cfg["pin"])
        self.assertNotEqual(novo["pin_chao"], cfg["pin_chao"])
        self.assertEqual(server.session_ok("%s=%s" % (server.COOKIE, tc)), "completo")
        self.assertIsNone(server.session_ok("%s=%s" % (server.COOKIE, to)))
        self.assertEqual(list(json.loads((self.data / "sessoes.json").read_text(encoding="utf-8")).values())[0]["papel"], "completo")
        st, _, raw = self.req("GET", "/api/rede")
        self.assertEqual(json.loads(raw)["pin_chao"], novo["pin_chao"])
        server.net_save(new_pin=True)   # o PIN completo novo segue derrubando todos
        self.assertIsNone(server.session_ok("%s=%s" % (server.COOKIE, tc)))
        cfg = server.net_config()
        self.assertNotEqual(cfg["pin"], cfg["pin_chao"])


class SessaoOperador(Base):
    def setUp(self):
        super().setUp()
        self.h = self.login(server.net_config()["pin_chao"])

    def negado(self, method, path, body=None):
        st, _, raw = self.req(method, path, body, self.h)
        self.assertEqual((st, raw), (403, b"" if method == "HEAD" else NEGADO), (method, path))

    def test_alcanca_so_o_apontamento(self):
        for path in ("/", "/index.html", "/app.js", "/local/producao/producao.js", "/local/demandas/demandas.js", "/?x=1"):
            st, _, raw = self.req("GET", path, headers=self.h)
            self.assertEqual(st, 200, path)
        self.assertNotIn(b'name="pin"', self.req("GET", "/", headers=self.h)[2])   # o app, não a página de PIN
        self.assertEqual(self.req("HEAD", "/", headers=self.h)[0], 200)
        self.assertEqual(self.eu(self.h), "operador")
        st, _, raw = self.req("GET", "/api/modules", headers=self.h)
        mods = json.loads(raw)
        self.assertEqual((sorted(m["name"] for m in mods["local"]), mods["editor"]), (["demandas", "producao"], False))
        for method, path in (("GET", "/api/local/producao"), ("GET", "/api/local/producao/fila/corte"),
                             ("GET", "/api/local/producao/chapa/t123"), ("POST", "/api/local/producao/entrar"),
                             ("POST", "/api/local/producao/apontar"), ("GET", "/api/local/demandas")) + tuple(
                ("POST", "/api/local/demandas/" + r) for r in (
                    "entrar", "sair", "vista", "demanda/criar", "demanda/aceitar", "demanda/pausar", "demanda/retomar",
                    "demanda/concluir", "demanda/cancelar", "demanda/reatribuir", "demanda/cobrar", "demanda/comentar",
                    "anexo/enviar", "anexo/ler", "anexo/apagar", "nota/lida", "nota/todas", "aviso/prefs")):
            st, _, raw = self.req(method, path, {} if method == "POST" else None, self.h)
            self.assertEqual(st, 200, (path, raw))
            self.assertEqual(json.loads(raw)["papel"], "operador")   # ctx["papel"] chega ao módulo

    def test_resto_responde_403(self):
        for path in ("/api/store", "/api/project/p1", "/api/plan/p1", "/api/product/p1", "/api/history", "/api/presets",
                     "/api/rede", "/api/nest/poll/x", "/api/local/custos", "/api/local/indicadores", "/api/local/orcamento",
                     "/local/custos/custos.js", "/editor/editor.js", "/api/local/producao/op", "/api/local/producao/entrar",
                     "/api/local/demandas/anexo/a0123456789abcdef", "/api/local/demandas/vista", "/local/custos/x.js"):
            self.negado("GET", path)
        for path in ("/api/store", "/api/project/p1", "/api/plan/p1", "/api/plan/p1/delete", "/api/nest/start",
                     "/api/nest/stop/x", "/api/history", "/api/presets", "/api/eps", "/api/dxf-dwg", "/api/dwg", "/api/cdr", "/api/rede",
                     "/api/local/custos/upsert", "/api/local/indicadores", "/api/local/orcamento/x",
                     "/api/local/producao/op/gerar", "/api/local/producao/operador/salvar",
                     "/api/local/producao/etapa/salvar", "/api/local/producao/etapa/apagar",
                     "/api/local/producao/tempo/salvar", "/api/local/producao/crono/calcular", "/api/local/producao",
                     "/api/local/demandas", "/api/local/demandas/setor/salvar", "/api/local/demandas/setor/ativar",
                     "/api/local/demandas/setor/apagar", "/api/local/demandas/pessoa/salvar",
                     "/api/local/demandas/pessoa/ativar", "/api/local/demandas/pessoa/apagar",
                     "/api/local/demandas/demanda/prioridade", "/api/local/demandas/demanda/estender",
                     "/api/local/demandas/crono", "/api/local/demandas/historico"):
            self.negado("POST", path, {})
        for method, path in server.ADMIN:
            self.negado(method, path, {} if method == "POST" else None)
        self.negado("HEAD", "/api/store")

    def test_caminhos_tortos_nao_furam(self):
        for path in ("/api/local/producao/../custos", "/api/local/producao/fila/../../custos", "/api/local/producao/fila/a/b",
                     "/api/local/producao/chapa/x%2F..%2Fy", "/api/local/producao/", "//api/store", "/API/STORE",
                     "/api/eu/", "/api/store?/api/eu", "/local/producao/../custos/custos.js", "/local/producao/.x",
                     "/api/local/demandas/../producao/op", "/api/local/demandas/", "/local/demandas/../custos/custos.js"):
            self.negado("GET", path)
        for path in ("/api/local/producao/apontar/", "/api/local/producao/entrar/../op/gerar", "/api/presence/",
                     "/api/local/demandas/entrar/", "/api/local/demandas/entrar/../setor/salvar",
                     "/api/local/demandas/demanda/criar/x", "/api/local/demandas/demanda/"):
            self.negado("POST", path, {})
        st, _, _ = self.req("GET", "/local/producao/api.py", headers=self.h)   # passa a lista, mas o STATIC barra
        self.assertEqual(st, 404)

    def test_negado_para_no_403(self):
        """Uma resposta só e a conexão fechada: uma checagem que mandasse o 403 e deixasse seguir escreveria outra."""
        import socket
        for method, path in (("GET", "/api/store"), ("POST", "/api/local/demandas/setor/salvar")):
            s = socket.create_connection(("127.0.0.1", self.port), timeout=30)
            try:
                h = {"Host": "127.0.0.1:%d" % self.port, **self.h, **({"Content-Length": "2"} if method == "POST" else {})}
                s.sendall(("%s %s HTTP/1.1\r\n%s\r\n" % (method, path, "".join("%s: %s\r\n" % kv for kv in h.items()))).encode()
                          + (b"{}" if method == "POST" else b""))
                raw = b""
                while True:
                    part = s.recv(65536)
                    if not part:
                        break
                    raw += part
            finally:
                s.close()
            self.assertEqual(raw.count(b"HTTP/1."), 1, path)
            self.assertIn(b" 403 ", raw.split(b"\r\n", 1)[0])

    def test_presence_nao_segura_edicao(self):
        (self.data / "producao.json").write_text('{"rev": 7}', encoding="utf-8")
        (self.data / "demandas.json").write_text('{"rev": 4}', encoding="utf-8")
        (self.data / "custos.json").write_text('{"rev": 9}', encoding="utf-8")
        body = {"tab": TAB, "hold": {"kind": "project", "id": "p1"}, "take": True, "watch": {"kind": "project", "id": "p1"}}
        st, _, raw = self.req("POST", "/api/presence", body, self.h)
        self.assertEqual(st, 200, raw)
        self.assertEqual(json.loads(raw), {"local": {"producao": 7, "demandas": 4}})   # nada de rev do store, travas nem custos
        self.assertEqual(server.LEASES, {})
        self.assertEqual(self.req("POST", "/api/presence", {"tab": "x"}, self.h)[0], 400)   # aba ainda é conferida

    def test_completo_e_maquina_seguem_com_tudo(self):
        full = self.login(server.net_config()["pin"])
        for h in (full, {}):
            self.assertEqual(self.req("GET", "/api/store", headers=h)[0], 200)
            st, _, raw = self.req("GET", "/api/modules", headers=h)
            self.assertEqual(len(json.loads(raw)["local"]), 5)
            st, _, raw = self.req("GET", "/api/local/custos", headers=h)
            self.assertEqual(st, 200)
        body = {"tab": TAB, "hold": {"kind": "project", "id": "p1"}, "take": False, "watch": None}
        st, _, raw = self.req("POST", "/api/presence", body, full)
        self.assertTrue(json.loads(raw)["hold"]["ok"])
        self.assertIn(("project", "p1"), server.LEASES)

    def test_pin_do_chao_novo_tira_o_tablet(self):
        self.assertEqual(self.req("POST", "/api/rede", {"newpin_chao": True}, self.h)[0], 403)   # só no computador principal
        self.assertEqual(self.req("POST", "/api/rede", {"newpin_chao": True})[0], 200)
        self.assertEqual(self.req("GET", "/api/eu", headers=self.h)[0], 401)


if __name__ == "__main__":
    unittest.main()

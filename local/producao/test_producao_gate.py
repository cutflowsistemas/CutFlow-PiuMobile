"""Produção pelo servidor: liga só com NEST_LOCAL=1, exige sessão pela rede, serve só o STATIC, presence vê o rev."""

import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
os.environ.setdefault("NEST_DATA", tempfile.mkdtemp(prefix="nest-prod-"))
import _remoto
import server
import store
from http.server import ThreadingHTTPServer

TAB = "aaaaaaaa-1111"


class ProducaoGateTests(unittest.TestCase):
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
        self.data = Path(tempfile.mkdtemp(prefix="nest-prod-data-"))
        os.environ.update(NEST_DATA=str(self.data), NEST_LOCAL="1", NEST_LOCAL_DIR=str(HERE.parent))
        server.NET_ON = False
        server.SESSIONS.clear()
        server.FAILS.clear()

    def tearDown(self):
        server.NET_ON = False
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def req(self, method, path, headers=None, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            h = {"Host": "127.0.0.1:%d" % self.port, **(headers or {})}
            c.request(method, path, body=body, headers=h)
            r = c.getresponse()
            return r.status, r.headers, r.read()
        finally:
            c.close()

    def post(self, path, obj, headers=None):
        return self.req("POST", path, {"Content-Type": "application/json", **(headers or {})}, json.dumps(obj).encode())

    def test_fechado_sem_env(self):
        os.environ.pop("NEST_LOCAL")
        self.assertNotIn("producao", [m["name"] for m in json.loads(self.req("GET", "/api/modules")[2])["local"]])
        self.assertEqual(self.req("GET", "/local/producao/producao.js")[0], 404)
        self.assertEqual(self.req("GET", "/api/local/producao")[0], 404)
        self.assertEqual(self.post("/api/local/producao/op/gerar", {})[0], 404)

    def test_pagina_e_arquivos(self):
        mods = json.loads(self.req("GET", "/api/modules")[2])["local"]
        self.assertIn({"name": "producao", "page": ["/local/producao/producao.css", "/local/producao/producao.js"]}, mods)
        for path in ("/local/producao/producao.js", "/local/producao/producao.css"):
            self.assertEqual(self.req("GET", path)[0], 200, path)
        for path in ("/local/producao/api.py", "/local/producao/producao_calc.py", "/local/producao/test_producao_api.py",
                     "/local/producao/../../server.py"):
            self.assertEqual(self.req("GET", path)[0], 404, path)

    def test_rede_exige_sessao(self):
        server.NET_ON = True
        # túnel: chega de 127.0.0.1 com Cf-Connecting-Ip, então vale o login (como tests/test_rede.py)
        h = {"Host": "abc-def.trycloudflare.com", "Cf-Connecting-Ip": "200.1.2.3"}
        self.assertEqual(self.req("GET", "/api/local/producao", h)[0], 401)
        self.assertEqual(self.post("/api/local/producao/entrar", {"operador": "o1", "codigo": "1234"}, h)[0], 401)
        _remoto.usuario()
        form = {"Content-Type": "application/json", "Origin": "https://abc-def.trycloudflare.com", **h}
        st, hd, _ = self.req("POST", "/api/login", form, json.dumps({"usuario": "tester", "senha": _remoto.SENHA}).encode())
        self.assertEqual(st, 200)
        cookie = hd["Set-Cookie"].split(";")[0]
        self.assertEqual(self.req("GET", "/api/local/producao", {**h, "Cookie": cookie})[0], 200)

    def test_telas_vazias_fluxo_e_presence(self):
        st, _, raw = self.req("GET", "/api/local/producao")
        self.assertEqual(st, 200, raw)
        doc = json.loads(raw)
        self.assertEqual(self.req("GET", "/api/local/producao/fila/corte")[0], 200)
        self.assertEqual(self.req("GET", "/api/local/producao/fila/nada")[0], 404)
        self.assertEqual(self.req("GET", "/api/local/producao/coisa")[0], 404)
        store._write({**store.empty(), "plans": [{"id": "pl1", "name": "P", "items": [],
                                                    "cutList": [{"nn": "01", "key": "AÇO · 3 mm", "products": []}], "cut": {}}]})
        st, _, raw = self.post("/api/local/producao/operador/salvar", {"rev": doc["rev"], "row": {"nome": "Ana", "codigo": "4321"}})
        self.assertEqual(st, 200, raw)
        doc = json.loads(raw)
        self.assertNotIn("hash", raw.decode())
        op = doc["operadores"][0]["id"]
        doc = json.loads(self.post("/api/local/producao/op/gerar", {"rev": doc["rev"], "plan": "pl1"})[2])
        t = doc["tarefas"][0]["id"]
        self.assertEqual(self.post("/api/local/producao/apontar", {"rev": doc["rev"], "tarefa": t, "acao": "iniciar",
                                                                   "operador": op, "codigo": "0000"})[0], 403)
        for acao in ("iniciar", "concluir"):
            st, _, raw = self.post("/api/local/producao/apontar", {"rev": doc["rev"], "tarefa": t, "acao": acao,
                                                                   "operador": op, "codigo": "4321", "boas": 1})
            self.assertEqual(st, 200, raw)
            doc = json.loads(raw)
        self.assertIn("01", store.load()["plans"][0]["cut"])
        self.assertEqual(json.loads(self.post("/api/presence", {"tab": TAB})[2])["local"]["producao"], doc["rev"])
        self.assertEqual(self.post("/api/local/producao/apontar", {"rev": doc["rev"], "tarefa": t}, )[0], 400)
        self.assertEqual(self.req("POST", "/api/local/producao/apontar", {"Content-Type": "application/json"}, b"[1]")[0], 400)


if __name__ == "__main__":
    unittest.main()

"""Inventário pelo servidor de verdade: só liga com NEST_LOCAL=1, entrega só o STATIC, exige sessão e o módulo na
rede, e decide a permissão de apagar pela sessão, nunca pelo corpo do pedido. Dados em pasta temporária."""

import base64
import http.client
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NEST_DATA", tempfile.mkdtemp(prefix="nest-inv-"))
import server  # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402

API = "/api/local/inventario"


class InventarioGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        self._env = {k: os.environ.get(k) for k in ("NEST_LOCAL", "NEST_LOCAL_DIR", "NEST_DATA")}
        self.data = Path(tempfile.mkdtemp(prefix="nest-inv-data-"))
        os.environ.update(NEST_DATA=str(self.data), NEST_LOCAL="1", NEST_LOCAL_DIR=str(HERE.parent))
        server.NET_ON = False
        server.SESSIONS.clear()

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        server.NET_ON = False
        server.SESSIONS.clear()

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            h = {"Host": "127.0.0.1:%d" % self.port, **(headers or {})}
            c.request(method, path, body=None if body is None else json.dumps(body).encode("utf-8"), headers=h)
            r = c.getresponse()
            return r.status, r.read()
        finally:
            c.close()

    def post(self, rota, corpo, headers=None):
        st, raw = self.req("POST", API + "/" + rota, corpo, headers)
        return st, json.loads(raw) if st == 200 else raw.decode("utf-8")

    def novo(self):
        st, doc = self.post("salvar", {"item": {"nome": "Serra", "cat": "Máquina", "local": "loc0", "cond": "usado",
                                                "valor": 129090}})
        self.assertEqual(st, 200, doc)
        return doc

    def rede(self, login, modulos, admin=False):
        server.NET_ON = True
        server.usuarios.criar({"login": login, "senha": "senha-teste-123", "modulos": modulos, "admin": admin},
                              server.usuarios.modulos_conhecidos(["inventario"]))
        server.SESSIONS[server._token_hash("tok-" + login)] = {"exp": time.time() + 60, "usuario": login}
        return {"Host": "abc-def.trycloudflare.com", "Cf-Connecting-Ip": "200.1.2.3",
                "Cookie": server.COOKIE + "=tok-" + login}

    def test_fechado_sem_env(self):
        os.environ.pop("NEST_LOCAL")
        self.assertNotIn("inventario", [m["name"] for m in json.loads(self.req("GET", "/api/modules")[1])["local"]])
        self.assertEqual(self.req("GET", "/local/inventario/inventario.js")[0], 404)
        self.assertEqual(self.req("GET", API)[0], 404)

    def test_pagina_info_e_so_o_static(self):
        mods = json.loads(self.req("GET", "/api/modules")[1])["local"]
        meu = next(m for m in mods if m["name"] == "inventario")
        self.assertEqual(meu["page"], ["/local/inventario/inventario.css", "/local/inventario/inventario_qr.js",
                                       "/local/inventario/inventario.js"])
        self.assertEqual(meu["info"], {"nome": "Inventário", "descricao": "Aparelhos e máquinas da fábrica",
                                       "icone": "i-inventario"})
        for f in ("inventario.js", "inventario.css", "inventario_qr.js"):
            self.assertEqual(self.req("GET", "/local/inventario/" + f)[0], 200, f)
        for fora in ("api.py", "inventario_calc.py", "test_inventario_gate.py", "../inventario/api.py"):
            self.assertEqual(self.req("GET", "/local/inventario/" + fora)[0], 404, fora)

    def test_rede_exige_sessao_e_o_modulo(self):
        server.NET_ON = True
        anonimo = {"Host": "abc-def.trycloudflare.com", "Cf-Connecting-Ip": "200.1.2.3"}
        self.assertEqual(self.req("GET", API, headers=anonimo)[0], 401)
        self.assertEqual(self.req("GET", API, headers=self.rede("sem", ["produtos"]))[0], 403)
        st, raw = self.req("GET", API, headers=self.rede("com", ["inventario"]))
        self.assertEqual((st, json.loads(raw)["pode_apagar"]), (200, False))

    def test_permissao_vem_da_sessao(self):
        item = self.novo()["itens"][0]["id"]
        comum = self.rede("comum", ["inventario"])
        corpo = {"rev": 1, "id": item, "admin": True, "papel": "maquina"}
        self.assertEqual(self.post("excluir", corpo, comum)[0], 403)
        st, doc = self.post("excluir", {"rev": 1, "id": item}, self.rede("chefe", [], admin=True))
        self.assertEqual((st, doc["itens"]), (200, []))

    def test_grava_e_anexo_ida_e_volta(self):
        doc = self.novo()
        item = doc["itens"][0]
        self.assertEqual((item["cod"], item["valor"], item["local"]), ("PM-0001", 129090, "loc0"))
        jpg = b"\xff\xd8\xff" + b"z" * 200_000
        st, doc = self.post("anexo/enviar", {"id": item["id"], "classe": "foto", "nome": "f.jpg",
                                             "dados": base64.b64encode(jpg).decode("ascii")})
        self.assertEqual(st, 200, doc)
        aid = doc["itens"][0]["fotos"][0]["id"]
        st, raw = self.req("GET", API + "/anexo/" + aid)
        self.assertEqual((st, base64.b64decode(json.loads(raw)["dados"])), (200, jpg))
        self.assertEqual(json.loads((self.data / "inventario.json").read_text(encoding="utf-8"))["rev"], 2)

    def test_arquivo_danificado(self):
        (self.data / "inventario.json").write_text("{quebrado", encoding="utf-8")
        self.assertEqual(self.req("GET", API)[0], 503)
        self.assertEqual(self.post("local/salvar", {"local": {"nome": "Z"}})[0], 503)


if __name__ == "__main__":
    unittest.main()

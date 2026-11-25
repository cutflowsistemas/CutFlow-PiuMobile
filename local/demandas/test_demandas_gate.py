"""Demandas pelo servidor real (módulo local): liga só com NEST_LOCAL=1, só os arquivos do STATIC saem, sessão
exigida pela rede, tablet do chão barrado (fase posterior), e o roteiro que a tela usa, com os formatos dela.

Usa o api.py real desta pasta, com os dados num diretório temporário (NEST_DATA).
"""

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
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "tests"))
os.environ.setdefault("NEST_DATA", tempfile.mkdtemp(prefix="nest-dem-"))
import _remoto  # noqa: E402
import server  # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402

XSS = '<img src=x onerror="alert(1)">'
API = "/api/local/demandas"
JPG = b"\xff\xd8\xff\xe0" + b"j" * 64
NET = {"Host": "abc-def.trycloudflare.com", "Cf-Connecting-Ip": "200.1.2.3"}


class DemandasGateTests(unittest.TestCase):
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
        self.data = Path(tempfile.mkdtemp(prefix="nest-dem-data-"))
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

    def req(self, method, path, headers=None, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            h = {"Host": "127.0.0.1:%d" % self.port}
            h.update(headers or {})
            if body is not None:
                h["Content-Length"] = str(len(body))
            c.request(method, path, body=body, headers=h)
            r = c.getresponse()
            return r.status, r.headers, r.read()
        finally:
            c.close()

    def post(self, rest, obj, headers=None):
        return self.req("POST", API + "/" + rest, {"Content-Type": "application/json", **(headers or {})},
                        json.dumps(obj).encode())

    def ok(self, rest, obj, headers=None):
        st, h, raw = self.post(rest, obj, headers)
        self.assertEqual(st, 200, raw.decode("utf-8", "replace"))
        self.assertIn("application/json", h["Content-Type"])
        return json.loads(raw)

    def get(self, path=API, headers=None):
        st, h, raw = self.req("GET", path, headers)
        self.assertEqual(st, 200, raw)
        return json.loads(raw)

    def sessao(self, papel):
        server.NET_ON = True
        login = _remoto.usuario("u-" + papel, ["demandas"], chao=papel == "operador")   # operador = aparelho do chão
        server.SESSIONS[server._token_hash("tok-" + papel)] = {"exp": time.time() + 60, "usuario": login}
        return dict(NET, Cookie=server.COOKIE + "=tok-" + papel)

    def test_fechado_sem_env(self):
        os.environ.pop("NEST_LOCAL")
        self.assertNotIn("demandas", [m["name"] for m in json.loads(self.req("GET", "/api/modules")[2])["local"]])
        self.assertEqual(self.req("GET", "/local/demandas/demandas.js")[0], 404)
        self.assertEqual(self.req("GET", API)[0], 404)
        self.assertEqual(self.post("vista", {})[0], 404)

    def test_so_o_static_sai(self):
        mods = json.loads(self.req("GET", "/api/modules")[2])["local"]
        pagina = ["/local/demandas/demandas-fontes.css", "/local/demandas/demandas.css", "/local/demandas/demandas.js"]
        self.assertIn({"name": "demandas", "page": pagina}, mods)
        tipos = {"demandas.js": "text/javascript", "demandas.css": "text/css", "demandas-fontes.css": "text/css",
                 "bricolage-grotesque.woff2": "font/woff2", "figtree.woff2": "font/woff2"}
        for nome, tipo in tipos.items():
            st, h, raw = self.req("GET", "/local/demandas/" + nome)
            self.assertEqual(st, 200, nome)
            self.assertTrue(h["Content-Type"].startswith(tipo), (nome, h["Content-Type"]))
            self.assertEqual(raw, (HERE / nome).read_bytes())
        self.ok("setor/salvar", {"modo": "novo", "id": "PCP", "nome": "Planejamento", "icone": "🗂️", "cor": "#6366F1", "rev": 0})
        for nome in ("api.py", "CONTRATO.md", "contrato.json", "demandas_calc.py", "demandas_store.py",
                     "test_demandas_gate.py", "demandas.json", "../../server.py", "..%2F..%2Fserver.py", "x.woff2"):
            self.assertEqual(self.req("GET", "/local/demandas/" + nome)[0], 404, nome)

    def test_sessao_pela_rede(self):
        server.NET_ON = True
        self.assertEqual(self.req("GET", API, NET)[0], 401)
        self.assertEqual(self.post("vista", {}, NET)[0], 401)
        v = self.get(API, self.sessao("completo"))
        self.assertEqual(v["papel"], "adm")

    def test_tablet_do_chao_so_opera(self):
        self.ok("setor/salvar", {"modo": "novo", "id": "CNC", "nome": "Corte CNC", "icone": "⚙️", "cor": "#3B82F6", "rev": 0})
        self.ok("pessoa/salvar", {"modo": "novo", "nome": "Carlos", "setor": "CNC", "codigo": "1234", "rev": 0})
        h = self.sessao("operador")
        self.assertEqual(self.req("GET", "/local/demandas/demandas.js", h)[0], 200)
        pub = self.get(API, h)   # tela "quem é você?": só o necessário para escolher, sem demandas nem notas
        self.assertEqual(sorted(pub), ["pessoas", "setores"])
        self.assertNotIn("sal", json.dumps(pub))
        self.assertEqual(self.post("setor/salvar", {"modo": "novo", "id": "MAR", "nome": "Marcenaria", "icone": "🪚",
                                                    "cor": "#7A4419", "rev": 0}, h)[0], 403)   # a lista do servidor barra
        self.assertEqual(self.post("vista", {}, h)[0], 403)   # sem tk o módulo recusa: aqui não existe Escritório
        st, _, raw = self.post("entrar", {"pessoa": "p0", "codigo": "1234"}, h)
        self.assertEqual(st, 200, raw)
        tk = json.loads(raw)["tk"]
        v = self.ok("demanda/criar", {"tk": tk, "titulo": "Afiar a fresa 6 mm", "tipo": "man", "motivo": "Outro", "prio": "norm",
                                      "est": 30, "para": {"s": "CNC", "p": None}, "desc": ""}, h)
        self.assertEqual((v["papel"], len(v["demandas"])), ("pessoa", 1))
        self.assertEqual(self.post("crono", {"tk": tk, "dias": 7}, h)[0], 403)

    def test_corpo_ruim(self):
        self.assertEqual(self.req("POST", API + "/vista", {"Content-Type": "application/json"}, b"{x")[0], 400)
        self.assertEqual(self.req("POST", API + "/vista", {"Content-Type": "application/json"}, b"[1]")[0], 400)
        st, h, raw = self.post("demanda/aceitar", {"id": "SOL-1"})
        self.assertEqual((st, raw.decode()), (404, "Demanda não encontrada."))
        self.assertTrue(h["Content-Type"].startswith("text/plain"))   # a tela mostra o texto do erro

    def test_roteiro_da_tela(self):
        v = self.get()
        self.assertEqual((v["papel"], v["demandas"], v["eu"]), ("adm", [], None))
        for k in ("rev", "agora", "setores", "pessoas", "notas", "feed", "anexos_uso"):
            self.assertIn(k, v)
        for sid, nome in (("PCP", "Planejamento"), ("CNC", XSS)):
            self.ok("setor/salvar", {"modo": "novo", "id": sid, "nome": nome, "icone": "⚙️", "cor": "#3B82F6", "rev": 0})
        self.ok("pessoa/salvar", {"modo": "novo", "nome": "Helena", "setor": "PCP", "codigo": "1111", "rev": 0})
        v = self.ok("pessoa/salvar", {"modo": "novo", "nome": XSS, "setor": "CNC", "codigo": "2222", "rev": 0})
        self.assertEqual(v["setores"][1]["nome"], XSS)    # volta como dado; a tela escapa
        carlos = v["pessoas"][1]
        self.assertEqual(set(carlos), {"id", "nome", "setor", "mat", "ativo", "_rv"})

        st, _, raw = self.post("entrar", {"pessoa": carlos["id"], "codigo": "0000"})
        self.assertEqual((st, raw.decode()), (403, "Código errado."))
        e = self.ok("entrar", {"pessoa": "p0", "codigo": "1111"})
        tk_h = e["tk"]
        self.assertEqual(e["eu"], {"id": "p0", "nome": "Helena", "setor": "PCP", "mat": "M100"})
        self.assertEqual(e["vista"]["papel"], "pessoa")
        tk_c = self.ok("entrar", {"pessoa": carlos["id"], "codigo": "2222"})["tk"]

        v = self.ok("demanda/criar", {"tk": tk_h, "titulo": XSS, "tipo": "mat", "motivo": "Falta de material", "prio": "urg",
                                      "est": 90, "para": {"s": "CNC", "p": None}, "desc": "linha\nlinha"})
        d = v["demandas"][0]
        self.assertEqual((d["id"], d["titulo"], d["status"], d["de"]), ("SOL-1001", XSS, "new", {"s": "PCP", "p": "p0"}))
        for k in ("prazo", "atrasada", "espera", "execucao", "pausado", "total", "sla", "_rv"):
            self.assertIn(k, d)
        self.assertEqual(self.ok("vista", {"tk": tk_c})["notas"][0]["tipo"], "new")

        self.ok("demanda/aceitar", {"tk": tk_c, "id": "SOL-1001"})
        st, _, raw = self.post("demanda/aceitar", {"tk": tk_c, "id": "SOL-1001"})
        self.assertEqual((st, raw.decode()), (409, "A demanda não está mais aberta."))
        v = self.ok("demanda/pausar", {"tk": tk_c, "id": "SOL-1001", "motivo": "Máquina parada", "obs": XSS})
        self.assertEqual(v["demandas"][0]["pausas"][0]["obs"], XSS)
        self.ok("demanda/retomar", {"tk": tk_c, "id": "SOL-1001"})
        dados = base64.b64encode(JPG).decode()
        v = self.ok("anexo/enviar", {"tk": tk_c, "id": "SOL-1001", "nome": "foto.jpg", "dados": dados})
        a = v["demandas"][0]["anexos"][0]
        self.assertEqual((a["nome"], a["tipo"], a["por"]), ("foto.jpg", "jpg", XSS))
        self.assertEqual(self.ok("anexo/ler", {"tk": tk_h, "aid": a["id"]})["dados"], dados)
        self.assertEqual(self.get(API + "/anexo/" + a["id"])["dados"], dados)
        v = self.ok("demanda/concluir", {"tk": tk_c, "id": "SOL-1001", "nota": "ok"})
        self.assertEqual(v["demandas"][0]["status"], "done")
        st, _, raw = self.post("vista", {"tk": "inventado"})
        self.assertEqual((st, raw.decode()), (401, "Identifique-se de novo."))

        adm = self.get()
        self.assertEqual([n["tipo"] for n in adm["notas"]], ["pause", "urg"])
        self.assertEqual(adm["feed"][0]["msg"], "SOL-1001 · Concluída")
        self.assertEqual(adm["anexos_uso"]["bytes"], len(JPG))
        self.assertEqual(self.ok("historico", {"de": 0, "ate": adm["agora"]})["demandas"][0]["id"], "SOL-1001")
        c = self.ok("crono", {"dias": 1})
        self.assertEqual((c["kpis"]["concluidas"], c["ranking"][0]["p"]), (1, carlos["id"]))
        self.assertEqual(self.ok("sair", {"tk": tk_c}), {"ok": True})
        self.assertEqual(self.post("vista", {"tk": tk_c})[0], 401)
        self.assertEqual(json.loads((self.data / "demandas.json").read_text(encoding="utf-8"))["rev"],
                         self.get()["rev"])


if __name__ == "__main__":
    unittest.main()

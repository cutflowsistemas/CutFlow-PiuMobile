"""Custos pelo servidor (módulo local): liga só com NEST_LOCAL=1, exige sessão pela rede, valida entrada,
dá 409 em linha mudada, calcula o caso feito à mão e só grava data/custos.json.

Usa o api.py real desta pasta, com os dados num diretório temporário (NEST_DATA).
"""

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
sys.path.insert(0, str(HERE))
os.environ.setdefault("NEST_DATA", tempfile.mkdtemp(prefix="nest-cus-"))
import server
from http.server import ThreadingHTTPServer

from test_custos_calc import DOC, EV, KEY, PLAN, producao

TAB = "aaaaaaaa-1111"
B = "/api/local/custos"


class CustosGateTests(unittest.TestCase):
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
        self.data = Path(tempfile.mkdtemp(prefix="nest-cus-data-"))
        os.environ.update(NEST_DATA=str(self.data), NEST_LOCAL="1", NEST_LOCAL_DIR=str(HERE.parent))
        server.NET_ON = False

    def tearDown(self):
        server.NET_ON = False
        server.SESSIONS.clear()
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def seed(self):
        store_doc = {"version": 1, "rev": 3, "plans": [{**PLAN, "nestAt": "2026-10-20T09:00:00",
                                                         "cutList": [{"nn": "01", "key": KEY, "products": ["Mesa"]}]}],
                     "products": [{"id": "prA", "name": "<img src=x onerror=alert(1)>"}, {"id": "prB", "name": "Banco"}]}
        (self.data / "store.json").write_text(json.dumps(store_doc), encoding="utf-8")
        (self.data / "plan_p1.json").write_text(json.dumps(DOC), encoding="utf-8")

    def req(self, method, path, headers=None, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            h = {"Host": "127.0.0.1:%d" % self.port, **(headers or {})}
            for k, v in h.items():
                c.putheader(k, v)
            c.endheaders(body)
            r = c.getresponse()
            return r.status, r.read()
        finally:
            c.close()

    def get(self, path, headers=None):
        return self.req("GET", path, headers)

    def post(self, path, obj, headers=None):
        body = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        return self.req("POST", path, {"Content-Type": "application/json", "Content-Length": str(len(body)), **(headers or {})}, body)

    def ok(self, resp):
        st, raw = resp
        self.assertEqual(st, 200, raw)
        return json.loads(raw)

    def up(self, rev, entity, row):
        return self.ok(self.post(B + "/upsert", {"rev": rev, "entity": entity, "row": row}))

    # ---------- carga e acesso ----------
    def test_fechado_sem_env(self):
        os.environ.pop("NEST_LOCAL")
        self.assertEqual(json.loads(self.get("/api/modules")[1])["local"], [])
        self.assertEqual(self.get("/local/custos/custos.js")[0], 404)
        self.assertEqual(self.get(B)[0], 404)
        self.assertEqual(self.post(B + "/upsert", {})[0], 404)

    def test_pagina_e_arquivos(self):
        mods = json.loads(self.get("/api/modules")[1])["local"]
        self.assertIn({"name": "custos", "page": ["/local/custos/custos.css", "/local/custos/custos.js"]}, mods)
        self.assertEqual(self.get("/local/custos/custos.js")[0], 200)
        from email.utils import formatdate
        lm = formatdate(int((HERE / "custos.js").stat().st_mtime), usegmt=True)
        self.assertEqual(self.get("/local/custos/custos.js", {"If-Modified-Since": lm}), (304, b""))   # navegador já tem
        self.assertEqual(self.get("/local/custos/custos.js", {"If-Modified-Since": "Thu, 01 Jan 1998 00:00:00 GMT"})[0], 200)
        for path in ("/local/custos/api.py", "/local/custos/custos_calc.py", "/local/custos/test_custos_gate.py",
                     "/local/custos/../../server.py"):
            self.assertEqual(self.get(path)[0], 404, path)

    def test_sessao_exigida_pela_rede(self):
        server.NET_ON = True
        server.SESSIONS.clear()
        ip = "200.1.2.3"
        tunel = {"Host": "abc-def.trycloudflare.com", "Cf-Connecting-Ip": ip}
        self.assertEqual(self.get(B, tunel)[0], 401)
        self.assertEqual(self.post(B + "/upsert", {"rev": 0, "entity": "config", "row": {"refugoPct": 5}}, tunel)[0], 401)
        self.assertFalse((self.data / "custos.json").exists())
        cookie = "%s=%s" % (server.COOKIE, server.check_pin(ip, server.net_config()["pin"]))
        self.assertEqual(self.get(B, {**tunel, "Cookie": cookie})[0], 200)

    # ---------- sem dados ----------
    def test_sem_dados_nunca_500(self):
        doc = self.ok(self.get(B))
        self.assertEqual((doc["rev"], doc["precos"], doc["planos"]), (0, [], []))
        self.assertEqual(doc["etapas"], [{"id": "corte", "nome": "Corte"}])
        self.assertEqual(self.get(B + "/plano/p1")[0], 404)
        for bad in ("/plano/..%2Fstore", "/plano/a/b", "/plano/", "/plano/" + "x" * 65):
            self.assertEqual(self.get(B + bad)[0], 400, bad)
        self.assertEqual(self.get(B + "/nada")[0], 404)
        # Planejamento sem arquivo de encaixe: custo vazio com aviso.
        (self.data / "store.json").write_text(json.dumps({"plans": [{"id": "p2", "name": "Vazio"}]}), encoding="utf-8")
        out = self.ok(self.get(B + "/plano/p2"))
        self.assertEqual(out["chapas"], [])
        self.assertIn("Planejamento sem encaixe salvo.", out["avisos"])
        # Arquivo do planejamento estragado e producao.json ilegível: 400 ou custo sem tempo, nunca 500.
        (self.data / "plan_p2.json").write_text("{nao json", encoding="utf-8")
        (self.data / "producao.json").write_text("[1,2", encoding="utf-8")
        self.assertEqual(self.get(B + "/plano/p2")[0], 400)
        (self.data / "plan_p2.json").write_text(json.dumps({"parts": 5, "nest": {"res": []}}), encoding="utf-8")
        (self.data / "plan_p2.json.bak").unlink(missing_ok=True)
        self.assertEqual(self.get(B + "/plano/p2")[0], 200)
        self.assertEqual((self.data / "producao.json").read_text(encoding="utf-8"), "[1,2")   # nunca grava no vizinho

    def test_planos_trazem_op_cliente_produtos(self):
        self.seed()
        store_doc = json.loads((self.data / "store.json").read_text(encoding="utf-8"))
        store_doc["plans"][0].update(op="OP-7", client="Cliente <b>", items=[{"id": "prA", "qty": 2}, {"id": "prB"}, {"id": ["x"]}, "y"])
        (self.data / "store.json").write_text(json.dumps(store_doc), encoding="utf-8")
        p = self.ok(self.get(B))["planos"][0]
        self.assertEqual((p["op"], p["cliente"]), ("OP-7", "Cliente <b>"))
        self.assertEqual(p["produtos"], sorted(["<img src=x onerror=alert(1)>", "Banco"]))
        store_doc["plans"][0].update(op=5, client=None, items="x")
        (self.data / "store.json").write_text(json.dumps(store_doc), encoding="utf-8")
        p = self.ok(self.get(B))["planos"][0]
        self.assertEqual((p["op"], p["cliente"], p["produtos"]), ("", "", []))

    # ---------- validação ----------
    def test_numeros_e_textos_invalidos_400(self):
        doc = self.ok(self.get(B))
        rev = doc["rev"]
        bad = [("precos", {"key": KEY, "modo": "chapa", "valor": float("nan")}),
               ("precos", {"key": KEY, "modo": "chapa", "valor": float("inf")}),
               ("precos", {"key": KEY, "modo": "chapa", "valor": -1}),
               ("precos", {"key": KEY, "modo": "chapa", "valor": 1e300}),
               ("precos", {"key": KEY, "modo": "chapa", "valor": "10"}),
               ("precos", {"key": KEY, "modo": "chapa", "valor": True}),
               ("precos", {"key": KEY, "modo": "kg", "valor": 1}),
               ("precos", {"key": "", "modo": "chapa", "valor": 1}),
               ("precos", {"key": "x" * 121, "modo": "chapa", "valor": 1}),
               ("precos", {"key": "a\nb", "modo": "chapa", "valor": 1}),
               ("precos", {"id": "../x", "key": KEY, "modo": "chapa", "valor": 1}),
               ("horas", {"id": "corte", "valor": -5}),
               ("horas", {"id": "corte", "valor": 1e8}),
               ("horas", {"id": "<b>", "valor": 5}),
               ("horas", {"valor": 5}),
               ("config", {"refugoPct": 101}),
               ("config", {"refugoPct": None})]
        for entity, row in bad:
            body = json.dumps({"rev": rev, "entity": entity, "row": row}).encode()   # NaN/Infinity viajam como no JS antigo
            st, raw = self.post(B + "/upsert", body)
            self.assertEqual(st, 400, (entity, row, raw))
        for body in ({"rev": rev, "entity": "outra", "row": {}}, {"rev": rev, "entity": "precos", "row": []},
                     {"rev": rev, "entity": "config", "id": "config"}):
            self.assertEqual(self.post(B + "/upsert" if "row" in body else B + "/delete", body)[0], 400, body)
        self.assertEqual(self.post(B + "/upsert", b"[1]")[0], 400)
        self.assertFalse((self.data / "custos.json").exists())
        doc = self.up(rev, "precos", {"key": KEY, "modo": "chapa", "valor": 1})
        self.assertEqual(self.post(B + "/upsert", {"rev": doc["rev"], "entity": "precos",
                                                   "row": {"key": KEY, "modo": "m2", "valor": 2}})[0], 400)   # chave repetida

    def test_xss_vira_texto(self):
        nome = "<img src=x onerror=alert(1)>"
        doc = self.up(0, "precos", {"key": nome, "modo": "chapa", "valor": 1, "admin": True, "_rv": 10 ** 9})
        row = doc["precos"][0]
        self.assertEqual(row["key"], nome)
        self.assertNotIn("admin", row)
        self.assertEqual(row["_rv"], doc["rev"])
        src = (HERE / "custos.js").read_text(encoding="utf-8")
        self.assertEqual(src.count("innerHTML"), 2)          # só o ícone e o botão, texto fixo
        self.assertNotIn("insertAdjacentHTML", src)
        self.assertNotIn("outerHTML", src)

    # ---------- concorrência ----------
    def test_conflito_rv_409(self):
        doc = self.up(0, "precos", {"key": "A · 1 mm", "modo": "chapa", "valor": 1})
        doc = self.up(doc["rev"], "precos", {"key": "B · 1 mm", "modo": "chapa", "valor": 1})
        a, b = doc["precos"]
        rev = doc["rev"]
        self.up(rev, "precos", {**a, "valor": 2})
        self.up(rev, "precos", {**b, "valor": 3})                       # outra linha, mesma rev velha: grava
        st, raw = self.post(B + "/upsert", {"rev": rev, "entity": "precos", "row": {**a, "valor": 9}})
        self.assertEqual(st, 409, raw)
        self.assertEqual(self.post(B + "/delete", {"rev": rev, "entity": "precos", "id": a["id"]})[0], 409)
        self.assertEqual(self.post(B + "/upsert", {"entity": "precos", "row": {**a, "valor": 9}})[0], 409)   # sem rev
        doc = self.ok(self.get(B))
        self.assertEqual({p["key"]: p["valor"] for p in doc["precos"]}, {"A · 1 mm": 2, "B · 1 mm": 3})
        doc = self.ok(self.post(B + "/delete", {"rev": doc["rev"], "entity": "precos", "id": a["id"]}))
        self.assertEqual(self.post(B + "/delete", {"rev": doc["rev"], "entity": "precos", "id": a["id"]})[0], 404)
        self.assertEqual(json.loads(self.post("/api/presence", {"tab": TAB})[1])["local"]["custos"], doc["rev"])

    # ---------- custo ----------
    def cadastro(self, modo="chapa", valor=100):
        doc = self.ok(self.get(B))
        doc = self.up(doc["rev"], "precos", {"key": KEY, "modo": modo, "valor": valor})
        return self.up(doc["rev"], "horas", {"id": "corte", "valor": 60})

    def test_custo_sem_producao(self):
        self.seed()
        self.cadastro()
        out = self.ok(self.get(B + "/plano/p1"))
        self.assertEqual(out["etapas"][0]["origem"], "sem_tempo")
        self.assertAlmostEqual(out["totais"]["total"], 100.0)
        self.assertEqual(out["totais"]["contornos"], 4)
        self.assertAlmostEqual(out["totais"]["corte_mm"], 1040)
        self.assertEqual(next(p for p in out["produtos"] if p["id"] == "prA")["nome"], "<img src=x onerror=alert(1)>")

    def test_custo_com_tempo_real_e_so_tp(self):
        self.seed()
        self.cadastro()
        (self.data / "producao.json").write_text(json.dumps(producao(EV)), encoding="utf-8")
        out = self.ok(self.get(B + "/plano/p1"))
        self.assertEqual(out["etapas"][0]["origem"], "real")
        self.assertAlmostEqual(out["totais"]["total"], 140.0)
        (self.data / "producao.json").write_text(json.dumps(producao((), [{"produto": "prA", "etapa": "corte", "tp_s": 600}])), encoding="utf-8")
        out = self.ok(self.get(B + "/plano/p1"))
        self.assertEqual(out["etapas"][0]["origem"], "tp")
        self.assertAlmostEqual(out["totais"]["total"], 120.0)

    def test_op_arquivada_pela_producao_segue_com_tempo_real(self):
        self.seed()
        self.cadastro()
        cheio = producao(EV)
        principal = dict(cheio, ops=[], tarefas=[], eventos=[])
        # o principal vence: a tarefa t1 repetida no arquivo com outro evento não soma de novo
        arquivo = {"ops": cheio["ops"], "tarefas": cheio["tarefas"], "eventos": cheio["eventos"]}
        (self.data / "producao.json").write_text(json.dumps(principal), encoding="utf-8")
        (self.data / "producao-arquivo.json").write_text(json.dumps(arquivo), encoding="utf-8")
        out = self.ok(self.get(B + "/plano/p1"))
        self.assertEqual(out["etapas"][0]["origem"], "real")
        self.assertAlmostEqual(out["totais"]["total"], 140.0)   # o mesmo de antes de arquivar
        dup = dict(cheio, eventos=[EV[1], EV[2]])   # t1 no principal só com 10 min
        (self.data / "producao.json").write_text(json.dumps(dup), encoding="utf-8")
        self.assertAlmostEqual(self.ok(self.get(B + "/plano/p1"))["totais"]["total"], 110.0)
        (self.data / "producao-arquivo.json").write_text("[1,2", encoding="utf-8")   # arquivo estragado: ignora
        self.assertAlmostEqual(self.ok(self.get(B + "/plano/p1"))["totais"]["total"], 110.0)

    def test_preco_por_chapa_e_por_m2(self):
        self.seed()
        doc = self.cadastro("chapa", 100)
        self.assertAlmostEqual(self.ok(self.get(B + "/plano/p1"))["totais"]["material"], 100.0)
        self.up(doc["rev"], "precos", {**doc["precos"][0], "modo": "m2", "valor": 300})
        self.assertAlmostEqual(self.ok(self.get(B + "/plano/p1"))["totais"]["material"], 150.0)

    def test_so_grava_custos_json(self):
        self.seed()
        (self.data / "producao.json").write_text(json.dumps(producao(EV)), encoding="utf-8")
        kept = {p.name: p.read_bytes() for p in self.data.iterdir()}
        self.cadastro()
        self.ok(self.get(B + "/plano/p1"))
        for name, blob in kept.items():
            self.assertEqual((self.data / name).read_bytes(), blob, name)
        novos = {p.name for p in self.data.iterdir() if p.is_file()} - set(kept)   # logs/ é do servidor
        self.assertTrue(novos <= {"custos.json", "custos.json.bak"}, novos)


if __name__ == "__main__":
    unittest.main()

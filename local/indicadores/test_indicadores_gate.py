"""Indicadores pelo servidor (módulo local): liga só com NEST_LOCAL=1, exige sessão pela rede, só lê.

Usa o api.py real desta pasta, com os dados num diretório temporário (NEST_DATA).
"""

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
os.environ.setdefault("NEST_DATA", tempfile.mkdtemp(prefix="nest-ind-"))
import server  # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402
from test_indicadores_calc import KEY, sample_prod  # noqa: E402

XSS = '<img src=x onerror="alert(1)">'
P = "/api/local/indicadores/painel/"


def seed(data: Path, with_prod: bool = False) -> None:
    plans = [
        {"id": "pl1", "name": "Pedido 1", "client": "ACME", "op": "77", "due": "2026-01-01", "status": "cortado", "createdAt": "2026-10-01T08:00:00",
         "cutList": [{"nn": "01", "key": KEY, "products": ["Mesa"]}, {"nn": "02", "key": KEY, "products": ["Mesa"]}],
         "cut": {"01": "2026-10-20T10:00:00", "02": "2026-10-21T09:00:00"}},
        {"id": "pl2", "name": XSS, "client": XSS, "due": "2026-01-01", "status": "entregue", "statusAt": "2026-10-20T12:00:00"},
        {"id": "pl3", "name": "Estranho", "status": "xx", "cut": "nada", "cutList": "ruim", "items": None, "due": 5},
        "não é planejamento",
    ]
    store = {"version": 1, "rev": 4, "plans": plans, "products": [{"id": "pr1", "name": "Mesa " + XSS}]}
    (data / "store.json").write_text(json.dumps(store), encoding="utf-8")
    plan = {"rev": 1, "parts": [{"id": 1, "A": 1000000, "product": "pr1", "rank": 0}, {"id": 2, "A": 500000, "product": "pr1", "rank": 0}],
            "groups": {KEY: {"w": 2000, "h": 1000}},
            "nest": {"savedAt": "2026-10-19T08:00:00", "sheets": 2, "res": {KEY: {"sheets": [[{"id": 1}, {"id": 2}], [{"id": 2}]]}}}}
    (data / "plan_pl1.json").write_text(json.dumps(plan), encoding="utf-8")
    (data / "product_pr1.json").write_text(json.dumps({"rev": 1, "name": "Mesa", "parts": []}), encoding="utf-8")
    exp = [{"t": "2026-10-20T10:00:00", "kind": "export"}, {"t": "2026-10-22T10:00:00", "kind": "export"}, {"t": "2026-09-01T10:00:00", "kind": "export"}]
    (data / "exports.jsonl").write_text("\n".join(json.dumps(e) for e in exp) + "\nlixo\n", encoding="utf-8")
    if with_prod:
        (data / "producao.json").write_text(json.dumps(sample_prod()), encoding="utf-8")


class IndicadoresGateTests(unittest.TestCase):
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
        self.data = Path(tempfile.mkdtemp(prefix="nest-ind-data-"))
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

    def get(self, path):
        st, h, raw = self.req("GET", path)
        self.assertEqual(st, 200, raw)
        self.assertIn("application/json", h["Content-Type"])
        return json.loads(raw)

    def snapshot(self):
        return {p.name: p.read_bytes() for p in self.data.iterdir() if p.is_file()}   # logs/ é do servidor

    def test_fechado_sem_env(self):
        os.environ.pop("NEST_LOCAL")
        self.assertNotIn("indicadores", [m["name"] for m in json.loads(self.req("GET", "/api/modules")[2])["local"]])
        self.assertEqual(self.req("GET", "/local/indicadores/indicadores.js")[0], 404)
        self.assertEqual(self.req("GET", P + "2026-10-01/2026-10-02")[0], 404)

    def test_pagina_e_arquivos(self):
        mods = json.loads(self.req("GET", "/api/modules")[2])["local"]
        self.assertIn({"name": "indicadores", "page": ["/local/indicadores/indicadores.css", "/local/indicadores/indicadores.js"]}, mods)
        for path in ("/local/indicadores/api.py", "/local/indicadores/indicadores_calc.py", "/local/indicadores/test_indicadores_gate.py",
                     "/local/indicadores/../../server.py"):
            self.assertEqual(self.req("GET", path)[0], 404, path)

    def test_sessao_pela_rede(self):
        server.NET_ON = True
        net = {"Host": "abc-def.trycloudflare.com", "Cf-Connecting-Ip": "200.1.2.3"}
        self.assertEqual(self.req("GET", P + "2026-10-01/2026-10-02", net)[0], 401)
        server.usuarios.criar({"login": "ind", "senha": "senha-teste-123", "modulos": ["indicadores"]},
                              server.usuarios.modulos_conhecidos(server.local_modules().keys()))
        server.SESSIONS[server._token_hash("tok-ind")] = {"exp": time.time() + 60, "usuario": "ind"}
        self.assertEqual(self.req("GET", P + "2026-10-01/2026-10-02", dict(net, Cookie=server.COOKIE + "=tok-ind"))[0], 200)

    def test_sem_dados(self):
        out = self.get(P + "2026-10-01/2026-10-07")
        self.assertEqual(out["cards"]["total"], 0)
        self.assertEqual(out["cards"]["chapas"], 0)
        self.assertEqual(out["cards"]["exportacoes"], 0)
        self.assertEqual(len(out["dias"]), 7)
        self.assertIsNone(out["producao"])

    def test_planos_sem_producao(self):
        seed(self.data)
        before = self.snapshot()
        out = self.get(P + "2026-10-19/2026-10-25")
        c = out["cards"]
        self.assertEqual(c["status"], {"planejado": 1, "encaixado": 0, "em_corte": 0, "cortado": 1, "entregue": 1})
        self.assertEqual((c["total"], c["atrasados"], c["chapas"], c["exportacoes"]), (3, 1, 2, 2))
        # chapas 2000×1000: (1,0 + 0,5) e 0,5 m² de peça em 4 m² de chapa
        self.assertEqual((c["aproveitamento"], c["refugo_m2"]), (50.0, 2.0))
        self.assertEqual(out["por_material"], [{"key": KEY, "chapas": 2, "aproveitamento": 50.0}])
        self.assertEqual(out["produtos"], [{"nome": "Mesa " + XSS, "pecas": 3, "area_m2": 2.0}])
        self.assertEqual({d["dia"]: d["chapas"] for d in out["dias"] if d["chapas"]}, {"2026-10-20": 1, "2026-10-21": 1})
        self.assertEqual([f["n"] for f in out["funil"]], [3, 2, 2, 2, 1])
        self.assertIsNone(out["producao"])
        self.assertIn(XSS, out["opcoes"]["clientes"])
        self.assertIn(XSS, [p["nome"] for p in out["planos"]])   # nome volta como dado, sem escape nem corte
        self.assertEqual(self.snapshot(), before)               # o painel não grava nada

        day = self.get(P + "2026-10-21/2026-10-21")["cards"]
        self.assertEqual((day["chapas"], day["aproveitamento"]), (1, 25.0))
        enc = lambda s: "".join("%%%02X" % b for b in s.encode("utf-8"))
        self.assertEqual(self.get(P + "2026-10-19/2026-10-25/%s/-" % enc(KEY))["cards"]["chapas"], 2)
        self.assertEqual(self.get(P + "2026-10-19/2026-10-25/Outro/-")["cards"]["chapas"], 0)
        cli = self.get(P + "2026-10-19/2026-10-25/-/%s" % enc(XSS))
        self.assertEqual((cli["cards"]["total"], cli["filtros"]["cliente"]), (1, XSS))

    def test_planejamento_corrompido_nao_derruba(self):
        seed(self.data)
        (self.data / "plan_pl1.json").write_text("{quebrado", encoding="utf-8")
        c = self.get(P + "2026-10-19/2026-10-25")["cards"]
        self.assertEqual((c["chapas"], c["aproveitamento"]), (2, None))

    def test_com_producao(self):
        seed(self.data, with_prod=True)
        p = self.get(P + "2026-10-19/2026-10-25")["producao"]
        self.assertEqual(p["eficiencia_etapa"][0]["eficiencia"], 66.7)
        self.assertEqual({r["nome"]: r["eficiencia"] for r in p["eficiencia_operador"]}, {"João": 60.0, "<script>x</script>": 100.0})
        self.assertEqual([(r["motivo"], r["acumulado"]) for r in p["paradas"]], [("falta de material", 75.0), ("setup", 100.0)])
        ops = {r["numero"]: r for r in p["ops"]}
        self.assertEqual((ops["OP-0001"]["previsto_s"], ops["OP-0001"]["real_s"], ops["OP-0001"]["lead_s"]), (1200.0, 1800.0, 12000.0))
        self.assertEqual(p["ao_vivo"][0]["operador"], "<script>x</script>")
        (self.data / "producao.json").write_text("[1,", encoding="utf-8")   # corrompido = como se não houvesse
        self.assertIsNone(self.get(P + "2026-10-19/2026-10-25")["producao"])

    def test_op_arquivada_pela_producao_segue_no_painel(self):
        seed(self.data, with_prod=True)
        antes = self.get(P + "2026-10-19/2026-10-25")["producao"]
        cheio = sample_prod()
        principal = dict(cheio, ops=[], tarefas=[], eventos=[])
        (self.data / "producao.json").write_text(json.dumps(principal), encoding="utf-8")
        (self.data / "producao-arquivo.json").write_text(
            json.dumps({k: cheio[k] for k in ("ops", "tarefas", "eventos")}), encoding="utf-8")
        self.assertEqual(self.get(P + "2026-10-19/2026-10-25")["producao"], antes)   # igual a antes de arquivar
        # o principal vence: o que está nos dois não conta duas vezes
        (self.data / "producao.json").write_text(json.dumps(cheio), encoding="utf-8")
        self.assertEqual(self.get(P + "2026-10-19/2026-10-25")["producao"], antes)
        (self.data / "producao-arquivo.json").write_text("[1,", encoding="utf-8")   # estragado: só some o histórico
        (self.data / "producao.json").write_text(json.dumps(principal), encoding="utf-8")
        self.assertEqual(self.get(P + "2026-10-19/2026-10-25")["producao"]["ops"], [])

    def test_entradas_invalidas(self):
        for bad in ("2026-13-01/2026-10-01", "2026-02-30/2026-03-01", "x/2026-10-01", "2026-10-10/2026-10-01",
                    "2025-01-01/2026-10-01", "2026-10-01/2026-10-02/%00/-", "2026-10-01/2026-10-02/%FF/-",
                    "2026-10-01/2026-10-02/" + "a" * 300 + "/-", "2026-10-01/2026-10-02/..%2F..%2Fx%0A/-", "+2026-10-01/2026-10-02"):
            self.assertEqual(self.req("GET", P + bad)[0], 400, bad)
        for bad in ("painel/2026-10-01", "painel/2026-10-01/2026-10-02/a", "outra", ""):
            self.assertEqual(self.req("GET", "/api/local/indicadores/" + bad)[0], 404, bad)
        self.assertEqual(self.req("GET", P + "2025-09-01/2026-10-04")[0], 200)   # 399 dias: no teto
        self.assertEqual(self.req("POST", P + "2026-10-01/2026-10-02", {"Content-Type": "application/json"}, b"{}")[0], 404)


if __name__ == "__main__":
    unittest.main()

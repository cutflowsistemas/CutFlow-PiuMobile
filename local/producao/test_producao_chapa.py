"""Chapa da tarefa (GET chapa/<tarefa>): transformação feita à mão, NN pelo rank, shape do snap, seq, erros e só leitura."""

import http.client
import importlib.util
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
os.environ.setdefault("NEST_DATA", tempfile.mkdtemp(prefix="nest-prod-"))

import store

_spec = importlib.util.spec_from_file_location("producao_api_chapa", HERE / "api.py")
api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(api)

KEY = "MDF · 15 mm"
RECT_FURO = [[[0, 0], [100, 0], [100, 50], [0, 50]], [[10, 10], [20, 10], [20, 20], [10, 20]]]
QUAD = [[[0, 0], [10, 0], [10, 10], [0, 10]]]
PLAN_DOC = {
    "parts": [{"id": "a", "name": "Mesa · Tampo", "product": "pr1", "rank": 2, "color": "#123456", "rings": RECT_FURO},
              {"id": "b", "name": "Cadeira · Pé", "product": "pr2", "rank": 1, "rings": QUAD}],
    "groups": {KEY: {"w": 1000, "h": 500}},
    "nest": {"res": {KEY: {"sheets": [[{"id": "a", "x": 10, "y": 20, "a": 90, "mi": 1}],
                                      [{"id": "b", "x": 200, "y": 0, "a": 0, "mi": 0},
                                       {"id": "b", "x": 0, "y": 0, "a": 0, "mi": 0}]]}},
             "snap": {"opt": {"mar": 3}, "groups": {KEY: {
                 "w": 1000, "h": 500, "used": {"gap": 5, "mar": 10},
                 "shape": {"outline": [[0, 0], [1000, 0], [1000, 500], [0, 500]],
                           "holes": [[[900, 400], [950, 400], [950, 450], [900, 450]]]}}}}},
}
PLAN = {"id": "pl1", "name": "P", "items": [{"id": "pr1", "qty": 1}], "cut": {},
        "cutList": [{"nn": "01", "key": KEY}, {"nn": "02", "key": KEY}]}


class Base(unittest.TestCase):
    def setUp(self):
        self._data = os.environ.get("NEST_DATA")
        self.dir = Path(tempfile.mkdtemp(prefix="prod-chapa-"))
        os.environ["NEST_DATA"] = str(self.dir)
        store._write({**store.empty(), "plans": [PLAN], "products": [{"id": "pr1", "name": "Mesa"}]})
        self.plan_file(PLAN_DOC)
        doc = api.handle("POST", "op/gerar", {"plan": "pl1", "rev": 0}, {})
        self.t = {t["chapa"]: t["id"] for t in doc["tarefas"]}

    def tearDown(self):
        if self._data is None:
            os.environ.pop("NEST_DATA", None)
        else:
            os.environ["NEST_DATA"] = self._data

    def plan_file(self, obj):
        (self.dir / "plan_pl1.json").write_text(obj if isinstance(obj, str) else json.dumps(obj), encoding="utf-8")

    def chapa(self, tid):
        return api.handle("GET", "chapa/" + tid, {}, {})

    def status(self, tid):
        with self.assertRaises(api.ApiError) as ctx:
            self.chapa(tid)
        return ctx.exception.status


class ChapaTests(Base):
    def test_transformacao_a_mao_shape_e_aproveitamento(self):
        out = self.chapa(self.t["02"])   # rank 2: a chapa da Mesa é a segunda
        self.assertEqual(set(out), {"nn", "key", "w", "h", "mar", "shape", "aproveitamento", "total", "pecas", "legenda", "seq"})
        self.assertEqual((out["nn"], out["key"], out["w"], out["h"], out["mar"], out["total"]), ("02", KEY, 1000, 500, 10, 1))
        p = out["pecas"][0]
        self.assertEqual({k: p[k] for k in ("n", "nome", "produto", "cor")}, {"n": 1, "nome": "Tampo", "produto": "Mesa", "cor": "#123456"})
        # espelha x, gira 90° anti-horário, encosta em 0,0 e soma x=10, y=20
        self.assertEqual(p["rings"], [[[60, 120], [60, 20], [10, 20], [10, 120]], [[50, 110], [50, 100], [40, 100], [40, 110]]])
        self.assertEqual(out["shape"], PLAN_DOC["nest"]["snap"]["groups"][KEY]["shape"])
        self.assertAlmostEqual(out["aproveitamento"], round(4900 / (500000 - 2500), 4))
        self.assertEqual(out["legenda"], [{"nome": "Mesa · Tampo", "qtd": 1, "cor": "#123456", "produto": "Mesa", "peca": "Tampo", "nums": [1]}])

    def test_nn_pelo_rank_n_por_x_e_paleta(self):
        out = self.chapa(self.t["01"])
        self.assertEqual(out["total"], 2)
        self.assertEqual([p["n"] for p in out["pecas"]], [1, 2])
        self.assertEqual(out["pecas"][0]["rings"][0][1], [10, 0])     # x=0 vem antes de x=200
        self.assertEqual(out["pecas"][1]["rings"][0][0], [200, 0])
        self.assertEqual({p["produto"] for p in out["pecas"]}, {"Cadeira"})   # sem cadastro: começo do nome
        self.assertEqual(out["pecas"][0]["cor"], "#a78bfa")             # 2º tipo de peça da lista
        self.assertEqual(out["legenda"], [{"nome": "Cadeira · Pé", "qtd": 2, "cor": "#a78bfa", "produto": "Cadeira", "peca": "Pé", "nums": [1, 2]}])
        self.assertEqual([p["g"] for p in out["pecas"]], [0, 0])        # índice da linha da legenda

    def test_legenda_por_produto_e_ordem_natural(self):
        doc = json.loads(json.dumps(PLAN_DOC))
        nomes = ["AMY ILHA SB · JENNER POL 10", "BOB · Tampo", "AMY ILHA SB · JENNER POL 2", "AMY ILHA SB · JENNER POL 17"]
        doc["parts"] += [{"id": "p%d" % i, "name": n, "product": "px", "rank": 3, "rings": QUAD} for i, n in enumerate(nomes)]
        doc["nest"]["res"][KEY]["sheets"][0] = [{"id": f, "x": x, "y": 0, "a": 0, "mi": 0}
                                                for f, x in (("p0", 0), ("p1", 100), ("p2", 200), ("p3", 300), ("p2", 400))]
        self.plan_file(doc)
        out = self.chapa(self.t["02"])
        leg = out["legenda"]
        self.assertEqual([(L["produto"], L["peca"], L["nums"], L["qtd"]) for L in leg],
                         [("AMY ILHA SB", "JENNER POL 2", [3, 5], 2), ("AMY ILHA SB", "JENNER POL 10", [1], 1),
                          ("AMY ILHA SB", "JENNER POL 17", [4], 1), ("BOB", "Tampo", [2], 1)])
        for p in out["pecas"]:   # g aponta para a linha certa depois de reordenar
            self.assertEqual(leg[p["g"]]["nome"], p["produto"] + " · " + p["nome"])
            self.assertIn(p["n"], leg[p["g"]]["nums"])

    def test_sem_shape_usa_retangulo(self):
        doc = json.loads(json.dumps(PLAN_DOC))
        del doc["nest"]["snap"]["groups"][KEY]["shape"]
        self.plan_file(doc)
        out = self.chapa(self.t["02"])
        self.assertIsNone(out["shape"])
        self.assertAlmostEqual(out["aproveitamento"], round(4900 / 500000, 4))

    def test_seq_mesma_op_e_etapa(self):
        self.assertEqual(self.chapa(self.t["01"])["seq"], {"atual": 1, "total": 2, "anterior": None, "proxima": self.t["02"]})
        self.assertEqual(self.chapa(self.t["02"])["seq"], {"atual": 2, "total": 2, "anterior": self.t["01"], "proxima": None})

    def test_erros(self):
        rev = api.handle("GET", "", {}, {})["rev"]
        doc = api.handle("POST", "etapa/salvar", {"rev": rev, "row": {"nome": "Montagem", "por": "produto"}}, {})
        doc = api.handle("POST", "op/gerar", {"plan": "pl1", "rev": doc["rev"]}, {})
        prod = next(t["id"] for t in doc["tarefas"] if t.get("produto"))
        self.assertEqual(self.status(prod), 400)
        self.assertEqual(self.status("t_nada"), 404)
        self.assertEqual(self.status("../x"), 400)
        self.plan_file({k: v for k, v in PLAN_DOC.items() if k != "nest"})
        self.assertEqual(self.status(self.t["01"]), 404)
        self.plan_file("{corrompido")
        self.assertEqual(self.status(self.t["01"]), 404)
        self.plan_file({"parts": "x", "nest": {"res": {KEY: "x"}}})
        self.assertEqual(self.status(self.t["01"]), 404)
        self.plan_file({"parts": "x", "nest": {"res": {KEY: {"sheets": [["x", {"id": []}]]}}}})   # lixo: chapa vazia, sem 500
        self.assertEqual(self.chapa(self.t["01"])["total"], 0)

    def test_limite_413(self):
        old = api.MAX_PECAS_CHAPA, api.MAX_PONTOS_CHAPA
        try:
            api.MAX_PECAS_CHAPA = 1
            self.assertEqual(self.status(self.t["01"]), 413)
            api.MAX_PECAS_CHAPA, api.MAX_PONTOS_CHAPA = old[0], 7   # a Mesa tem 8 pontos
            self.assertEqual(self.status(self.t["02"]), 413)
        finally:
            api.MAX_PECAS_CHAPA, api.MAX_PONTOS_CHAPA = old

    def test_cache_pela_data_do_encaixe_e_fora_do_lock(self):
        api._CH.clear()
        real, lidas, travado = store.load_project, [], []

        def conta(pid, kind="project"):
            lidas.append(pid)
            travado.append(api.LOCK.locked())
            return real(pid, kind)
        store.load_project = conta
        try:
            a = self.chapa(self.t["02"])
            b = self.chapa(self.t["02"])
            self.assertEqual(len(lidas), 1)   # 2º pedido: do cache
            self.assertEqual(a, b)
            self.assertEqual(travado, [False])   # leitura do encaixe sem a trava dos apontamentos
            self.assertEqual(self.chapa(self.t["01"])["total"], 2)   # outra chapa: outra entrada
            self.assertEqual(len(lidas), 2)
            doc = json.loads(json.dumps(PLAN_DOC))
            doc["groups"][KEY]["w"] = 2000
            del doc["nest"]["snap"]["groups"][KEY]["shape"]
            self.plan_file(doc)   # reencaixe: arquivo novo, desenho novo
            self.assertIsNone(self.chapa(self.t["02"])["shape"])
            self.assertEqual(len(lidas), 3)
        finally:
            store.load_project = real

    def test_cache_tem_teto(self):
        api._CH.clear()
        old = api.CH_MAX
        try:
            api.CH_MAX = 1
            self.chapa(self.t["01"])
            self.chapa(self.t["02"])
            self.assertEqual(len(api._CH), 1)
        finally:
            api.CH_MAX = old

    def test_op_apagada_404(self):
        raw = json.loads((self.dir / "producao.json").read_text(encoding="utf-8"))
        raw["ops"] = []
        (self.dir / "producao.json").write_text(json.dumps(raw), encoding="utf-8")
        self.assertEqual(self.status(self.t["01"]), 404)

    def test_op_concluida_sem_enc(self):
        raw = json.loads((self.dir / "producao.json").read_text(encoding="utf-8"))
        raw["ops"][0]["situacao"] = "concluida"
        (self.dir / "producao.json").write_text(json.dumps(raw), encoding="utf-8")
        self.assertNotIn("enc", api.handle("GET", "", {}, {})["ops"][0])   # o chão não desenha OP concluída

    def test_vista_traz_enc_da_op_aberta(self):
        mt = (self.dir / "plan_pl1.json").stat().st_mtime_ns // 1_000_000
        self.assertLess(mt, 2 ** 53)   # exato no JS
        self.assertEqual(api.handle("GET", "", {}, {})["ops"][0]["enc"], mt)
        self.assertEqual(api.handle("GET", "", {}, {"papel": "operador"})["ops"][0]["enc"], mt)
        (self.dir / "plan_pl1.json").unlink()
        self.assertEqual(api.handle("GET", "", {}, {})["ops"][0]["enc"], 0)
        self.assertEqual(api._enc("../x"), 0)
        self.assertEqual(api._enc(None), 0)

    def test_so_leitura(self):
        snap = lambda: {f.name: f.read_bytes() for f in self.dir.iterdir() if f.is_file()}
        before = snap()
        self.chapa(self.t["01"])
        self.chapa(self.t["02"])
        self.status("t_nada")
        self.assertEqual(snap(), before)


class ChapaGateTests(unittest.TestCase):
    def test_rede_exige_sessao(self):
        import server
        from http.server import ThreadingHTTPServer
        env = {k: os.environ.get(k) for k in ("NEST_LOCAL", "NEST_LOCAL_DIR", "NEST_DATA")}
        os.environ.update(NEST_DATA=tempfile.mkdtemp(prefix="nest-prod-data-"), NEST_LOCAL="1", NEST_LOCAL_DIR=str(HERE.parent))
        srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        server.SESSIONS.clear()
        server.NET_ON = True
        try:
            c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
            c.request("GET", "/api/local/producao/chapa/t1",
                      headers={"Host": "abc-def.trycloudflare.com", "Cf-Connecting-Ip": "200.1.2.3"})
            self.assertEqual(c.getresponse().status, 401)
            c.close()
        finally:
            server.NET_ON = False
            srv.shutdown()
            srv.server_close()
            for k, v in env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v


if __name__ == "__main__":
    unittest.main()

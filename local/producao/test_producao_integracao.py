"""Integração dos módulos Produção, Indicadores e Custos pelo servidor real (threaded), dados em NEST_DATA temporário.

- fluxo inteiro: planejamento encaixado -> OP -> dois operadores apontam -> cut[nn] no núcleo, painel e custo batem;
- o tempo real é o mesmo nas três cópias da regra (producao_calc, indicadores_calc, custos_calc);
- cada módulo funciona sem os outros (pasta copiada sem ele);
- nomes de arquivo .py não colidem no sys.path e cada api.py é um módulo próprio;
- segurança (vibesec): sessão pela rede, tamanho de entrada, bloqueio do código, hash/sal nunca saem,
  sem innerHTML com dado, CSV sem fórmula, caminho não atravessa pasta.
"""

import datetime
import http.client
import json
import os
import random
import re
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCAL = HERE.parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NEST_DATA", tempfile.mkdtemp(prefix="nest-integ-"))
import server
import store
from http.server import ThreadingHTTPServer

KEY = "MDF · 15 mm"
DAY = "2026-01-15"
RECT = [[0, 0], [100, 0], [100, 50], [0, 50]]
PLAN = {"id": "pl1", "name": "Pedido 1", "op": "", "client": "ACME", "due": "2026-02-01", "status": "encaixado",
        "nestAt": DAY + "T07:00:00", "items": [{"id": "prA", "qty": 2}],
        "cutList": [{"nn": "01", "key": KEY, "products": ["Mesa"]}, {"nn": "02", "key": KEY, "products": ["Mesa"]}],
        "cut": {}}
PLAN_DOC = {"parts": [{"id": 1, "product": "prA", "rings": [RECT], "A": 5000, "rank": 0}],
            "groups": {KEY: {"w": 1000, "h": 500}},
            "nest": {"res": {KEY: {"sheets": [[{"id": 1, "x": 0, "y": 0, "a": 0, "mi": 0}],
                                              [{"id": 1, "x": 0, "y": 0, "a": 0, "mi": 0}]]}}}}
MODS = ("producao", "indicadores", "custos")
TUNEL_IP = "200.1.2.3"
TUNEL = {"Host": "abc-def.trycloudflare.com", "Cf-Connecting-Ip": TUNEL_IP}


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
        self._env = {k: os.environ.get(k) for k in ("NEST_LOCAL", "NEST_LOCAL_DIR", "NEST_DATA")}
        self._path = list(sys.path)
        self.data = Path(tempfile.mkdtemp(prefix="nest-integ-data-"))
        os.environ.update(NEST_DATA=str(self.data), NEST_LOCAL="1", NEST_LOCAL_DIR=str(LOCAL))
        server.NET_ON = False
        server.SESSIONS.clear()
        server.FAILS.clear()
        self.prod = server.local_modules()["producao"]
        self.prod._FAILS.clear()
        self.at("07:00:00")

    def tearDown(self):
        server.NET_ON = False
        server.SESSIONS.clear()
        sys.path[:] = self._path
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def at(self, hhmmss):
        """Relógio da produção (o api.py carimba eventos e cut[nn] com _now())."""
        self.prod._now = lambda: DAY + "T" + hhmmss

    def seed(self):
        store._write({**store.empty(), "plans": [json.loads(json.dumps(PLAN))], "products": [{"id": "prA", "name": "Mesa"}]})
        (self.data / "plan_pl1.json").write_text(json.dumps(PLAN_DOC), encoding="utf-8")

    def req(self, method, path, headers=None, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        try:
            c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            h = {"Host": "127.0.0.1:%d" % self.port, **(headers or {})}
            if body is not None and "Content-Length" not in h:
                h["Content-Length"] = str(len(body))
            for k, v in h.items():
                c.putheader(k, v)
            c.endheaders(body)
            r = c.getresponse()
            return r.status, r.read()
        finally:
            c.close()

    def post(self, path, obj, headers=None):
        return self.req("POST", path, {"Content-Type": "application/json", **(headers or {})}, json.dumps(obj).encode())

    def ok(self, resp):
        st, raw = resp
        self.assertEqual(st, 200, raw[:300])
        return json.loads(raw)

    def pget(self, rest=""):
        return self.ok(self.req("GET", "/api/local/producao" + ("/" + rest if rest else "")))

    def ppost(self, rest, body, rev=None):
        rev = self.pget()["rev"] if rev is None else rev
        return self.ok(self.post("/api/local/producao/" + rest, {**body, "rev": rev}))

    def operador(self, nome, codigo):
        doc = self.ppost("operador/salvar", {"row": {"nome": nome, "codigo": codigo}})
        return next(o["id"] for o in doc["operadores"] if o["nome"] == nome)

    def apontar(self, hhmmss, tarefa, acao, op, codigo, **kw):
        self.at(hhmmss)
        return self.ppost("apontar", {"tarefa": tarefa, "acao": acao, "operador": op, "codigo": codigo, **kw})

    def painel(self):
        return self.ok(self.req("GET", "/api/local/indicadores/painel/%s/%s" % (DAY, DAY)))


class FluxoTests(Base):
    """Agente D, passos 1-3: OP, dois operadores, cut[nn], painel e custo com os mesmos segundos."""

    def fluxo(self):
        self.seed()
        ana, beto = self.operador("Ana", "1111"), self.operador("Beto", "2222")
        self.ppost("etapa/salvar", {"row": {"nome": "Montagem", "por": "produto", "ordem": 2}})
        mont = next(e["id"] for e in self.pget()["etapas"] if e["nome"] == "Montagem")
        self.ppost("tempo/salvar", {"produto": "prA", "etapa": mont, "ciclos_s": [90, 110], "ritmo": 1, "tol": 0})
        self.at("07:00:00")
        doc = self.ppost("op/gerar", {"plan": "pl1"})
        tk = {(t["etapa"], t["chapa"] or t["produto"]): t["id"] for t in doc["tarefas"]}
        self.assertEqual(set(tk), {("corte", "01"), ("corte", "02"), (mont, "prA")})
        t1, t2, tm = tk[("corte", "01")], tk[("corte", "02")], tk[(mont, "prA")]

        # Ana, chapa 01: 10 min, pausa de 15 min (setup), mais 20 min = 1800 s
        self.apontar("08:00:00", t1, "iniciar", ana, "1111")
        self.apontar("08:10:00", t1, "pausar", ana, "1111", motivo="setup")
        vivo = self.painel()["producao"]["ao_vivo"]
        self.assertEqual([(r["chapa"], r["situacao"], r["motivo"], r["operador"]) for r in vivo], [("01", "pausada", "setup", "Ana")])
        self.apontar("08:25:00", t1, "retomar", ana, "1111")
        self.apontar("08:45:00", t1, "concluir", ana, "1111", boas=1)
        p = store.load()["plans"][0]
        self.assertEqual((p["cut"], p["status"]), ({"01": DAY + "T08:45:00"}, "em_corte"))
        # Beto, chapa 02: 1200 s; montagem de 2 mesas em 250 s (TP 100 s/un -> 80 %)
        self.apontar("09:00:00", t2, "iniciar", beto, "2222")
        self.apontar("09:20:00", t2, "concluir", beto, "2222", boas=1)
        self.apontar("10:00:00", tm, "iniciar", beto, "2222")
        doc = self.apontar("10:04:10", tm, "concluir", beto, "2222", boas=2)
        return doc, {"t1": t1, "t2": t2, "tm": tm, "ana": ana, "beto": beto, "mont": mont}

    def test_fluxo_completo(self):
        doc, ids = self.fluxo()
        t1, t2, tm = ids["t1"], ids["t2"], ids["tm"]
        # núcleo: as duas chapas marcadas, status cortado
        p = store.load()["plans"][0]
        self.assertEqual(set(p["cut"]), {"01", "02"})
        self.assertEqual(p["status"], "cortado")
        # produção
        self.assertEqual(doc["ops"][0]["situacao"], "concluida")
        self.assertEqual({k: doc["tempo"][v]["s"] for k, v in (("t1", t1), ("t2", t2), ("tm", tm))},
                         {"t1": 1800, "t2": 1200, "tm": 250})
        self.assertEqual(doc["tempo"][tm]["ef"], 0.8)

        # indicadores
        d = self.painel()
        self.assertEqual(d["cards"]["chapas"], 2)
        self.assertEqual(d["dias"], [{"dia": DAY, "chapas": 2}])
        self.assertEqual(d["por_material"], [{"key": KEY, "chapas": 2, "aproveitamento": 1.0}])
        self.assertEqual(d["cards"]["status"]["cortado"], 1)
        pl = next(r for r in d["planos"] if r["id"] == "pl1")
        self.assertEqual((pl["cortadas"], pl["chapas"], pl["no_periodo"]), (2, 2, 2))
        P = d["producao"]
        self.assertEqual(P["ao_vivo"], [])
        self.assertEqual(P["paradas"], [{"motivo": "setup", "segundos": 900.0, "vezes": 1, "acumulado": 100.0}])
        self.assertEqual(P["eficiencia_operador"], [{"nome": "Beto", "previsto_s": 200.0, "real_s": 250.0, "eficiencia": 80.0}])
        self.assertEqual(P["eficiencia_etapa"], [{"nome": "Montagem", "previsto_s": 200.0, "real_s": 250.0, "eficiencia": 80.0}])
        self.assertEqual(len(P["ops"]), 1)
        op = P["ops"][0]
        self.assertEqual((op["situacao"], op["real_s"], op["lead_s"]), ("concluida", 3250.0, 11050.0))
        self.assertEqual(P["lead_medio_s"], 11050.0)

        # custos: R$ 60/h no corte, R$ 36/h na montagem, chapa a R$ 100
        B = "/api/local/custos"
        rev = self.ok(self.req("GET", B))["rev"]
        for entity, row in (("horas", {"id": "corte", "valor": 60}), ("horas", {"id": ids["mont"], "valor": 36}),
                            ("precos", {"key": KEY, "modo": "chapa", "valor": 100})):
            rev = self.ok(self.post(B + "/upsert", {"rev": rev, "entity": entity, "row": row}))["rev"]
        c = self.ok(self.req("GET", B + "/plano/pl1"))
        et = {e["id"]: e for e in c["etapas"]}
        self.assertEqual(et["corte"]["origem"], "real")
        self.assertAlmostEqual(et["corte"]["horas"] * 3600, 3000)
        self.assertAlmostEqual(et["corte"]["custo"], 50)
        self.assertEqual(et[ids["mont"]]["origem"], "real")
        self.assertAlmostEqual(et[ids["mont"]]["horas"] * 3600, 250)
        self.assertAlmostEqual(et[ids["mont"]]["custo"], 2.5)
        self.assertAlmostEqual(c["totais"]["material"], 200)
        self.assertAlmostEqual(c["totais"]["total"], 252.5)
        mesa = next(x for x in c["produtos"] if x["id"] == "prA")
        self.assertAlmostEqual(mesa["unitario"], 126.25)

    def test_tempo_real_igual_nas_tres_copias(self):
        self.fluxo()
        pc = self.prod.calc
        ic = sys.modules["indicadores_calc"]
        cc = sys.modules["custos_calc"]
        for m, name in ((pc, "producao"), (ic, "indicadores"), (cc, "custos")):
            self.assertEqual(Path(m.__file__).parent, LOCAL / name)
        raw = json.loads((self.data / "producao.json").read_text(encoding="utf-8"))
        ev = raw["eventos"]
        # a produção só acrescenta, carimbando com o relógio: o arquivo sai em ordem
        self.assertEqual([e["t"] for e in ev], sorted(e["t"] for e in ev))
        want = {"01": 1800, "02": 1200, None: 250}
        for t in raw["tarefas"]:
            got = (pc.tempo_real(ev, t["id"]), ic.tempo_real(ev, t["id"]), cc.tempo_real(ev, t["id"]))
            self.assertEqual(got, (want[t["chapa"]],) * 3, t)
        # fora de ordem e com `t` inválido: as três cópias ordenam e ignoram o evento ruim
        t1 = next(t["id"] for t in raw["tarefas"] if t["chapa"] == "01")
        mix = list(ev)
        random.Random(7).shuffle(mix)
        mix.reverse()
        self.assertEqual(ic.tempo_real(mix, t1), 1800)
        self.assertEqual(cc.tempo_real(mix, t1), 1800)
        self.assertEqual(pc.tempo_real(mix, t1), 1800)
        ruim = mix + [{"t": "lixo", "tarefa": t1, "acao": "iniciar"}, {"tarefa": t1, "acao": "concluir"}]
        self.assertEqual([m.tempo_real(ruim, t1) for m in (pc, ic, cc)], [1800] * 3)


class IndependenciaTests(Base):
    """Agente D, passo 4: cada módulo tirado da pasta, os outros dois seguem."""

    def sem(self, nome):
        tmp = Path(tempfile.mkdtemp(prefix="nest-integ-local-"))
        dst = tmp / "local"
        shutil.copytree(LOCAL, dst, ignore=shutil.ignore_patterns("__pycache__", "pendentes"))
        shutil.rmtree(dst / nome)
        os.environ["NEST_LOCAL_DIR"] = str(dst)
        self.addCleanup(shutil.rmtree, tmp, True)
        mods = {m["name"] for m in json.loads(self.req("GET", "/api/modules")[1])["local"]}
        self.assertNotIn(nome, mods)
        self.assertTrue(set(MODS) - {nome} <= mods, mods)
        self.assertEqual(self.req("GET", "/api/local/" + nome)[0], 404)
        self.assertEqual(self.req("GET", "/local/%s/%s.js" % (nome, nome))[0], 404)
        for m in set(MODS) - {nome}:
            self.assertEqual(self.req("GET", "/local/%s/%s.js" % (m, m))[0], 200, m)
        if nome != "producao":
            self.prod = server.local_modules()["producao"]

    def test_sem_producao(self):
        self.seed()
        self.sem("producao")
        d = self.painel()
        self.assertIsNone(d["producao"])
        self.assertEqual(d["cards"]["total"], 1)
        c = self.ok(self.req("GET", "/api/local/custos/plano/pl1"))
        self.assertFalse(c["producao"])
        self.assertEqual([(e["id"], e["origem"]) for e in c["etapas"]], [("corte", "sem_tempo")])
        self.assertEqual(len(c["chapas"]), 2)

    def test_sem_indicadores(self):
        self.seed()
        self.sem("indicadores")
        self.assertEqual(self.req("GET", "/api/local/indicadores/painel/%s/%s" % (DAY, DAY))[0], 404)
        op = self.operador("Ana", "1111")
        doc = self.ppost("op/gerar", {"plan": "pl1"})
        t = doc["tarefas"][0]["id"]
        self.apontar("08:00:00", t, "iniciar", op, "1111")
        self.apontar("08:30:00", t, "concluir", op, "1111", boas=1)
        self.assertIn(doc["tarefas"][0]["chapa"], store.load()["plans"][0]["cut"])
        c = self.ok(self.req("GET", "/api/local/custos/plano/pl1"))
        self.assertAlmostEqual(c["etapas"][0]["horas"], 0.5)

    def test_sem_custos(self):
        self.seed()
        self.sem("custos")
        self.assertEqual(self.req("GET", "/api/local/custos")[0], 404)
        op = self.operador("Ana", "1111")
        t = self.ppost("op/gerar", {"plan": "pl1"})["tarefas"][0]["id"]
        self.apontar("08:00:00", t, "iniciar", op, "1111")
        self.apontar("08:30:00", t, "concluir", op, "1111", boas=1)
        d = self.painel()
        self.assertEqual(d["cards"]["chapas"], 1)
        self.assertEqual(d["producao"]["ops"][0]["real_s"], 1800.0)


class ColisaoTests(Base):
    """Agente D: as pastas dos módulos vão todas para o sys.path; nomes iguais tomariam o lugar um do outro."""

    def test_nomes_de_arquivo_unicos(self):
        dono = {}
        core = {p.stem for p in ROOT.glob("*.py")}
        stdlib = set(getattr(sys, "stdlib_module_names", ()))
        for d in sorted(p for p in LOCAL.iterdir() if (p / "api.py").is_file()):
            for f in d.glob("*.py"):
                if f.name == "api.py":   # o servidor carrega com nome próprio (local_<nome>_api)
                    continue
                self.assertNotIn(f.stem, dono, "%s em %s e %s" % (f.name, dono.get(f.stem), d.name))
                self.assertNotIn(f.stem, core, "%s/%s esconde um arquivo do núcleo" % (d.name, f.name))
                self.assertNotIn(f.stem, stdlib, "%s/%s esconde a biblioteca padrão" % (d.name, f.name))
                dono[f.stem] = d.name

    def test_quatro_modulos_cada_um_o_seu(self):
        mods = server.local_modules()
        self.assertTrue(set(MODS) <= set(mods), set(mods))   # outros módulos da pasta (fora do Git) entram se existirem
        self.assertEqual(len({id(m) for m in mods.values()}), len(mods))
        for n, m in mods.items():
            self.assertEqual(m.__name__, "local_%s_api" % n)
            self.assertEqual(Path(m.__file__).resolve(), (LOCAL / n / "api.py").resolve())
        helpers = {"producao": mods["producao"].calc.tempo_real, "indicadores": mods["indicadores"].painel,
                   "custos": mods["custos"].calcular}
        for n, fn in helpers.items():
            self.assertEqual(Path(fn.__globals__["__file__"]).resolve().parent, (LOCAL / n).resolve(), n)
        self.assertNotIn("api", sys.modules)   # ninguém importa "api" solto


class SegurancaTests(Base):
    """Agente D, passo 5 (vibesec)."""

    def rotas(self):
        return [("GET", "/api/local/producao", None), ("GET", "/api/local/producao/fila/corte", None),
                ("GET", "/local/producao/producao.js", None), ("GET", "/local/indicadores/indicadores.js", None),
                ("GET", "/local/custos/custos.js", None),
                ("GET", "/api/local/indicadores/painel/%s/%s" % (DAY, DAY), None),
                ("GET", "/api/local/custos", None), ("GET", "/api/local/custos/plano/pl1", None),
                ("POST", "/api/local/producao/entrar", {"operador": "o1", "codigo": "1111"}),
                ("POST", "/api/local/producao/operador/salvar", {"rev": 0, "row": {"nome": "X", "codigo": "1111"}}),
                ("POST", "/api/local/producao/op/gerar", {"rev": 0, "plan": "pl1"}),
                ("POST", "/api/local/producao/apontar", {"rev": 0, "tarefa": "t1", "acao": "iniciar"}),
                ("POST", "/api/local/producao/crono/calcular", {"ciclos_s": [1, 2], "ritmo": 1, "tol": 0}),
                ("POST", "/api/local/producao/tempo/salvar", {"rev": 0}),
                ("POST", "/api/local/producao/etapa/salvar", {"rev": 0, "row": {"nome": "X", "por": "chapa"}}),
                ("POST", "/api/local/producao/etapa/apagar", {"rev": 0, "id": "corte"}),
                ("POST", "/api/local/indicadores/painel/%s/%s" % (DAY, DAY), {}),
                ("POST", "/api/local/custos/upsert", {"rev": 0, "entity": "config", "row": {"refugoPct": 5}}),
                ("POST", "/api/local/custos/delete", {"rev": 0, "entity": "horas", "id": "corte"})]

    def call(self, method, path, body, headers):
        if method == "GET":
            return self.req("GET", path, headers)
        return self.post(path, body, headers)

    def test_rede_exige_sessao_em_toda_rota(self):
        self.seed()
        server.NET_ON = True
        for method, path, body in self.rotas():
            self.assertEqual(self.call(method, path, body, TUNEL)[0], 401, path)
            bad = {**TUNEL, "Cookie": "%s=%s" % (server.COOKIE, "x" * 43)}
            self.assertEqual(self.call(method, path, body, bad)[0], 401, path)
        self.assertFalse((self.data / "producao.json").exists())
        self.assertFalse((self.data / "custos.json").exists())
        cookie = "%s=%s" % (server.COOKIE, server.check_pin(TUNEL_IP, server.net_config()["pin"]))
        for method, path, body in self.rotas():
            st = self.call(method, path, body, {**TUNEL, "Cookie": cookie})[0]
            self.assertNotEqual(st, 401, path)
            if method == "GET":
                self.assertEqual(st, 200, path)

    def test_tamanho_de_entrada(self):
        self.seed()
        # corpo acima do teto do servidor: recusado antes de ler
        st, _ = self.req("POST", "/api/local/producao/apontar",
                         {"Content-Type": "application/json", "Content-Length": str(server.MAX_BODY + 1)}, b"")
        self.assertEqual(st, 413)
        rev = self.pget()["rev"]
        grande = "A" * 1_000_000
        for path, body in (("/api/local/producao/operador/salvar", {"rev": rev, "row": {"nome": grande, "codigo": "1111"}}),
                           ("/api/local/producao/etapa/salvar", {"rev": rev, "row": {"nome": "x" * 41, "por": "chapa"}}),
                           ("/api/local/producao/crono/calcular", {"ciclos_s": [1] * 501, "ritmo": 1, "tol": 0}),
                           ("/api/local/producao/operador/salvar", {"rev": rev, "row": {"nome": "Ana", "codigo": "1" * 5000}}),
                           ("/api/local/custos/upsert", {"rev": 0, "entity": "precos", "row": {"key": grande, "modo": "chapa", "valor": 1}}),
                           ("/api/local/custos/upsert", {"rev": 0, "entity": "precos", "row": {"key": "k", "modo": "chapa", "valor": 1e300}})):
            self.assertEqual(self.post(path, body)[0], 400, path)
        self.assertEqual(self.req("GET", "/api/local/indicadores/painel/%s/%s/%s/-" % (DAY, DAY, "a" * 3000))[0], 400)
        self.assertEqual(self.req("GET", "/api/local/indicadores/painel/2020-01-01/2026-01-01")[0], 400)
        self.assertFalse((self.data / "producao.json").exists())
        self.assertFalse((self.data / "custos.json").exists())

    def test_codigo_bloqueia_depois_de_5_erros(self):
        self.seed()
        clock = [1000.0]
        self.prod._clock = lambda: clock[0]
        ana, beto = self.operador("Ana", "1111"), self.operador("Beto", "2222")
        t = self.ppost("op/gerar", {"plan": "pl1"})["tarefas"][0]["id"]
        E = "/api/local/producao/entrar"
        for cod in ("0000", "1234", "9999", "12345", "abcd"):
            self.assertEqual(self.post(E, {"operador": ana, "codigo": cod})[0], 403, cod)
        self.assertEqual(self.post(E, {"operador": ana, "codigo": "1111"})[0], 429)
        rev = self.pget()["rev"]
        st, _ = self.post("/api/local/producao/apontar", {"rev": rev, "tarefa": t, "acao": "iniciar", "operador": ana, "codigo": "1111"})
        self.assertEqual(st, 429)
        self.assertEqual(json.loads((self.data / "producao.json").read_text(encoding="utf-8"))["eventos"], [])
        self.assertEqual(self.post(E, {"operador": beto, "codigo": "2222"})[0], 200)   # bloqueio é por operador
        clock[0] += 61
        self.assertEqual(self.post(E, {"operador": ana, "codigo": "1111"})[0], 200)

    def test_hash_e_sal_nunca_saem(self):
        doc, ids = FluxoTests.fluxo(self)
        raw = json.loads((self.data / "producao.json").read_text(encoding="utf-8"))
        segredos = [o[k] for o in raw["operadores"] for k in ("hash", "sal")]
        self.assertEqual(len(segredos), 4)
        respostas = [json.dumps(doc)]
        for path in ("/api/local/producao", "/api/local/producao/fila/corte", "/api/local/producao/fila/" + ids["mont"],
                     "/api/local/indicadores/painel/%s/%s" % (DAY, DAY), "/api/local/custos", "/api/local/custos/plano/pl1",
                     "/api/modules", "/api/store", "/api/history", "/api/history?bucket=exports"):
            st, body = self.req("GET", path)
            self.assertEqual(st, 200, path)
            respostas.append(body.decode("utf-8"))
        respostas.append(self.post("/api/local/producao/entrar", {"operador": ids["ana"], "codigo": "1111"})[1].decode())
        for txt in respostas:
            for s in segredos:
                self.assertNotIn(s, txt)
            self.assertNotRegex(txt, r'"(hash|sal)"\s*:')
        for path in ("/data/producao.json", "/producao.json", "/local/producao/../../data/producao.json"):
            self.assertEqual(self.req("GET", path)[0], 404, path)

    def test_js_sem_innerhtml_com_dado(self):
        sink = re.compile(r"outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function\(")
        for m in MODS:
            src = (LOCAL / m / (m + ".js")).read_text(encoding="utf-8")
            self.assertIsNone(sink.search(src), m)
            for line in src.splitlines():
                if "innerHTML" in line and not line.lstrip().startswith(("//", "/*", "*")) and "Nada de innerHTML" not in line:
                    # só constante: um literal entre aspas simples, sem concatenação nem template
                    self.assertRegex(line, r"\.innerHTML\s*=\s*'[^'+`$]*';", "%s: %s" % (m, line.strip()))

    def test_csv_sem_formula(self):
        for m in ("indicadores", "custos"):
            src = (LOCAL / m / (m + ".js")).read_text(encoding="utf-8")
            self.assertIn("text/csv", src)
            self.assertTrue("/^[=+\\-@\\t\\r]/.test(s)) s = \"'\" + s" in src, m)
        self.assertNotIn("text/csv", (LOCAL / "producao" / "producao.js").read_text(encoding="utf-8"))

    def test_caminho_nao_atravessa(self):
        self.seed()
        (self.data / "segredo.json").write_text('{"segredo": "XYZZY"}', encoding="utf-8")
        for path in ("/api/local/custos/plano/..%2f..%2fstore", "/api/local/custos/plano/../store",
                     "/api/local/custos/plano/%2e%2e", "/api/local/custos/plano/..%5csegredo",
                     "/api/local/custos/plano/pl1%2f..%2f..%2fsegredo", "/api/local/custos/plano/",
                     "/api/local/producao/fila/..%2fapi", "/api/local/producao/fila/../../segredo",
                     "/api/local/producao/fila/%2e%2e%2fsegredo",
                     "/api/local/indicadores/painel/..%2f..%2f/2026-01-01",
                     "/api/local/..%2fproducao", "/api/local/producao%2f..%2fcustos",
                     "/local/producao/..%2fapi.py", "/local/producao/%2e%2e/custos/api.py",
                     "/local/custos/..%5capi.py", "/local/producao/producao_calc.py"):
            st, body = self.req("GET", path)
            self.assertIn(st, (400, 404), path)
            self.assertNotIn(b"XYZZY", body, path)
            self.assertNotIn(b"import ", body, path)
            self.assertNotIn(b'"plans"', body, path)
        # filtro do painel com barra codificada é só texto de comparação, não caminho
        d = self.ok(self.req("GET", "/api/local/indicadores/painel/%s/%s/..%%2F..%%2Fsegredo.json/-" % (DAY, DAY)))
        self.assertEqual(d["filtros"]["material"], "../../segredo.json")
        self.assertEqual(d["cards"]["total"], 0)


if __name__ == "__main__":
    unittest.main()

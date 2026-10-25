"""Produção direto no api.py: código do operador, OP sem duplicar, corte no planejamento, cálculos e entradas ruins."""

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import store
import producao_calc as calc

_spec = importlib.util.spec_from_file_location("producao_api_teste", HERE / "api.py")
api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(api)

PLAN = {"id": "pl1", "name": "Pedido <b>1</b>", "op": "", "client": "ACME", "due": "2026-11-01", "status": "encaixado",
        "items": [{"id": "pr1", "qty": 3}],
        "cutList": [{"nn": "01", "key": "MDF · 15 mm", "products": ["Mesa"]}, {"nn": "02", "key": "MDF · 15 mm", "products": ["Mesa"]}],
        "cut": {}}


class Base(unittest.TestCase):
    def setUp(self):
        self._data = os.environ.get("NEST_DATA")
        self.dir = Path(tempfile.mkdtemp(prefix="prod-api-"))
        os.environ["NEST_DATA"] = str(self.dir)
        store._write({**store.empty(), "plans": [json.loads(json.dumps(PLAN))], "products": [{"id": "pr1", "name": "Mesa"}]})
        api._FAILS.clear()
        api._clock = lambda: 1000.0

    def tearDown(self):
        if self._data is None:
            os.environ.pop("NEST_DATA", None)
        else:
            os.environ["NEST_DATA"] = self._data

    def get(self, rest=""):
        return api.handle("GET", rest, {}, {})

    def post(self, rest, body, rev=None):
        if rev is None:
            rev = self.get()["rev"]
        return api.handle("POST", rest, {**body, "rev": rev}, {})

    def status(self, rest, body, rev=None, method="POST"):
        with self.assertRaises(api.ApiError) as ctx:
            if method == "GET":
                self.get(rest)
            else:
                self.post(rest, body, rev)
        return ctx.exception.status

    def operador(self, nome="João", codigo="1234"):
        doc = self.post("operador/salvar", {"row": {"nome": nome, "codigo": codigo}})
        return doc["operadores"][-1]["id"]

    def gerar(self):
        return self.post("op/gerar", {"plan": "pl1"})

    def apontar(self, tarefa, acao, op, codigo="1234", **kw):
        return self.post("apontar", {"tarefa": tarefa, "acao": acao, "operador": op, "codigo": codigo, **kw})


class OperadorTests(Base):
    def test_hash_nunca_sai_e_codigo_guardado_com_sal(self):
        op = self.operador()
        doc = self.get()
        self.assertEqual(set(doc["operadores"][0]), {"id", "nome", "ativo", "_rv"})
        raw = json.loads((self.dir / "producao.json").read_text(encoding="utf-8"))["operadores"][0]
        self.assertEqual(set(raw), {"id", "nome", "ativo", "sal", "hash", "_rv"})   # o código em si não é guardado
        self.assertNotEqual(raw["hash"], "1234")
        self.assertEqual(len(raw["sal"]), 32)
        self.assertEqual(api.handle("POST", "entrar", {"operador": op, "codigo": "1234"}, {})["id"], op)

    def test_codigo_errado_e_bloqueio_depois_de_5(self):
        op = self.operador()
        for _ in range(4):
            self.assertEqual(self.status("entrar", {"operador": op, "codigo": "0000"}), 403)
        self.assertEqual(api.handle("POST", "entrar", {"operador": op, "codigo": "1234"}, {})["id"], op)   # zera
        for _ in range(5):
            self.assertEqual(self.status("entrar", {"operador": op, "codigo": "9999"}), 403)
        self.assertEqual(self.status("entrar", {"operador": op, "codigo": "1234"}), 429)   # certo, mas bloqueado
        api._clock = lambda: 1061.0
        self.assertEqual(api.handle("POST", "entrar", {"operador": op, "codigo": "1234"}, {})["id"], op)

    def test_bloqueio_vale_no_apontamento_e_e_por_operador(self):
        a, b = self.operador("A", "1111"), self.operador("B", "2222")
        t = self.gerar()["tarefas"][0]["id"]
        for _ in range(5):
            self.assertEqual(self.status("apontar", {"tarefa": t, "acao": "iniciar", "operador": a, "codigo": "0000"}), 403)
        self.assertEqual(self.status("apontar", {"tarefa": t, "acao": "iniciar", "operador": a, "codigo": "1111"}), 429)
        self.assertEqual(self.apontar(t, "iniciar", b, "2222")["tarefas"][0]["situacao"], "andamento")

    def test_codigo_invalido_e_operador_inativo(self):
        for bad in ("123", "12345", "abcd", 1234, None):
            self.assertEqual(self.status("operador/salvar", {"row": {"nome": "X", "codigo": bad}}), 400, bad)
        op = self.operador()
        self.post("operador/salvar", {"row": {"id": op, "nome": "João", "ativo": False}})
        self.assertEqual(self.status("entrar", {"operador": op, "codigo": "1234"}), 404)
        self.assertEqual(self.status("entrar", {"operador": "nao-existe", "codigo": "1234"}), 404)
        self.assertEqual(self.status("entrar", {"operador": "../x", "codigo": "1234"}), 400)

    def test_editar_sem_codigo_mantem_o_antigo(self):
        op = self.operador()
        self.post("operador/salvar", {"row": {"id": op, "nome": "João Silva"}})
        self.assertEqual(api.handle("POST", "entrar", {"operador": op, "codigo": "1234"}, {})["nome"], "João Silva")


class OpTests(Base):
    def test_gerar_duas_vezes_nao_duplica(self):
        doc = self.gerar()
        self.assertEqual(len(doc["ops"]), 1)
        self.assertEqual([t["chapa"] for t in doc["tarefas"]], ["01", "02"])
        self.assertEqual(doc["ops"][0]["numero"], "OP-0001")
        self.assertEqual((doc["ops"][0]["cliente"], doc["ops"][0]["prazo"]), ("ACME", "2026-11-01"))
        doc = self.gerar()
        self.assertEqual((len(doc["ops"]), len(doc["tarefas"])), (1, 2))
        # etapa nova por produto: gerar de novo só cria as que faltam
        self.post("etapa/salvar", {"row": {"nome": "Montagem", "ordem": 2, "por": "produto"}})
        doc = self.gerar()
        self.assertEqual(len(doc["tarefas"]), 3)
        mont = doc["tarefas"][-1]
        self.assertEqual((mont["produto"], mont["qtd"], mont["chapa"]), ("pr1", 3, None))
        self.assertEqual(len(self.gerar()["tarefas"]), 3)

    def test_plano_inexistente_ou_sem_encaixe(self):
        self.assertEqual(self.status("op/gerar", {"plan": "nada"}), 404)
        self.assertEqual(self.status("op/gerar", {"plan": "a/b"}), 400)
        store._write({**store.empty(), "plans": [{"id": "pl2", "name": "x"}]})
        self.assertEqual(self.status("op/gerar", {"plan": "pl2"}), 400)

    def test_concluir_corte_marca_cut_no_planejamento(self):
        op = self.operador()
        doc = self.gerar()
        t1, t2 = (t["id"] for t in doc["tarefas"])
        self.apontar(t1, "iniciar", op)
        self.apontar(t1, "pausar", op, motivo="setup")
        self.apontar(t1, "retomar", op)
        doc = self.apontar(t1, "concluir", op, boas=1, refugo=0)
        plan = store.load()["plans"][0]
        self.assertEqual(set(plan["cut"]), {"01"})
        self.assertEqual(plan["status"], "em_corte")
        self.assertEqual(doc["ops"][0]["situacao"], "em_andamento")
        self.apontar(t2, "iniciar", op)
        doc = self.apontar(t2, "concluir", op, boas=1, refugo=0)
        plan = store.load()["plans"][0]
        self.assertEqual((set(plan["cut"]), plan["status"]), ({"01", "02"}, "cortado"))
        self.assertEqual(doc["ops"][0]["situacao"], "concluida")
        self.assertEqual([e["acao"] for e in doc["eventos"]], ["iniciar", "pausar", "retomar", "concluir", "iniciar", "concluir"])
        hist = store.read_history()
        self.assertIn("plan.cut", json.dumps(hist))

    def test_entregue_continua_entregue(self):
        st = store.load()
        st["plans"][0]["status"] = "entregue"
        store._write(st)
        op = self.operador()
        t = self.gerar()["tarefas"][0]["id"]
        self.apontar(t, "iniciar", op)
        self.apontar(t, "concluir", op, boas=1)
        plan = store.load()["plans"][0]
        self.assertEqual((plan["status"], list(plan["cut"])), ("entregue", ["01"]))

    def test_transicoes_invalidas(self):
        op = self.operador()
        t = self.gerar()["tarefas"][0]["id"]
        self.assertEqual(self.status("apontar", {"tarefa": t, "acao": "pausar", "operador": op, "codigo": "1234", "motivo": "setup"}), 409)
        self.apontar(t, "iniciar", op)
        self.assertEqual(self.status("apontar", {"tarefa": t, "acao": "pausar", "operador": op, "codigo": "1234", "motivo": "café"}), 400)
        self.assertEqual(self.status("apontar", {"tarefa": t, "acao": "explodir", "operador": op, "codigo": "1234"}), 400)
        self.assertEqual(self.status("apontar", {"tarefa": t, "acao": "concluir", "operador": op, "codigo": "1234", "boas": -1}), 400)
        self.assertEqual(self.status("apontar", {"tarefa": t, "acao": "concluir", "operador": op, "codigo": "1234", "boas": True}), 400)
        self.assertEqual(self.status("apontar", {"tarefa": "t-nada", "acao": "iniciar", "operador": op, "codigo": "1234"}), 404)


class ConflitoTests(Base):
    def test_rv_da_tarefa_mudada_da_409(self):
        a, b = self.operador("A", "1111"), self.operador("B", "2222")
        doc = self.gerar()
        t1, t2 = (t["id"] for t in doc["tarefas"])
        rev = doc["rev"]
        self.apontar(t1, "iniciar", a, "1111")
        # outra tarefa com a mesma rev velha passa; a mesma tarefa dá 409
        self.post("apontar", {"tarefa": t2, "acao": "iniciar", "operador": b, "codigo": "2222"}, rev)
        self.assertEqual(self.status("apontar", {"tarefa": t1, "acao": "pausar", "operador": b, "codigo": "2222", "motivo": "setup"}, rev), 409)
        self.assertEqual(self.status("apontar", {"tarefa": t1, "acao": "pausar", "operador": b, "codigo": "2222", "motivo": "setup"}, "x"), 409)

    def test_rv_de_cadastro(self):
        op = self.operador()
        rev = self.get()["rev"]
        self.post("operador/salvar", {"row": {"id": op, "nome": "Primeiro"}}, rev)
        self.assertEqual(self.status("operador/salvar", {"row": {"id": op, "nome": "Segundo", "_rv": 0}}, rev), 409)
        self.assertEqual(self.get()["operadores"][0]["nome"], "Primeiro")


class PlanosTests(Base):
    def test_planos_trazem_filtros_do_gerar_op(self):
        pl = self.get()["planos"][0]
        self.assertEqual({k: pl[k] for k in ("prazo", "status", "materiais", "produtos")},
                         {"prazo": "2026-11-01", "status": "encaixado", "materiais": ["MDF · 15 mm"], "produtos": ["Mesa"]})

    def test_nome_com_html_volta_texto_e_prazo_invalido_vazio(self):
        st = store.load()
        st["products"][0]["name"] = "<img src=x onerror=alert(1)>"
        st["plans"][0]["due"] = "01/11/2026"
        store._write(st)
        pl = self.get()["planos"][0]
        self.assertEqual(pl["produtos"], ["<img src=x onerror=alert(1)>"])
        self.assertEqual(pl["prazo"], "")

    def test_op_traz_nome_do_planejamento_sem_gravar(self):
        self.gerar()
        self.assertEqual(self.get()["ops"][0]["plano"], "Pedido <b>1</b>")   # texto cru; a tela usa textContent
        self.assertNotIn("plano", json.loads(api._path().read_text(encoding="utf-8"))["ops"][0])
        st = store.load()
        st["plans"][0]["name"] = "y" * 300
        store._write(st)
        self.assertEqual(self.get()["ops"][0]["plano"], "y" * 120)
        st["plans"] = [p for p in st["plans"] if p["id"] != "pl1"]   # planejamento apagado: a OP segue, sem nome
        store._write(st)
        self.assertEqual(self.get()["ops"][0]["plano"], "")

    def test_plano_sem_nome_e_lixo_no_cadastro(self):
        self.gerar()
        st = store.load()
        st["plans"][0]["name"] = None
        st["plans"].append("lixo")   # entrada que não é objeto: ignorada, sem quebrar a vista
        st["products"].append("lixo")
        store._write(st)
        self.assertEqual(self.get()["ops"][0]["plano"], "")


class EntradaTests(Base):
    def test_nomes_com_html_ficam_texto(self):
        nome = '<img src=x onerror=alert(1)>'
        self.operador(nome)
        doc = self.post("etapa/salvar", {"row": {"nome": "<script>x</script>", "ordem": 2, "por": "chapa"}})
        self.assertEqual(doc["operadores"][0]["nome"], nome)
        self.assertIn("<script>x</script>", [e["nome"] for e in doc["etapas"]])
        self.assertEqual(self.get()["planos"][0]["nome"], "Pedido <b>1</b>")
        js = (HERE / "producao.js").read_text(encoding="utf-8")
        # só duas atribuições de innerHTML, ambas com texto fixo (ícone e botão)
        self.assertEqual(js.count(".innerHTML"), 2)
        self.assertNotIn("insertAdjacentHTML", js)

    def test_entradas_invalidas(self):
        for row in ({"nome": "", "por": "chapa"}, {"nome": "x" * 41, "por": "chapa"}, {"nome": "A", "por": "lote"},
                    {"nome": "A", "por": "chapa", "ordem": "1"}, {"nome": "a\x00b", "por": "chapa"}, {"nome": 5, "por": "chapa"}):
            self.assertEqual(self.status("etapa/salvar", {"row": row}), 400, row)
        self.assertEqual(self.status("etapa/salvar", {"row": "x"}), 400)
        self.assertEqual(self.status("etapa/salvar", {"row": {"id": "nao-tem", "nome": "A", "por": "chapa"}}), 404)
        self.assertEqual(self.status("etapa/apagar", {"id": "nao-tem"}), 404)
        self.assertEqual(self.status("nada", {}), 404)
        self.assertEqual(self.status("fila/nao-tem", {}, method="GET"), 404)
        self.assertEqual(self.status("fila/../x", {}, method="GET"), 400)
        with self.assertRaises(api.ApiError):
            api.handle("PUT", "", {}, {})

    def test_limite_de_etapas(self):
        for i in range(api.MAX["etapas"] - 1):
            self.post("etapa/salvar", {"row": {"nome": "E%d" % i, "ordem": 2, "por": "produto"}})
        self.assertEqual(self.status("etapa/salvar", {"row": {"nome": "demais", "ordem": 2, "por": "produto"}}), 400)

    def test_etapa_com_tarefas_nao_apaga(self):
        self.gerar()
        self.assertEqual(self.status("etapa/apagar", {"id": "corte"}), 400)

    def test_crono_invalido(self):
        for body in ({"ciclos_s": [1], "ritmo": 1, "tol": 0}, {"ciclos_s": [1, "2"], "ritmo": 1, "tol": 0},
                     {"ciclos_s": [1, 2], "ritmo": 0, "tol": 0}, {"ciclos_s": [1, 2], "ritmo": 1, "tol": -1},
                     {"ciclos_s": [1] * 501, "ritmo": 1, "tol": 0}, {"ciclos_s": [1, float("nan")], "ritmo": 1, "tol": 0}):
            self.assertEqual(self.status("crono/calcular", body), 400)
        ok = {"ciclos_s": [10, 12], "ritmo": 1, "tol": 0}
        self.assertEqual(self.status("tempo/salvar", {**ok, "produto": "nao-tem", "etapa": "corte"}), 404)
        self.assertEqual(self.status("tempo/salvar", {**ok, "produto": "pr1", "etapa": "nao-tem"}), 404)

    def test_telas_sem_dados(self):
        doc = self.get()
        self.assertEqual((doc["ops"], doc["tarefas"], doc["operadores"], doc["tempos"]), ([], [], [], []))
        self.assertEqual(doc["etapas"][0]["id"], "corte")
        self.assertEqual(self.get("fila/corte")["tarefas"], [])
        self.assertFalse((self.dir / "producao.json").exists())   # ler não grava


class CalcTests(Base):
    def test_tempo_real_com_pausas(self):
        ev = [{"t": "2026-10-24T08:00:00", "tarefa": "t1", "acao": "iniciar"},
              {"t": "2026-10-24T08:10:00", "tarefa": "t1", "acao": "pausar", "motivo": "setup"},
              {"t": "2026-10-24T08:12:00", "tarefa": "t2", "acao": "iniciar"},
              {"t": "2026-10-24T08:30:00", "tarefa": "t1", "acao": "retomar"},
              {"t": "2026-10-24T08:35:30", "tarefa": "t1", "acao": "pausar", "motivo": "intervalo"},
              {"t": "2026-10-24T09:00:00", "tarefa": "t1", "acao": "retomar"},
              {"t": "2026-10-24T09:04:00", "tarefa": "t1", "acao": "concluir"}]
        # 10 min + 5 min 30 s + 4 min = 19 min 30 s
        self.assertEqual(calc.tempo_real(ev, "t1"), 1170)
        self.assertEqual(calc.tempo_real(ev, "t2"), 0)
        self.assertEqual(calc.tempo_real(ev, "t2", "2026-10-24T08:13:00"), 60)

    def test_cronoanalise_a_mao(self):
        # x̄=11, s=√2,5=1,5811; n=(1,96·1,5811/(0,05·11))²=31,75 → 32; TN=11·1,1=12,1; TP=12,1·1,15=13,915
        r = calc.crono([10, 12, 11, 13, 9], 1.1, 0.15)
        self.assertAlmostEqual(r["media"], 11)
        self.assertAlmostEqual(r["desvio"], 2.5 ** 0.5)
        self.assertEqual(r["n"], 32)
        self.assertAlmostEqual(r["tn"], 12.1)
        self.assertAlmostEqual(r["tp"], 13.915)
        self.assertAlmostEqual(calc.eficiencia(13.915, 3, 50), 0.8349)
        self.assertIsNone(calc.eficiencia(13.915, 3, 0))

    def test_salvar_tempo_substitui_e_vira_eficiencia(self):
        self.post("etapa/salvar", {"row": {"nome": "Montagem", "ordem": 2, "por": "produto"}})
        etapa = self.get()["etapas"][-1]["id"]
        self.post("tempo/salvar", {"produto": "pr1", "etapa": etapa, "ciclos_s": [10, 12], "ritmo": 1, "tol": 0})
        doc = self.post("tempo/salvar", {"produto": "pr1", "etapa": etapa, "ciclos_s": [10, 12, 11, 13, 9], "ritmo": 1.1, "tol": 0.15})
        cr = [x for x in doc["tempos"] if x["origem"] == "cronoanalise"]
        self.assertEqual(len(cr), 1)
        r = calc.crono([10, 12, 11, 13, 9], 1.1, 0.15)
        self.assertEqual((cr[0]["tn_s"], cr[0]["tp_s"]), (round(r["tn"], 2), round(r["tp"], 2)))
        self.assertEqual(api.handle("POST", "crono/calcular", {"ciclos_s": [10, 12, 11, 13, 9], "ritmo": 1.1, "tol": 0.15}, {})["n"], 32)
        # tarefa por produto concluída: eficiência = TP × qtd ÷ tempo real, e o tempo entra como amostra
        op = self.operador()
        t = next(x for x in self.gerar()["tarefas"] if x["etapa"] == etapa)
        raw = json.loads((self.dir / "producao.json").read_text(encoding="utf-8"))
        raw["eventos"] = [{"t": "2020-01-01T08:00:00", "tarefa": t["id"], "operador": op, "acao": "iniciar", "motivo": ""}]
        next(x for x in raw["tarefas"] if x["id"] == t["id"])["situacao"] = "andamento"
        store.atomic_write(self.dir / "producao.json", json.dumps(raw))
        doc = self.apontar(t["id"], "concluir", op, boas=3)
        real = calc.tempo_real(json.loads((self.dir / "producao.json").read_text(encoding="utf-8"))["eventos"], t["id"])
        self.assertAlmostEqual(doc["tempo"][t["id"]]["ef"], round(cr[0]["tp_s"] * 3 / real, 3))
        amostra = [x for x in doc["tempos"] if x["origem"] == "apontamento"]
        self.assertEqual((amostra[0]["produto"], amostra[0]["etapa"]), ("pr1", etapa))


if __name__ == "__main__":
    unittest.main()

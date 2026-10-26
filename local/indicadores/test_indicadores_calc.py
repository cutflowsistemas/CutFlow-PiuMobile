"""Contas do painel, sem servidor: tempo_real (mesmo caso do contrato), aproveitamento e produção feitos à mão."""

import sys
import unittest
from datetime import date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))
import indicadores_calc as C  # noqa: E402

KEY = "MDF · 15 mm"


def ev(t, tarefa, op, acao, motivo=""):
    return {"t": "2026-10-20T" + t, "tarefa": tarefa, "operador": op, "acao": acao, "motivo": motivo}


def sample_prod():
    return {
        "rev": 3,
        "etapas": [{"id": "corte", "nome": "Corte", "ordem": 1, "por": "chapa"}],
        "operadores": [{"id": "o1", "nome": "João"}, {"id": "o2", "nome": "<script>x</script>"}],
        "ops": [{"id": "op1", "plan": "pl1", "numero": "OP-0001", "cliente": "ACME", "criada": "2026-10-20T08:00:00", "situacao": "concluida"},
                {"id": "op2", "plan": "pl1", "numero": "OP-0002", "cliente": "ACME", "criada": "2026-10-21T08:00:00", "situacao": "em_andamento"}],
        "tarefas": [{"id": "t1", "op": "op1", "etapa": "corte", "chapa": "01", "key": KEY, "produto": None, "qtd": 1, "situacao": "concluida"},
                    {"id": "t2", "op": "op1", "etapa": "corte", "chapa": "02", "key": KEY, "produto": None, "qtd": 1, "situacao": "concluida"},
                    {"id": "t3", "op": "op2", "etapa": "corte", "chapa": "01", "key": KEY, "produto": None, "qtd": 1, "situacao": "andamento"}],
        "eventos": [ev("10:00:00", "t1", "o1", "iniciar"), ev("10:05:00", "t1", "o1", "pausar", "setup"),
                    ev("10:15:00", "t1", "o2", "retomar"), ev("10:20:00", "t1", "o2", "concluir"),
                    ev("11:00:00", "t2", "o1", "iniciar"), ev("11:20:00", "t2", "o1", "concluir"),
                    {"t": "2026-10-21T09:00:00", "tarefa": "t3", "operador": "o2", "acao": "iniciar", "motivo": ""},
                    {"t": "2026-10-21T09:10:00", "tarefa": "t3", "operador": "o2", "acao": "pausar", "motivo": "falta de material"},
                    {"t": "2026-10-21T09:40:00", "tarefa": "t3", "operador": "o2", "acao": "retomar", "motivo": ""}],
        "tempos": [{"produto": None, "etapa": "corte", "tn_s": 500, "tp_s": 600, "ritmo": 1.0, "tol": 0.2, "ciclos_s": [], "origem": "cronoanalise", "em": "2026-10-01T00:00:00"},
                   {"produto": None, "etapa": "corte", "tn_s": 0, "tp_s": 9999, "origem": "apontamento", "em": "2026-10-19T00:00:00"}],
    }


class TempoRealTests(unittest.TestCase):
    def test_caso_do_contrato(self):
        # iniciar 10:00, pausar 10:05, retomar 10:15, concluir 10:20 = 5 + 5 min
        self.assertEqual(C.tempo_real(sample_prod()["eventos"], "t1"), 600)

    def test_fora_de_ordem_aberto_e_lixo(self):
        evs = [ev("10:20:00", "t", "o", "concluir"), ev("10:00:00", "t", "o", "iniciar"), ev("10:30:00", "t", "o", "retomar"),
               {"t": "ontem", "tarefa": "t", "acao": "pausar"}, "lixo", None, ev("09:00:00", "outra", "o", "iniciar")]
        self.assertEqual(C.tempo_real(evs, "t"), 1200)   # o trecho aberto desde 10:30 não conta
        self.assertEqual(C.tempo_real(None, "t"), 0)
        self.assertEqual(C.tempo_real([ev("10:00:00", "t", "o", "pausar")], "t"), 0)


class TpTests(unittest.TestCase):
    def test_sem_cronoanalise_usa_apontamento_anterior_a_tarefa(self):
        prod = sample_prod()
        # só o apontamento gravado quando t1 concluiu: t1 não mede contra o próprio tempo, t2 (11:20) usa
        prod["tempos"] = [{"produto": None, "etapa": "corte", "tp_s": 600, "origem": "apontamento", "em": "2026-10-20T10:20:00"}]
        p = C.producao(prod, date(2026, 10, 19), date(2026, 10, 25), datetime(2026, 10, 21, 10), "", "", set())
        self.assertEqual(p["eficiencia_etapa"][0]["eficiencia"], 50.0)   # 600 ÷ 1200 s de t2
        op1 = next(r for r in p["ops"] if r["numero"] == "OP-0001")
        self.assertEqual((op1["sem_tp"], op1["previsto_s"]), (1, 600.0))


class OrdemTests(unittest.TestCase):
    def test_eventos_fora_de_ordem_e_t_ruim_no_meio(self):
        args = (date(2026, 10, 19), date(2026, 10, 25), datetime(2026, 10, 21, 10), "", "", set())
        certo = C.producao(sample_prod(), *args)
        prod = sample_prod()
        t1 = [e for e in prod["eventos"] if e["tarefa"] == "t1"]
        ruim = {"t": "ontem", "tarefa": "t1", "operador": "o9", "acao": "retomar", "motivo": ""}
        prod["eventos"] = [e for e in prod["eventos"] if e["tarefa"] != "t1"] + [t1[3], ruim, t1[1], t1[0], t1[2]]
        prod["eventos"].append({"t": "2026-10-20T10:07:00", "tarefa": "t1", "operador": "o1", "acao": "retomar", "motivo": ""})
        prod["eventos"].append({"t": "2026-10-20T10:08:00", "tarefa": "t1", "operador": "o1", "acao": "pausar", "motivo": "setup"})
        p = C.producao(prod, *args)
        # t1 ganha 1 min (10:07-10:08) do o1; o resto igual ao arquivo em ordem
        self.assertEqual(p["ops"][0]["real_s"], certo["ops"][0]["real_s"] + 60)
        self.assertEqual({r["nome"]: round(r["real_s"]) for r in p["eficiencia_operador"]},
                         {k: v + (60 if k == "João" else 0) for k, v in
                          {r["nome"]: round(r["real_s"]) for r in certo["eficiencia_operador"]}.items()})



    def test_chapa_desenhada_e_numeracao(self):
        doc = {"parts": [{"id": 1, "A": 100000, "product": "a", "rank": 1}, {"id": 2, "A": 50000, "product": "b", "rank": 0}],
               "groups": {"A · 3 mm": {"w": 1000, "h": 1000, "shape": {"outline": [[0, 0], [1000, 0], [1000, 1000], [0, 1000]],
                                                                        "holes": [[[0, 0], [100, 0], [100, 100], [0, 100]]]}},
                          "B · 6 mm": {"w": 500, "h": 400}},
               "nest": {"res": {"A · 3 mm": {"sheets": [[{"id": 1}, {"id": 1}, {"id": 99}]]}, "B · 6 mm": {"sheets": [[{"id": 2}]]}}}}
        s = C.sheets_of_plan(doc)
        self.assertEqual(list(s), ["01", "02"])
        self.assertEqual(s["01"]["key"], "B · 6 mm")       # rank 0 vem primeiro, igual ao sheetSeq
        self.assertEqual(s["01"]["area"], 200000)
        self.assertEqual(s["02"]["area"], 1000000 - 10000)
        self.assertEqual(s["02"]["used"], 200000)          # peça 99 não existe: fica de fora
        self.assertEqual(s["02"]["pieces"], {"a": 2})

    def test_documento_estranho(self):
        for bad in (None, [], {"nest": "x"}, {"nest": {"res": {"k": {"sheets": "x"}}}}, {"nest": {"res": {"k": {"sheets": [[1, None]]}}}, "groups": {"k": "?"}}):
            C.sheets_of_plan(bad)

    def test_painel_vazio(self):
        out = C.painel({}, lambda pid: {}, None, None, date(2026, 10, 1), date(2026, 10, 3))
        self.assertEqual(out["cards"]["chapas"], 0)
        self.assertIsNone(out["cards"]["aproveitamento"])
        self.assertEqual(len(out["dias"]), 3)
        self.assertIsNone(out["producao"])


class ProducaoTests(unittest.TestCase):
    def setUp(self):
        self.p = C.producao(sample_prod(), date(2026, 10, 19), date(2026, 10, 25), datetime(2026, 10, 21, 10, 0, 0), "", "", set())

    def test_eficiencia(self):
        et = self.p["eficiencia_etapa"]
        self.assertEqual(et, [{"nome": "Corte", "previsto_s": 1200.0, "real_s": 1800.0, "eficiencia": 66.7}])
        op = {r["nome"]: r for r in self.p["eficiencia_operador"]}
        self.assertEqual((op["João"]["previsto_s"], op["João"]["real_s"], op["João"]["eficiencia"]), (900.0, 1500.0, 60.0))
        self.assertEqual(op["<script>x</script>"]["eficiencia"], 100.0)

    def test_pareto(self):
        self.assertEqual(self.p["paradas"], [{"motivo": "falta de material", "segundos": 1800.0, "vezes": 1, "acumulado": 75.0},
                                             {"motivo": "setup", "segundos": 600.0, "vezes": 1, "acumulado": 100.0}])

    def test_ops_lead_e_ao_vivo(self):
        ops = {r["numero"]: r for r in self.p["ops"]}
        self.assertEqual((ops["OP-0001"]["previsto_s"], ops["OP-0001"]["real_s"], ops["OP-0001"]["lead_s"]), (1200.0, 1800.0, 12000.0))
        self.assertEqual((ops["OP-0002"]["real_s"], ops["OP-0002"]["lead_s"]), (600.0, None))
        self.assertEqual(self.p["lead_medio_s"], 12000.0)
        live = self.p["ao_vivo"]
        self.assertEqual(len(live), 1)
        self.assertEqual((live[0]["operador"], live[0]["situacao"], live[0]["segundos"]), ("<script>x</script>", "andamento", 1200))

    def test_filtros_e_lixo(self):
        p = C.producao(sample_prod(), date(2026, 10, 19), date(2026, 10, 25), datetime(2026, 10, 21, 10), "Outro · 3 mm", "", set())
        self.assertEqual((p["ao_vivo"], p["paradas"], p["eficiencia_etapa"]), ([], [], []))
        p = C.producao(sample_prod(), date(2026, 10, 19), date(2026, 10, 25), datetime(2026, 10, 21, 10), "", "Outro", set())
        self.assertEqual(p["ops"], [])
        C.producao({"ops": "x", "tarefas": [None, 1], "eventos": {"a": 1}, "tempos": [{"tp_s": "x"}]}, date(2026, 1, 1), date(2026, 1, 2), datetime(2026, 1, 2), "", "", set())


if __name__ == "__main__":
    unittest.main()

"""custos_calc: perímetro, tempo real (cópia da regra do producao) e o custo de um caso feito à mão."""

import copy
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import custos_calc as cc

KEY = "MDF · 15 mm"
RECT = [[0, 0], [100, 0], [100, 50], [0, 50]]                     # perímetro 300, área 5000
SQ = [[0, 0], [100, 0], [100, 100], [0, 100]]                      # perímetro 400
HOLE = [[10, 10], [20, 10], [20, 20], [10, 20]]                    # perímetro 40, área 100

PLAN = {"id": "p1", "name": "Plano 1", "items": [{"id": "prA", "qty": 2}, {"id": "prB", "qty": 1}]}
DOC = {
    "parts": [{"id": 1, "product": "prA", "rings": [RECT], "A": 5000, "rank": 0},
              {"id": 2, "product": "prB", "rings": [SQ, HOLE], "A": 9900, "rank": 1}],
    "groups": {KEY: {"w": 1000, "h": 500}},                           # 0,5 m²
    "nest": {"res": {KEY: {"sheets": [[{"id": 1, "x": 0, "y": 0, "a": 0, "mi": 0},
                                       {"id": 1, "x": 0, "y": 60, "a": 90, "mi": 1},
                                       {"id": 2, "x": 200, "y": 0, "a": 0, "mi": 0}]]}}},
}
EV = [  # fora de ordem de propósito: 10 min + 30 min = 2400 s
    {"t": "2026-10-20T10:20:00", "tarefa": "t1", "operador": "o1", "acao": "retomar", "motivo": ""},
    {"t": "2026-10-20T10:00:00", "tarefa": "t1", "operador": "o1", "acao": "iniciar", "motivo": ""},
    {"t": "2026-10-20T10:10:00", "tarefa": "t1", "operador": "o1", "acao": "pausar", "motivo": "setup"},
    {"t": "2026-10-20T10:50:00", "tarefa": "t1", "operador": "o1", "acao": "concluir", "motivo": ""},
    {"t": "2026-10-20T09:00:00", "tarefa": "outra", "operador": "o1", "acao": "iniciar", "motivo": ""},
    {"t": "2026-10-20T12:00:00", "tarefa": "outra", "operador": "o1", "acao": "concluir", "motivo": ""},
]


def cad(modo="chapa", valor=100, refugo=0, taxa=60):
    return {"rev": 1, "precos": [{"id": "pr1", "key": KEY, "modo": modo, "valor": valor}],
            "horas": [{"id": "corte", "valor": taxa}] if taxa is not None else [], "config": {"refugoPct": refugo}}


def producao(eventos=(), tempos=()):
    return {"rev": 1, "etapas": [{"id": "corte", "nome": "Corte", "ordem": 1, "por": "chapa"}],
            "ops": [{"id": "op1", "plan": "p1"}, {"id": "op9", "plan": "outro"}],
            "tarefas": [{"id": "t1", "op": "op1", "etapa": "corte", "chapa": "01", "key": KEY, "produto": None, "qtd": 1},
                        {"id": "outra", "op": "op9", "etapa": "corte", "chapa": "01", "produto": None, "qtd": 1}],
            "eventos": list(eventos), "tempos": list(tempos)}


def prod_of(out, pid):
    return next(p for p in out["produtos"] if p["id"] == pid)


class GeometriaTests(unittest.TestCase):
    def test_perimetro_retangulo_e_invariante(self):
        self.assertAlmostEqual(cc.perimeter(RECT), 300)
        ang = math.radians(37)
        rot = [[x * math.cos(ang) - y * math.sin(ang) + 5, x * math.sin(ang) + y * math.cos(ang) - 3] for x, y in RECT]
        mir = [[-x, y] for x, y in RECT]
        self.assertAlmostEqual(cc.perimeter(rot), 300)
        self.assertAlmostEqual(cc.perimeter(mir), 300)

    def test_corte_e_contornos_por_chapa(self):
        out = cc.calcular(PLAN, DOC, cad(), None, {})
        sh = out["chapas"][0]
        self.assertEqual(sh["nn"], "01")
        self.assertAlmostEqual(sh["corte_mm"], 300 + 300 + 440)
        self.assertEqual(sh["contornos"], 4)
        self.assertEqual(sh["pecas"], 3)
        self.assertAlmostEqual(sh["area_m2"], 0.5)
        self.assertAlmostEqual(sh["usado_m2"], 0.0199)

    def test_area_sem_A_vem_dos_aneis(self):
        doc = copy.deepcopy(DOC)
        del doc["parts"][1]["A"]
        out = cc.calcular(PLAN, doc, cad(), None, {})
        self.assertAlmostEqual(out["chapas"][0]["usado_m2"], 0.0199)

    def test_numeracao_igual_ao_sheetSeq(self):
        res = {"A": {"sheets": [[{"id": 2}], [{"id": 1}]]}, "B": {"sheets": [[{"id": 1}]]}}
        parts = {1: {"rank": 0}, 2: {"rank": 5}}
        self.assertEqual(cc.sheet_order(res, parts), [("01", "A", 1), ("02", "B", 0), ("03", "A", 0)])


class TempoRealTests(unittest.TestCase):
    def test_soma_intervalos(self):
        self.assertEqual(cc.tempo_real(EV, "t1"), 2400)
        self.assertEqual(cc.tempo_real(EV, "outra"), 3 * 3600)

    def test_intervalo_aberto_e_lixo(self):
        ev = [{"t": "2026-10-20T10:00:00Z", "tarefa": "x", "acao": "iniciar"},
              {"t": "2026-10-20T10:01:00Z", "tarefa": "x", "acao": "pausar"},
              {"t": "2026-10-20T10:02:00Z", "tarefa": "x", "acao": "retomar"},
              {"t": "não é data", "tarefa": "x", "acao": "concluir"}, "lixo", None]
        self.assertEqual(cc.tempo_real(ev, "x"), 60)
        self.assertEqual(cc.tempo_real(None, "x"), 0)
        self.assertEqual(cc.tempo_real([], "x"), 0)


class CustoTests(unittest.TestCase):
    def test_tempo_real_do_apontamento(self):
        out = cc.calcular(PLAN, DOC, cad(), producao(EV, [{"produto": "prA", "etapa": "corte", "tp_s": 999}]), {"prA": "Mesa"})
        corte = out["etapas"][0]
        self.assertEqual(corte["origem"], "real")
        self.assertAlmostEqual(corte["horas"], 2400 / 3600)
        self.assertAlmostEqual(corte["custo"], 40.0)           # 40 min × R$ 60/h
        a, b = prod_of(out, "prA"), prod_of(out, "prB")
        self.assertAlmostEqual(a["material"], 100 * 10000 / 19900)
        self.assertAlmostEqual(a["etapas"]["corte"]["custo"], 40 * 10000 / 19900)
        self.assertAlmostEqual(a["total"], 140 * 10000 / 19900)
        self.assertAlmostEqual(a["unitario"], 140 * 10000 / 19900 / 2)
        self.assertAlmostEqual(b["total"], 140 * 9900 / 19900)
        self.assertEqual(a["nome"], "Mesa")
        self.assertAlmostEqual(out["totais"]["total"], 140.0)

    def test_evento_estragado_nao_derruba(self):
        lixo = [{"t": "2026-10-20T10:00:00", "tarefa": ["t1"], "acao": "iniciar"}, {"tarefa": {"x": 1}}, "texto", None]
        out = cc.calcular(PLAN, DOC, cad(), producao(EV + lixo), {})
        self.assertAlmostEqual(out["totais"]["total"], 140.0)   # o resto conta igual

    def test_tp_cronoanalise_vence_apontamento_mais_novo(self):
        out = cc.calcular(PLAN, DOC, cad(), producao((), [
            {"produto": "prA", "etapa": "corte", "tp_s": 100, "origem": "cronoanalise", "em": "2026-10-01T10:00:00"},
            {"produto": "prA", "etapa": "corte", "tp_s": 600, "origem": "apontamento", "em": "2026-10-05T10:00:00"}]), {})
        self.assertAlmostEqual(out["etapas"][0]["horas"], 100 * 2 / 3600)
        out = cc.calcular(PLAN, DOC, cad(), producao((), [
            {"produto": "prA", "etapa": "corte", "tp_s": 600, "origem": "apontamento", "em": "2026-10-05T10:00:00"},
            {"produto": "prA", "etapa": "corte", "tp_s": 100, "origem": "apontamento", "em": "2026-10-01T10:00:00"}]), {})
        self.assertAlmostEqual(out["etapas"][0]["horas"], 600 * 2 / 3600)   # sem crono: o mais recente, não o último da lista

    def test_so_tp(self):
        out = cc.calcular(PLAN, DOC, cad(), producao((), [{"produto": "prA", "etapa": "corte", "tp_s": 100},
                                                            {"produto": "prA", "etapa": "corte", "tp_s": 600}]), {})
        corte = out["etapas"][0]
        self.assertEqual(corte["origem"], "tp")
        self.assertAlmostEqual(corte["horas"], 600 * 2 / 3600)  # último TP × quantidade
        self.assertAlmostEqual(corte["custo"], 20.0)
        self.assertAlmostEqual(prod_of(out, "prA")["etapas"]["corte"]["custo"], 20.0)
        self.assertAlmostEqual(prod_of(out, "prB")["etapas"]["corte"]["custo"], 0.0)
        self.assertAlmostEqual(out["totais"]["total"], 120.0)

    def test_sem_tempo(self):
        out = cc.calcular(PLAN, DOC, cad(), None, {})
        self.assertEqual(out["etapas"][0]["origem"], "sem_tempo")
        self.assertIsNone(out["etapas"][0]["custo"])
        self.assertFalse(out["producao"])
        self.assertAlmostEqual(out["totais"]["total"], 100.0)

    def test_por_m2_e_refugo(self):
        self.assertAlmostEqual(cc.calcular(PLAN, DOC, cad("m2", 300), None, {})["totais"]["material"], 150.0)
        # 10% da sobra (480100 de 500000 mm²) volta: 100 − 100 × 0,9602 × 0,1
        self.assertAlmostEqual(cc.calcular(PLAN, DOC, cad("chapa", 100, 10), None, {})["totais"]["material"], 90.398)

    def test_sem_preco_e_sem_taxa_avisam(self):
        c = cad(taxa=None)
        c["precos"] = []
        out = cc.calcular(PLAN, DOC, c, producao(EV), {})
        self.assertIsNone(out["chapas"][0]["material"])
        self.assertIsNone(out["etapas"][0]["custo"])
        self.assertEqual(len(out["avisos"]), 2)

    def test_dados_vazios_ou_estragados_nao_quebram(self):
        for doc in ({}, {"parts": "x", "groups": [], "nest": {"res": {KEY: {"sheets": {"a": 1}}}}},
                    {"parts": [{"id": [1]}, None], "nest": {"res": {KEY: {"sheets": [[{"id": [1]}, 5]]}}}}):
            cc.calcular({}, doc, {}, None, {})
        cc.calcular(PLAN, DOC, cad(), {"ops": "x", "tarefas": [{"op": ["l"]}], "eventos": 3, "etapas": [None]}, {})


if __name__ == "__main__":
    unittest.main()

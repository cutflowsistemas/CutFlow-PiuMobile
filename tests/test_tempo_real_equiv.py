"""Regra do tempo real e do TP: o mesmo código em producao_calc, custos_calc e indicadores_calc, e os mesmos resultados.

Os módulos não importam um do outro (cada um é empacotado sozinho); aqui eles são carregados pelo caminho.
"""

import importlib.util
import inspect
import math
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path

LOCAL = Path(__file__).resolve().parents[1] / "local"
COPIAS = {}
for nome, arq in (("producao", "producao_calc.py"), ("custos", "custos_calc.py"), ("indicadores", "indicadores_calc.py")):
    sys.path.insert(0, str(LOCAL / nome))
    spec = importlib.util.spec_from_file_location("equiv_" + nome, LOCAL / nome / arq)
    COPIAS[nome] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(COPIAS[nome])
REGRA = ("_ts", "tempo_real", "tp_indice", "tp_de")


def ev(t, acao, tarefa="t"):
    return {"t": t, "tarefa": tarefa, "acao": acao}


def local_iso(d: datetime) -> str:
    return d.astimezone().isoformat()   # mesmo instante, com o fuso desta máquina


class CodigoIgual(unittest.TestCase):
    def test_mesmo_codigo_nos_tres(self):
        base = {f: inspect.getsource(getattr(COPIAS["producao"], f)) for f in REGRA}
        for nome, m in COPIAS.items():
            for f in REGRA:
                self.assertEqual(inspect.getsource(getattr(m, f)), base[f], "%s.%s divergiu" % (nome, f))


class TempoReal(unittest.TestCase):
    def todos(self, eventos, tarefa="t", agora=None):
        out = {n: m.tempo_real(eventos, tarefa, agora) for n, m in COPIAS.items()}
        self.assertEqual(len(set(out.values())), 1, out)
        return out["producao"]

    def test_pausas_ordem_e_lixo(self):
        evs = [ev("2026-10-20T10:00:00", "iniciar"), ev("2026-10-20T10:10:00", "pausar"),
               ev("2026-10-20T10:20:00", "retomar"), ev("2026-10-20T10:25:00", "concluir"),
               ev("2026-10-20T09:00:00", "iniciar", "outra"), ev("lixo", "iniciar"), {"tarefa": "t", "acao": "pausar"},
               ev(None, "concluir"), ev("2026-10-20T10:00:00" + "0" * 40, "iniciar"), "texto", None]
        self.assertEqual(self.todos(evs), 900)
        self.assertEqual(self.todos(list(reversed(evs))), 900)   # fora de ordem: ordena pelo horário
        self.assertEqual(self.todos(None), 0)
        self.assertEqual(self.todos({"t": 1}), 0)
        self.assertEqual(self.todos([ev("2026-10-20T10:00:00", "pausar")]), 0)

    def test_iniciar_repetido_e_empate(self):
        evs = [ev("2026-10-20T10:00:00", "iniciar"), ev("2026-10-20T10:05:00", "retomar"),   # 2º início não reabre
               ev("2026-10-20T10:10:00", "pausar"), ev("2026-10-20T10:10:00", "retomar"),    # empate: ordem gravada
               ev("2026-10-20T10:12:00", "concluir"), ev("2026-10-20T10:13:00", "pausar")]
        self.assertEqual(self.todos(evs), 720)

    def test_aberto_so_conta_com_agora(self):
        evs = [ev("2026-10-20T10:00:00", "iniciar")]
        self.assertEqual(self.todos(evs), 0)
        self.assertEqual(self.todos(evs, agora="2026-10-20T10:01:30"), 90)
        self.assertEqual(self.todos(evs, agora="2026-10-20T09:00:00"), 0)   # relógio para trás: nunca negativo
        self.assertEqual(self.todos(evs, agora="não é data"), 0)

    def test_fuso_z_e_sem_fuso_no_mesmo_relogio(self):
        d = datetime(2026, 10, 20, 10, 0, 0)
        # sem fuso = hora local; com fuso = convertida: misturar os dois dá o intervalo certo
        evs = [ev(d.isoformat(), "iniciar"), ev(local_iso(d + timedelta(minutes=30)), "concluir")]
        self.assertEqual(self.todos(evs), 1800)
        z = [ev("2026-10-20T13:00:00Z", "iniciar"), ev("2026-10-20T10:30:00-03:00", "concluir")]
        self.assertEqual(self.todos(z), 1800)

    def test_mudanca_de_horario_conta_o_tempo_de_verdade(self):
        # mesmo instante escrito com dois fusos (como numa troca de horário de verão): 1 h de trabalho, não 0 nem 2
        evs = [ev("2026-02-21T23:30:00-02:00", "iniciar"), ev("2026-02-21T23:30:00-03:00", "concluir")]
        self.assertEqual(self.todos(evs), 3600)


class Tp(unittest.TestCase):
    def todos(self, tempos, produto, etapa, antes=None):
        out = {n: m.tp_de(m.tp_indice(tempos), produto, etapa, antes) for n, m in COPIAS.items()}
        self.assertEqual(len({repr(v) for v in out.values()}), 1, out)
        return out["producao"]

    def ap(self, tp, em, produto="pr", etapa="corte"):
        return {"produto": produto, "etapa": etapa, "tp_s": tp, "origem": "apontamento", "em": em}

    def test_cronoanalise_vence_e_sem_ela_o_mais_recente(self):
        tempos = [self.ap(100, "2026-10-01T10:00:00"), self.ap(300, "2026-10-03T10:00:00"), self.ap(200, "2026-10-02T10:00:00")]
        self.assertEqual(self.todos(tempos, "pr", "corte"), 300.0)
        crono = {"produto": "pr", "etapa": "corte", "tp_s": 50, "origem": "cronoanalise", "em": "2026-09-01T00:00:00"}
        self.assertEqual(self.todos(tempos + [crono], "pr", "corte"), 50.0)
        self.assertEqual(self.todos(tempos + [crono], "pr", "corte", "2026-09-02T00:00:00"), 50.0)   # crono vale sempre
        self.assertIsNone(self.todos(tempos, "pr", "outra"))
        self.assertIsNone(self.todos(tempos, "outro", "corte"))

    def test_antes_tira_o_proprio_apontamento(self):
        tempos = [self.ap(100, "2026-10-01T10:00:00"), self.ap(300, "2026-10-03T10:00:00"), self.ap(999, None)]
        self.assertEqual(self.todos(tempos, "pr", "corte", "2026-10-03T10:00:00"), 100.0)   # o de 03/10 é o dela
        self.assertEqual(self.todos(tempos, "pr", "corte", "2026-10-03T10:00:01"), 300.0)
        self.assertIsNone(self.todos(tempos, "pr", "corte", "2026-10-01T10:00:00"))
        self.assertEqual(self.todos(tempos, "pr", "corte"), 300.0)   # sem antes: sem data perde para com data
        self.assertEqual(self.todos(tempos, "pr", "corte", "lixo"), 300.0)   # antes inválido: como se não houvesse

    def test_empate_vale_o_ultimo_gravado(self):
        self.assertEqual(self.todos([self.ap(100, None), self.ap(600, None)], "pr", "corte"), 600.0)
        self.assertEqual(self.todos([self.ap(100, "2026-10-01T10:00:00"), self.ap(600, "2026-10-01T10:00:00")], "pr", "corte"), 600.0)

    def test_registro_invalido_fica_de_fora(self):
        ruins = [self.ap(True, None), self.ap("100", None), self.ap(math.nan, None), self.ap(math.inf, None),
                 self.ap(0, None), self.ap(-5, None), self.ap(None, None), {"produto": ["x"], "etapa": "corte", "tp_s": 1},
                 {"produto": "pr", "etapa": 7, "tp_s": 1}, "texto", None]
        self.assertIsNone(self.todos(ruins, "pr", "corte"))
        self.assertEqual(self.todos(ruins + [self.ap(42, None)], "pr", "corte"), 42.0)
        self.assertEqual(self.todos([self.ap(7, None, produto=None)], None, "corte"), 7.0)   # tarefa de chapa: produto None
        self.assertIsNone(self.todos(None, "pr", "corte"))


if __name__ == "__main__":
    unittest.main()

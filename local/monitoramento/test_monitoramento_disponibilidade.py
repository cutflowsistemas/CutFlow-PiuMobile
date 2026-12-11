"""Disponibilidade: o que cada buraco entre batimentos quer dizer, o resumo dos 30 dias e quem grava os marcadores."""

import os
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
import monitoramento_calc as c  # noqa: E402
import monitoramento_coleta as base  # noqa: E402
import monitoramento_coleta_win as win  # noqa: E402
import monitoramento_dados as d  # noqa: E402
import monitoramento_gravador as g  # noqa: E402


def em(texto):
    return int(time.mktime(time.strptime(texto, "%Y-%m-%d %H:%M:%S")) * 1000)


MIN = 60_000


def b(t, vida="a", tipo="batimento", **kw):
    return {"t": t, "tipo": tipo, "vida": vida, "sono": 0, **kw}


def vivo(de, n, vida="a", **kw):
    """Um início e n batimentos de minuto em minuto."""
    return [b(de, vida, "inicio")] + [b(de + i * MIN, vida, **kw) for i in range(1, n + 1)]


T = em("2026-12-01 08:00:00")


class Interrupcoes(unittest.TestCase):
    def ver(self, registros):
        return [(x["tipo"], (x["de"] - T) // 1000, (x["ate"] - T) // 1000) for x in c.interrupcoes(registros)]

    def test_sem_buraco(self):
        self.assertEqual(self.ver(vivo(T, 10)), [])
        self.assertEqual(self.ver([]), [])

    def test_aceita_os_registros_um_de_cada_vez(self):
        r = vivo(T, 3) + [b(T + 10 * MIN)] + vivo(T + 11 * MIN, 2)
        self.assertEqual(c.disponibilidade(iter(r), T + 20 * MIN), c.disponibilidade(r, T + 20 * MIN))
        self.assertEqual(c.disponibilidade(iter([]), T)["pct"], None)

    def test_buraco_na_mesma_partida_e_queda(self):
        for falta, esperado in ((149, []), (150, []), (151, [("queda", 60, 211)])):
            r = vivo(T, 1) + [b(T + MIN + falta * 1000)]
            self.assertEqual(self.ver(r), esperado, falta)

    def test_computador_suspenso(self):
        r = vivo(T, 1) + [b(T + 11 * MIN, sono=5 * MIN)]
        self.assertTrue(c.interrupcoes(r)[0]["suspenso"])
        r[-1]["sono"] = 5 * MIN - 1
        self.assertFalse(c.interrupcoes(r)[0]["suspenso"])

    def test_nova_partida_sem_parada_e_queda_mesmo_curta(self):
        r = vivo(T, 2) + vivo(T + 3 * MIN, 1, "b")
        self.assertEqual(self.ver(r), [("queda", 120, 180)])

    def test_com_parada_limpa_vira_reinicio_ate_quinze_minutos(self):
        for volta, tipo in ((10, "reinicio"), (900, "reinicio"), (901, "desligado")):
            r = vivo(T, 1) + [b(T + 90_000, "a", "parada"), b(T + 90_000 + volta * 1000, "b", "inicio")]
            self.assertEqual(self.ver(r), [(tipo, 90, 90 + volta)], volta)

    def test_parada_de_outra_partida_nao_vale(self):
        r = vivo(T, 1) + [b(T + 2 * MIN, "outra", "parada"), b(T + 3 * MIN, "b", "inicio")]
        self.assertEqual(self.ver(r), [("queda", 60, 180)])

    def test_batimento_depois_da_parada_desfaz_a_parada(self):
        r = vivo(T, 1) + [b(T + 90_000, "a", "parada"), b(T + 2 * MIN), b(T + 3 * MIN, "b", "inicio")]
        self.assertEqual(self.ver(r), [("queda", 120, 180)])

    def test_relogio_que_voltou_nao_vira_queda(self):
        r = vivo(T, 2) + [b(T - 3600_000), b(T - 3600_000 + MIN)]
        self.assertEqual(c.interrupcoes(r), [])
        r = vivo(T, 2) + vivo(T - 3600_000, 1, "b")
        self.assertEqual(c.interrupcoes(r), [])


class Resumo(unittest.TestCase):
    def dia(self, r, data):
        return next(x for x in r["dias"] if x["data"] == data)

    def test_sem_nenhum_dado(self):
        r = c.disponibilidade([], T)
        self.assertEqual((len(r["dias"]), r["pct"], r["quedas"], r["media_volta_s"], r["incidentes"]), (30, None, 0, None, []))
        self.assertEqual({x["estado"] for x in r["dias"]}, {"sem_dados"})
        self.assertEqual((r["dias"][-1]["data"], r["dias"][0]["data"]), ("2026-12-01", "2026-11-02"))

    def test_no_ar_desde_o_primeiro_batimento(self):
        r = c.disponibilidade(vivo(T, 60), T + 60 * MIN)
        self.assertEqual((r["pct"], self.dia(r, "2026-12-01")["estado"], self.dia(r, "2026-11-30")["estado"]),
                         (100.0, "no_ar", "sem_dados"))

    def test_queda_reinicio_e_percentual(self):
        reg = vivo(T, 60)                                            # 08:00-09:00
        reg += vivo(T + 70 * MIN, 20, "b")                           # queda de 10 min
        reg += [b(T + 90 * MIN, "b", "parada")] + vivo(T + 95 * MIN, 5, "c")   # reinício de 5 min
        r = c.disponibilidade(reg, T + 100 * MIN)
        self.assertEqual((r["quedas"], r["quedas_s"], r["reinicios"], r["media_volta_s"]), (1, 600, 1, 450))
        self.assertEqual(r["pct"], 85.0)
        hoje = self.dia(r, "2026-12-01")
        self.assertEqual(hoje["estado"], "queda")
        self.assertEqual(hoje["eventos"], ["fora do ar 10 min", "reiniciado 5 min"])
        self.assertEqual([(i["tipo"], i["duracao_s"], i["texto"]) for i in r["incidentes"]],
                         [("reinicio", 300, "Reiniciado."), ("queda", 600, "Parou sem registro de parada.")])

    def test_desligado_de_proposito_sai_da_conta(self):
        reg = vivo(T, 60) + [b(T + 60 * MIN + 5000, "a", "parada")] + vivo(T + 600 * MIN, 60, "b")
        r = c.disponibilidade(reg, T + 660 * MIN)
        self.assertEqual((r["pct"], r["quedas"], r["reinicios"], r["incidentes"]), (100.0, 0, 0, []))
        self.assertEqual(self.dia(r, "2026-12-01")["estado"], "no_ar")
        self.assertIn("desligado de propósito", self.dia(r, "2026-12-01")["eventos"][0])

    def test_dia_inteiro_desligado_ou_fora(self):
        reg = vivo(T - 3 * 86400_000, 5)
        reg += [b(T - 3 * 86400_000 + 6 * MIN, "a", "parada")] + vivo(T, 5, "b")
        r = c.disponibilidade(reg, T + 5 * MIN)
        self.assertEqual([self.dia(r, d)["estado"] for d in ("2026-11-28", "2026-11-29", "2026-11-30", "2026-12-01")],
                         ["no_ar", "desligado", "desligado", "no_ar"])
        r = c.disponibilidade(vivo(T - 2 * 86400_000, 5) + vivo(T, 5, "b"), T + 5 * MIN)
        self.assertEqual(self.dia(r, "2026-11-30")["estado"], "queda")

    def test_dia_lento_e_ordem_do_pior(self):
        reg = vivo(T, 5) + [b(T + i * MIN, lento=True) for i in range(6, 46)]
        r = c.disponibilidade(reg, T + 45 * MIN)
        hoje = self.dia(r, "2026-12-01")
        self.assertEqual((hoje["estado"], hoje["eventos"]), ("lento", ["lento 40 min"]))
        self.assertEqual(r["pct"], 100.0)
        self.assertEqual(r["incidentes"], [{"data": "2026-12-01", "tipo": "lento", "duracao_s": 2400,
                                            "texto": "Respostas acima do limite."}])
        reg += [b(T + 46 * MIN, "a", "parada")] + vivo(T + 47 * MIN, 2, "b")
        self.assertEqual(self.dia(c.disponibilidade(reg, T + 49 * MIN), "2026-12-01")["estado"], "lento")
        reg += vivo(T + 80 * MIN, 1, "d")
        self.assertEqual(self.dia(c.disponibilidade(reg, T + 81 * MIN), "2026-12-01")["estado"], "queda")

    def test_so_os_ultimos_trinta_dias_contam(self):
        velho = T - 40 * 86400_000
        reg = vivo(velho, 5) + vivo(velho + 60 * MIN, 5, "b") + vivo(T - 29 * 86400_000, 5, "c")
        r = c.disponibilidade(reg, T)
        self.assertLessEqual(len(r["incidentes"]), 1)
        self.assertEqual(r["dias"][0]["estado"], "queda")

    def test_duracao_escrita(self):
        self.assertEqual([c.duracao_texto(s) for s in (0, 59, 60, 3599, 3600, 5400)],
                         ["0 s", "59 s", "1 min", "59 min", "1 h", "1 h 30 min"])


class Leitor:
    def __init__(self):
        self.fechar = None
        self.desfeito = 0

    def sono_ms(self):
        return 1234

    def ouvir_fechamento(self, ao_fechar):
        self.fechar = ao_fechar
        return lambda: setattr(self, "desfeito", self.desfeito + 1)


class Gravacao(unittest.TestCase):
    def setUp(self):
        antes = os.environ.get("NEST_DATA")
        os.environ["NEST_DATA"] = tempfile.mkdtemp(prefix="nest-mon-grav-")
        self.addCleanup(lambda: os.environ.__setitem__("NEST_DATA", antes) if antes else os.environ.pop("NEST_DATA", None))
        g._VIDAS.clear()
        self.relogio = [1_796_000_000.0]
        self.l, self.dados = Leitor(), d.Dados()

    def novo(self, vida="v1"):
        return g.Gravador(self.dados, self.l, hora=lambda: self.relogio[0], vida=vida)

    def linhas(self):
        return [(x["tipo"], x["vida"]) for x in self.dados.registro("batimentos").ler()]

    def test_um_inicio_por_processo_mesmo_recarregando(self):
        a = self.novo()
        a.abrir()
        a.batimento(False)
        a.fechar(False)   # o módulo foi recarregado: o processo segue
        b_ = self.novo()
        b_.abrir()
        b_.batimento(True)
        self.assertEqual(self.linhas(), [("inicio", "v1"), ("batimento", "v1"), ("batimento", "v1")])
        ultima = self.dados.registro("batimentos").ler()[-1]
        self.assertEqual(ultima, {"t": 1_796_000_000_000, "tipo": "batimento", "vida": "v1", "sono": 1234, "lento": True})
        self.assertEqual(self.l.desfeito, 1)

    def test_parada_limpa_uma_vez_e_sem_batimento_depois(self):
        a = self.novo()
        a.abrir()
        a.fechar(True)
        a.parada()
        a.batimento(False)
        self.assertEqual(self.linhas(), [("inicio", "v1"), ("parada", "v1")])

    def test_fechar_a_janela_grava_a_parada(self):
        a = self.novo()
        a.abrir()
        self.l.fechar()
        self.assertEqual(self.linhas()[-1], ("parada", "v1"))

    def test_leitor_sem_sono_ou_quebrado(self):
        self.l.sono_ms = unittest.mock.Mock(side_effect=OSError)
        a = self.novo()
        a.abrir()
        a.batimento(False)
        ultimo = self.dados.registro("batimentos").ler()[-1]   # sem leitura de sono o batimento sai assim mesmo
        self.assertEqual((ultimo["tipo"], ultimo.get("sono", 0)), ("batimento", 0))

    def test_vida_do_processo_e_unica(self):
        self.assertRegex(g.VIDA, r"^[0-9a-f]{12}$")


class LeitorPadrao(unittest.TestCase):
    def test_sem_suspensao_nem_aviso_de_fechamento(self):
        l = base.Leitor()
        self.assertIsNone(l.sono_ms())
        l.ouvir_fechamento(lambda: None)()


@unittest.skipUnless(os.name == "nt", "APIs do Windows")
class Windows(unittest.TestCase):
    def test_tempo_suspenso(self):
        v = win.LeitorWindows().sono_ms()
        self.assertGreaterEqual(v, 0)

    def test_so_fechar_sair_e_desligar_gravam(self):
        l = win.LeitorWindows()
        chamadas, registros = [], []
        with unittest.mock.patch.object(l.k, "SetConsoleCtrlHandler", lambda rotina, ligar: registros.append((rotina, ligar))):
            desfaz = l.ouvir_fechamento(lambda: chamadas.append(1))
            rotina = registros[0][0]
            self.assertEqual([rotina(e) for e in (0, 1, 2, 5, 6)], [0] * 5)   # devolve falso: o Windows segue
            self.assertEqual(len(chamadas), 3)
            desfaz()
        self.assertEqual([x[1] for x in registros], [1, 0])
        self.assertIs(registros[0][0], registros[1][0])

    def test_erro_ao_gravar_nao_escapa_para_o_windows(self):
        l = win.LeitorWindows()
        registros = []
        with unittest.mock.patch.object(l.k, "SetConsoleCtrlHandler", lambda r, x: registros.append(r)):
            l.ouvir_fechamento(unittest.mock.Mock(side_effect=OSError))
            self.assertEqual(registros[0](2), 0)

    def test_registro_de_verdade_entra_e_sai(self):
        win.LeitorWindows().ouvir_fechamento(lambda: None)()


if __name__ == "__main__":
    unittest.main()

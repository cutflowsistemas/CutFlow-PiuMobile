"""Alertas (tempo mínimo e histerese), gargalos (logo abaixo e logo acima do limite), regressões e capacidade."""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import monitoramento_calc as c  # noqa: E402

GB, MIB, DIA = 1024 ** 3, 1024 ** 2, 86400


class Alerta(unittest.TestCase):
    def roda(self, leituras, dur=10, fora=60):
        estado, eventos = c.estado_alerta(), []
        for agora, valor in leituras:
            estado, ev = c.passo_alerta(estado, valor, agora, 85, 80, dur, fora)
            if ev:
                eventos.append((agora, ev))
        return estado, eventos

    def test_so_dispara_depois_do_tempo_minimo_e_acima_do_limite(self):
        self.assertEqual(self.roda([(0, 90), (9, 90)])[1], [])
        e, ev = self.roda([(0, 90), (10, 90), (20, 90)])
        self.assertEqual((ev, e["ativo"], e["desde"]), ([(10, "disparou")], True, 10))
        self.assertEqual(self.roda([(0, 85), (100, 85)])[1], [])   # no limite não é acima

    def test_queda_no_meio_recomeca_a_contar(self):
        self.assertEqual(self.roda([(0, 90), (5, 80), (6, 90), (15, 90)])[1], [])
        self.assertEqual(self.roda([(0, 90), (5, 80), (6, 90), (16, 90)])[1], [(16, "disparou")])

    def test_sai_so_abaixo_da_saida_pelo_tempo_minimo(self):
        base = [(0, 90), (10, 90)]
        self.assertTrue(self.roda(base + [(20, 80), (200, 80)])[0]["ativo"])    # na saída não é abaixo
        self.assertTrue(self.roda(base + [(20, 79), (79, 79)])[0]["ativo"])
        e, ev = self.roda(base + [(20, 79), (80, 79)])
        self.assertEqual((e["ativo"], ev[-1], e["desde"]), (False, (80, "encerrou"), None))
        self.assertTrue(self.roda(base + [(20, 79), (50, 82), (60, 79), (110, 79)])[0]["ativo"])

    def test_sem_leitura_nao_dispara_nem_encerra(self):
        e, ev = self.roda([(0, 90), (5, None), (11, 90)])
        self.assertEqual(ev, [])
        self.assertFalse(e["sem_leitura"])
        e, ev = self.roda([(0, 90), (10, 90), (20, 70), (50, None), (90, 70)])
        self.assertTrue(e["ativo"])   # o tempo fora recomeçou depois do buraco
        e = self.roda([(0, 90), (10, 90), (500, None)])[0]
        self.assertEqual((e["ativo"], e["sem_leitura"]), (True, True))

    def test_regra_sim_ou_nao_com_duracao_zero(self):
        e = c.estado_alerta()
        e, ev = c.passo_alerta(e, 1, 0, 0.5, 0.5, 0, 0)
        self.assertEqual((ev, e["ativo"]), ("disparou", True))
        self.assertEqual(c.passo_alerta(e, 0, 1, 0.5, 0.5, 0, 0)[1], "encerrou")

    def test_nao_muda_o_estado_recebido(self):
        e = c.estado_alerta()
        c.passo_alerta(e, 99, 0, 85, 80, 0, 60)
        self.assertEqual(e, c.estado_alerta())

    def test_saida_acompanha_o_limite(self):
        regra = {r["id"]: r for r in c.REGRAS}
        self.assertEqual(c.saida_do_limite(regra["cpu"], 85), 80)
        self.assertAlmostEqual(c.saida_do_limite(regra["cpu"], 51), 48)
        self.assertEqual(c.saida_do_limite(regra["api"], 1000), 800)
        self.assertEqual(c.saida_do_limite(regra["backup"], None), 0.5)

    def test_texto_diz_o_valor_e_a_regra(self):
        self.assertEqual(c.texto_alerta("cpu", 88.4, 85, 300),
                         "88% na média do último minuto · regra: acima de 85% por 5 min")
        self.assertEqual(c.texto_alerta("memoria", 91, 90, 60), "91% agora · regra: acima de 90% por 1 min")
        self.assertEqual(c.texto_alerta("api", 412.2, 300, 10), "p95 413 ms · regra: acima de 300 ms por 10 s")
        self.assertEqual(c.texto_alerta("sinal", 3.14, 2, 60),
                         "perda de 3,1% (pode ser aba escondida) · regra: acima de 2% por 1 min")
        self.assertEqual(c.texto_alerta("disco", 91, 90.5, 60), "91% cheio · regra: acima de 90,5% por 1 min")
        self.assertIn("disco com problema", c.texto_alerta("estado_disco", 1, None, 0))
        self.assertIn("falhou ou está atrasado", c.texto_alerta("backup", 1, None, 0))
        self.assertEqual(c.texto_alerta("cpu", None, 85, 300), "sem leitura · regra: acima de 85% por 5 min")


class Regressao(unittest.TestCase):
    def test_reta_exata(self):
        a, b, r2 = c.regressao([(0, 5), (1, 7), (2, 9)])
        self.assertAlmostEqual(a, 2)
        self.assertAlmostEqual(b, 5)
        self.assertAlmostEqual(r2, 1)

    def test_ruido_baixa_o_r2(self):
        self.assertLess(c.regressao([(0, 0), (1, 10), (2, 1), (3, 9)])[2], 0.5)

    def test_sem_variacao(self):
        self.assertEqual(c.regressao([(0, 4), (1, 4)]), (0.0, 4.0, 0.0))
        for pontos in ([], [(1, 1)], [(2, 1), (2, 9)]):
            self.assertIsNone(c.regressao(pontos), pontos)


def dados(**mudar):
    base = {"motor_rodando": False, "cpu": 10.0, "p95_com": (None, 0), "p95_sem": (None, 0), "store_p95": 50.0,
            "store_juntos": 0, "antivirus": (0, 10), "sinal": 0.0, "memoria_servidor": [], "disco": [], "disco_total": 100 * GB}
    base.update(mudar)
    return base


def reta(dias, inicio, por_dia, passo_h=1):
    return [(h * 3600, inicio + por_dia * h / 24) for h in range(0, int(dias * 24) + 1, passo_h)]


class Gargalos(unittest.TestCase):
    def um(self, ident, **mudar):
        return c.detectar(dados(**mudar))[ident]

    def test_lista_e_ordem(self):
        self.assertEqual(list(c.detectar(dados())), ["encaixe", "gravacoes", "antivirus", "sinal", "memoria", "disco"])

    def test_encaixe_pesando_na_api(self):
        liga = dict(motor_rodando=True, cpu=85.0, p95_com=(150.0, 20), p95_sem=(100.0, 20))
        a = self.um("encaixe", **liga)
        self.assertEqual((a["impacto"], a["titulo"]), (50, "Encaixe ocupa quase todo o processador"))
        self.assertIn("1,5×", a["texto"])
        self.assertIn("85%", a["medida"])
        for mudar in ({"motor_rodando": False}, {"cpu": 84.9}, {"p95_com": (149.0, 20)}):
            self.assertIs(self.um("encaixe", **{**liga, **mudar}), False, mudar)
        for mudar in ({"motor_rodando": None}, {"cpu": None}, {"p95_com": (500.0, 19)}, {"p95_sem": (100.0, 19)}):
            self.assertIsNone(self.um("encaixe", **{**liga, **mudar}), mudar)

    def test_gravacoes_ao_mesmo_tempo(self):
        a = self.um("gravacoes", store_juntos=2, store_p95=360.0)
        self.assertEqual(a["impacto"], 20)
        self.assertIn("ao mesmo tempo", a["texto"])
        self.assertIs(self.um("gravacoes", store_juntos=1, store_p95=360.0), False)
        self.assertIs(self.um("gravacoes", store_juntos=2, store_p95=300.0), False)
        self.assertIsNone(self.um("gravacoes", store_juntos=2, store_p95=None))

    def test_antivirus_coincidindo(self):
        a = self.um("antivirus", antivirus=(3, 10))
        self.assertIn("coincidiu", a["texto"].lower())
        self.assertNotIn("causa", a["texto"].lower())
        self.assertNotIn("tirar", a["sugestao"].lower())
        self.assertIs(self.um("antivirus", antivirus=(2, 10)), False)
        self.assertIsNone(self.um("antivirus", antivirus=(0, 0)))

    def test_sinal(self):
        a = self.um("sinal", sinal=3.0)
        self.assertEqual(a["impacto"], 50)
        self.assertIn("aba escondida", a["texto"])
        self.assertIs(self.um("sinal", sinal=2.0), False)
        self.assertIsNone(self.um("sinal", sinal=None))

    def test_memoria_do_servidor(self):
        a = self.um("memoria", memoria_servidor=reta(3, 200 * MIB, 10 * MIB))
        self.assertIn("10 MB por dia", a["medida"])
        self.assertIs(self.um("memoria", memoria_servidor=reta(3, 200 * MIB, 9 * MIB)), False)
        self.assertIsNone(self.um("memoria", memoria_servidor=reta(1.9, 200 * MIB, 50 * MIB)))
        serrote = [(h * 3600, (200 + (h % 2) * 300 + h) * MIB) for h in range(73)]
        self.assertIs(self.um("memoria", memoria_servidor=serrote), False)
        # só as últimas 72 h contam: o crescimento antigo não dispara
        antigo = reta(3, 100 * MIB, 100 * MIB) + [(3 * DIA + h * 3600, 400 * MIB) for h in range(1, 73)]
        self.assertIs(self.um("memoria", memoria_servidor=antigo), False)

    def test_disco_enchendo(self):
        a = self.um("disco", disco=reta(10, 80 * GB, GB))
        self.assertIn("chega a 90% em cerca de 0 dias", a["medida"])
        a = self.um("disco", disco=reta(10, 20 * GB, GB))
        self.assertIn("em cerca de 60 dias", a["medida"])
        self.assertIs(self.um("disco", disco=reta(10, 10 * GB, 0.5 * GB)), False)   # mais de 90 dias
        self.assertIs(self.um("disco", disco=reta(10, 50 * GB, -GB)), False)
        self.assertIsNone(self.um("disco", disco=reta(6.9, 50 * GB, GB)))
        self.assertIsNone(self.um("disco", disco=reta(10, 50 * GB, GB), disco_total=None))

    def test_todo_achado_tem_os_campos(self):
        a = self.um("sinal", sinal=90.0)
        self.assertEqual(sorted(a), ["impacto", "medida", "nivel", "sugestao", "texto", "titulo"])
        self.assertEqual(a["impacto"], 100)


def cap(**mudar):
    base = {"disco": [], "disco_total": 100 * GB, "disco_usado": 40 * GB, "memoria_pico": [], "memoria_pct": 50.0,
            "rodando": 1, "fila": 0, "telas": 4, "pico": 8, "carga": []}
    base.update(mudar)
    return base


class Capacidade(unittest.TestCase):
    def itens(self, **mudar):
        return {i["id"]: i for i in c.capacidade(cap(**mudar))["itens"]}

    def test_menos_de_sete_dias_esta_coletando(self):
        r = c.capacidade(cap(disco=reta(2, 40 * GB, GB)))
        self.assertEqual(r["dias"], 2)
        self.assertEqual(self.itens(disco=reta(2, 40 * GB, GB))["disco"]["texto"], "Coletando dados · 2 de 7 dias.")
        self.assertIn("Coletando dados", r["resumo"])

    def test_disco_e_memoria_projetados(self):
        i = self.itens(disco=reta(10, 30 * GB, GB), memoria_pico=reta(10, 50, 1))
        self.assertEqual((i["disco"]["valor"], i["disco"]["pct"], i["disco"]["marca"]), ("40,0 de 100,0 GB", 40.0, 90.0))
        self.assertIn("1,0 GB por dia", i["disco"]["texto"])
        self.assertIn("cerca de 50 dias", i["disco"]["texto"])
        self.assertIn("cerca de 30 dias", i["memoria"]["texto"])
        self.assertIn("primeiro limite é a memória", c.capacidade(cap(disco=reta(10, 30 * GB, GB), memoria_pico=reta(10, 50, 1)))["resumo"])

    def test_sem_crescimento(self):
        i = self.itens(disco=reta(10, 50 * GB, -GB))
        self.assertEqual(i["disco"]["texto"], "Sem crescimento nos últimos 10 dias.")
        r = c.capacidade(cap(disco=reta(10, 40 * GB, 0), memoria_pico=reta(10, 40, 0)))
        self.assertEqual(r["resumo"], "No ritmo dos últimos 10 dias, nenhum limite à vista.")

    def test_encaixes_com_os_limites_reais(self):
        i = self.itens(rodando=2, fila=3)["encaixes"]
        self.assertEqual((i["valor"], i["pct"]), ("2 rodando · 3 na fila", 100.0))
        self.assertIn("até 2", i["texto"])
        self.assertIn("6 na fila", i["texto"])

    def test_teto_de_usuarios_so_com_relacao_clara(self):
        sem = self.itens(carga=[(1, 50), (2, 400), (3, 20), (4, 300)])["usuarios"]
        self.assertEqual((sem["valor"], sem["pct"], sem["marca"]), ("4 agora · pico 8 hoje", None, None))
        self.assertIn("Sem base para estimar", sem["texto"])
        com = self.itens(carga=[(n, 20 * n + 60) for n in range(1, 8)])["usuarios"]
        self.assertIn("cerca de 12", com["texto"])
        self.assertAlmostEqual(com["pct"], 100 * 4 / 12, delta=0.1)
        self.assertAlmostEqual(com["marca"], 100 * 8 / 12, delta=0.1)
        caindo = self.itens(carga=[(n, 400 - 20 * n) for n in range(1, 8)])["usuarios"]
        self.assertIn("Sem base", caindo["texto"])

    def test_sem_leitura(self):
        i = self.itens(disco_total=None, disco_usado=None, memoria_pct=None, rodando=None, telas=None, pico=None)
        self.assertEqual(list(i), [])


if __name__ == "__main__":
    unittest.main()

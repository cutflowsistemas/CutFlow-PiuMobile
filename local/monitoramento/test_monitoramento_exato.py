"""Os números e os textos exatos dos cálculos: tabelas, limites dos dois lados e cada frase que vai para a tela. Os testes
dos outros arquivos olham o comportamento; estes travam o que a mutação mostrou que ninguém conferia.
"""

import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import monitoramento_calc as c  # noqa: E402
from test_monitoramento_regras import GB, MIB, dados, reta  # noqa: E402

MIN, HORA, DIA = 60_000, 3_600_000, 86_400_000
T = int(time.mktime((2026, 11, 20, 10, 0, 0, 0, 0, -1)) * 1000)


def local(dia, hora=0, minuto=0, mes=12):
    return int(time.mktime((2026, mes, dia, hora, minuto, 0, 0, 0, -1)) * 1000)


class Tabelas(unittest.TestCase):
    def test_as_sete_regras(self):
        esperado = [
            ("cpu", "Processador acima do limite", "Processador alto", 85, 80, 50, 100, 300, False, "ruim"),
            ("memoria", "Memória acima do limite", "Memória alta", 90, 85, 50, 99, 60, True, "ruim"),
            ("api", "Resposta da API acima do limite", "Resposta lenta", 300, 240, 50, 10000, 60, False, "atencao"),
            ("sinal", "Aparelho perdendo sinal", "Aparelho perdendo batimentos", 2, 1, 1, 50, 60, False, "atencao"),
            ("disco", "Disco acima do limite", "Disco quase cheio", 90, 88, 50, 99, 60, True, "atencao"),
            ("estado_disco", "Disco com aviso de saúde", "Disco com aviso de saúde", None, None, None, None, 0, True, "atencao"),
            ("backup", "Backup falhou ou atrasou", "Backup com problema", None, None, None, None, 0, True, "ruim")]
        self.assertEqual([(r["id"], r["nome"], r["titulo"], r["limite"], r["saida"], r["min"], r["max"], r["duracao_s"],
                           r["som"], r["nivel"]) for r in c.REGRAS], esperado)
        self.assertEqual(set(c.REGRAS[0]), {"id", "nome", "titulo", "limite", "saida", "min", "max", "duracao_s", "som", "nivel"})

    def test_constantes(self):
        self.assertEqual((c.DURACAO_MIN, c.DURACAO_MAX, c.SAIDA_S), (10, 3600, 60))
        self.assertEqual((c.BATIMENTOS_MIN, c.PEDIDOS_MIN, c.BATIMENTO_S, c.BURACO_MS, c.REINICIO_MAX_MS),
                         (20, 20, 5, 150_000, 900_000))
        self.assertEqual(c.LIMITES, {"cpu": 85.0, "memoria": 90.0, "disco": 90.0, "api": 300.0, "sinal": 2.0})
        self.assertEqual(c.PERIODOS, {"15min": (900, 60), "1h": (3600, 60), "24h": (86400, 300), "7d": (604800, 3600)})
        self.assertEqual(c.PERDA_DISCO, {"Healthy": 0.0, "Warning": 5.0, "Unhealthy": 10.0})
        self.assertEqual([(i, d) for i, _, d in c.DETECTORES],
                         [("encaixe", 30), ("gravacoes", 0), ("antivirus", 0), ("sinal", 0), ("memoria", 0), ("disco", 0)])
        self.assertEqual((c.FAIXAS[0], c.FAIXAS[-1], c.ACIMA, c.TETO_MS), (0.5, 120000.0, 120001.0, 120000.0))
        self.assertLess(c.FAIXAS[-2], 120000.0)
        self.assertAlmostEqual(c.FAIXAS[1] / c.FAIXAS[0], 1.15)

    def test_grupos_de_processos_e_nomes(self):
        self.assertEqual(c.GRUPOS, (("servidor", "server.py", ""), ("motor", "Motor de encaixe", "motor (Rust)"),
                                    ("antivirus", "Antivírus", "MsMpEng.exe"), ("dwgconv", "Conversor DWG", "dwgconv.exe"),
                                    ("janela", "Janela do Piu Core", "Electron"), ("outros", "Windows e outros", "sistema")))
        grupos = {"motor.exe": "motor", "motor": "motor", "MsMpEng.exe": "antivirus", "dwgconv.exe": "dwgconv",
                  "dwgconv": "dwgconv", "CutFlow.exe": "janela", "electron.exe": "janela", "x.exe": "outros"}
        for nome, esperado in grupos.items():
            r = c.processos_resumo(None, [{"pid": 7, "nome": nome, "cpu": 0, "memoria": 5, "threads": 2}], 1.0, 4, 99)
            self.assertEqual(next(x["id"] for x in r if x["memoria"] == 5), esperado, nome)

    def test_texto_de_cada_estado_de_um_dia(self):
        self.assertEqual(c.TEXTO_FORA, {"queda": "fora do ar", "reinicio": "reiniciado", "desligado": "desligado de propósito"})
        self.assertEqual(c.PIOR_DIA, ("queda", "lento", "reinicio"))


class Duracoes(unittest.TestCase):
    def test_texto(self):
        for s, texto in ((0, "0 s"), (59, "59 s"), (60, "1 min"), (3599, "59 min"), (3600, "1 h"), (3601, "1 h"),
                         (3660, "1 h 1 min"), (7384, "2 h 3 min"), (86400, "24 h")):
            self.assertEqual(c.duracao_texto(s), texto, s)

    def test_ms_texto(self):
        for ms, texto in ((0.2, "1 ms"), (1.0, "1 ms"), (999.0, "999 ms"), (999.1, "1000 ms"), (1000, "1,0 s"), (1500, "1,5 s"),
                          (1049, "1,0 s"), (119999, "120,0 s"), (120000, "120,0 s"), (120001, "mais de 120 s")):
            self.assertEqual(c.ms_texto(ms), texto, ms)
        self.assertEqual(c.ms_texto(2999), "3,0 s")

    def test_faixas_e_percentis(self):
        self.assertEqual(c.faixa(0.5), 0)
        self.assertEqual(c.faixa(0.51), 1)
        self.assertEqual(len(c.FAIXAS), 90)   # 89 faixas de 15% e o teto
        self.assertEqual(c.percentil({0: 1}, 50), 0.5)
        self.assertEqual(c.percentil({len(c.FAIXAS): 1}, 50), c.ACIMA)
        self.assertEqual(c.percentil({3: 1, 5: 99}, 1), c.FAIXAS[3])
        self.assertEqual(c.percentil({3: 1, 5: 99}, 2), c.FAIXAS[5])
        self.assertEqual(c.percentil({3: 1, 5: 99}, 0), c.FAIXAS[3])   # o menor posto é o primeiro valor
        self.assertEqual(c.percentil({3: 945, 5: 55}, 95), c.FAIXAS[5])
        self.assertEqual(c.percentil({1: 50, 2: 49, 3: 1}, 99), c.FAIXAS[2])
        self.assertEqual(c.percentil({1: 50, 2: 49, 3: 1}, 100), c.FAIXAS[3])
        self.assertEqual(c.percentil_dos([5, 1, 3, 2, 4], 50), 3)
        self.assertEqual(c.percentil_dos([5, 1, 3, 2, 4], 60), 3)
        self.assertEqual(c.percentil_dos([5, 1, 3, 2, 4], 61), 4)
        self.assertEqual(c.percentil_dos(list(range(1, 1001)), 95), 950)
        self.assertEqual(c.percentil_dos(list(range(1, 101)), 95), 95)
        self.assertEqual(c.percentil_dos([7], 0), 7)
        self.assertIsNone(c.percentil_dos([], 95))


class Interrupcoes(unittest.TestCase):
    def reg(self, t, tipo="batimento", vida="a", **mais):
        return dict({"t": t, "tipo": tipo, "vida": vida}, **mais)

    def test_partida_no_mesmo_instante_do_batimento_e_queda_sem_tempo(self):
        r = c.interrupcoes([self.reg(T), self.reg(T, "inicio", "b")])
        self.assertEqual(r, [{"de": T, "ate": T, "tipo": "queda", "suspenso": False}])

    def test_reinicio_e_desligado_com_o_tempo_da_parada(self):
        base = [self.reg(T), self.reg(T + MIN, "parada")]
        self.assertEqual(c.interrupcoes(base + [self.reg(T + MIN + 900_000, "inicio", "b")]),
                         [{"de": T + MIN, "ate": T + MIN + 900_000, "tipo": "reinicio", "suspenso": False}])
        self.assertEqual(c.interrupcoes(base + [self.reg(T + MIN + 900_001, "inicio", "b")]),
                         [{"de": T + MIN, "ate": T + MIN + 900_001, "tipo": "desligado", "suspenso": False}])

    def test_buraco_so_acima_de_150_segundos_e_dormir_e_metade_do_buraco(self):
        for buraco, quantos in ((150_000, 0), (150_001, 1)):
            self.assertEqual(len(c.interrupcoes([self.reg(T), self.reg(T + buraco)])), quantos, buraco)
        gap = 200_000   # dormir mais da metade do buraco: o computador estava suspenso

        def suspenso(antes, depois):
            return c.interrupcoes([self.reg(T, **antes), self.reg(T + gap, **depois)])[0]["suspenso"]
        self.assertTrue(suspenso({"sono": 0}, {"sono": 100_000}))
        self.assertFalse(suspenso({"sono": 0}, {"sono": 99_999}))
        self.assertFalse(suspenso({"sono": 100_000}, {"sono": 100_000}))   # o contador já era grande e não andou
        self.assertTrue(suspenso({}, {"sono": 100_000}))
        self.assertFalse(suspenso({"sono": 1}, {"sono": 100_000}))
        self.assertFalse(suspenso({}, {}))

    def test_parada_de_outra_execucao_nao_vale(self):
        r = c.interrupcoes([self.reg(T), self.reg(T + MIN, "parada", "outra"), self.reg(T + 2 * MIN, "inicio", "b")])
        self.assertEqual([x["tipo"] for x in r], ["queda"])


class Disponibilidade(unittest.TestCase):
    AGORA = local(1, 15)

    def bat(self, t, vida="a", **mais):
        return dict({"t": t, "tipo": "batimento", "vida": vida}, **mais)

    def ini(self, t, vida="b"):
        return {"t": t, "tipo": "inicio", "vida": vida}

    def parada(self, t, vida="a"):
        return {"t": t, "tipo": "parada", "vida": vida}

    def test_os_trinta_dias_comecam_a_meia_noite(self):
        dias = c._dias_atras(self.AGORA, 30)
        self.assertEqual(len(dias), 30)
        self.assertEqual(dias[-1], ("2026-12-01", local(1)))
        self.assertEqual(dias[0], ("2026-11-02", local(2, mes=11)))
        self.assertEqual([d for d, _ in c._dias_atras(local(3, 15), 3)], ["2026-12-01", "2026-12-02", "2026-12-03"])
        self.assertEqual(c._dias_atras(self.AGORA, 1)[0][1], local(1))

    def test_o_dia_comeca_exatamente_na_janela(self):
        inicio = c._dias_atras(self.AGORA, 30)[0][1]
        self.assertEqual(c.disponibilidade([self.bat(inicio)], self.AGORA)["dias"][0]["estado"], "no_ar")
        self.assertEqual(c.disponibilidade([self.bat(inicio - 1)], self.AGORA)["dias"][0]["estado"], "sem_dados")

    def test_interrupcao_que_termina_na_janela_nao_entra_e_a_que_atravessa_sim(self):
        inicio = c._dias_atras(self.AGORA, 30)[0][1]
        r = c.disponibilidade([self.bat(inicio - 2 * HORA), self.ini(inicio)], self.AGORA)
        self.assertEqual((r["dias"][0]["eventos"], r["quedas"], r["incidentes"]), ([], 0, []))
        r = c.disponibilidade([self.bat(inicio - 2 * HORA), self.ini(inicio + HORA)], self.AGORA)
        self.assertEqual((r["dias"][0]["eventos"], r["quedas"], r["quedas_s"]), (["fora do ar 1 h"], 1, 3600))
        self.assertEqual(r["incidentes"][0]["duracao_s"], 3600)

    def test_queda_so_de_hoje_nao_pinta_ontem_e_a_de_agora_conta(self):
        r = c.disponibilidade([self.bat(local(1, 12)), self.ini(local(1, 14))], self.AGORA)
        self.assertEqual([(d["estado"], d["eventos"]) for d in r["dias"][-2:]],
                         [("sem_dados", []), ("queda", ["fora do ar 2 h"])])
        r = c.disponibilidade([self.bat(local(1, 15)), self.ini(local(1, 15))], self.AGORA)
        self.assertEqual((r["dias"][-1]["estado"], r["dias"][-1]["eventos"]), ("queda", ["fora do ar 0 s"]))

    def test_evento_na_virada_do_dia_fica_so_no_dia_dele(self):
        meia_noite = local(1)
        r = c.disponibilidade([self.bat(local(30, 20, mes=11)), self.ini(meia_noite)], self.AGORA)
        self.assertEqual([(d["data"], d["estado"]) for d in r["dias"][-3:]],
                         [("2026-11-29", "sem_dados"), ("2026-11-30", "queda"), ("2026-12-01", "no_ar")])
        r = c.disponibilidade([self.bat(meia_noite), self.ini(meia_noite + HORA)], self.AGORA)
        self.assertEqual([d["estado"] for d in r["dias"][-2:]], ["sem_dados", "queda"])

    def test_percentual_e_media(self):
        p = self.AGORA - 10 * HORA
        regs = [self.bat(p), self.ini(p + HORA), self.parada(p + HORA + 1000, "b"), self.ini(p + 3 * HORA, "c")]
        r = c.disponibilidade(regs, self.AGORA)   # 1 h de queda e quase 2 h desligado de propósito, de 10 h
        self.assertEqual(r["pct"], 87.5)
        self.assertEqual((r["quedas"], r["quedas_s"], r["reinicios"], r["media_volta_s"]), (1, 3600, 0, 3600))

    def test_arredondamento_do_percentual(self):
        p = self.AGORA - 36000 * 1000
        r = c.disponibilidade([self.bat(p), self.ini(p + 1000 * 1000)], self.AGORA)
        self.assertEqual(r["pct"], 97.22)   # 35000 s no ar e 1000 s fora

    def test_periodo_todo_fora_do_ar_e_zero_por_cento(self):
        r = c.disponibilidade([self.bat(self.AGORA - HORA), self.ini(self.AGORA)], self.AGORA)
        self.assertEqual(r["pct"], 0.0)
        self.assertIsNone(c.disponibilidade([], self.AGORA)["pct"])

    def test_so_desligado_de_proposito_nao_e_queda(self):
        regs = [self.bat(self.AGORA - 2 * HORA), self.parada(self.AGORA - 2 * HORA + 1), self.ini(self.AGORA - 1)]
        r = c.disponibilidade(regs, self.AGORA)
        self.assertEqual((r["quedas"], r["reinicios"], r["pct"], r["media_volta_s"]), (0, 0, 100.0, None))

    def test_minutos_lentos_viram_evento_do_dia(self):
        regs = [self.bat(local(1, 8) + i * MIN, lento=True) for i in range(70)]
        r = c.disponibilidade(regs, self.AGORA)
        self.assertEqual(r["dias"][-1]["eventos"][-1], "lento 1 h 10 min")
        self.assertEqual(r["dias"][-1]["estado"], "lento")
        self.assertEqual(r["incidentes"][-1], {"data": "2026-12-01", "tipo": "lento", "duracao_s": 4200,
                                               "texto": "Respostas acima do limite."})

    def test_incidentes_texto_ordem_e_limite_de_seis(self):
        t = local(2, mes=11)
        regs = [self.bat(t)]
        for k in range(8):
            t += 2 * HORA
            regs.append(self.ini(t, "v%d" % k))
        r = c.disponibilidade(regs, self.AGORA)
        self.assertEqual(len(r["incidentes"]), 6)
        self.assertEqual(r["incidentes"][0], {"data": "2026-11-02", "tipo": "queda", "duracao_s": 7200,
                                              "texto": "Parou sem registro de parada."})
        dormiu = c.disponibilidade([self.bat(T), self.bat(T + 200_000, sono=150_000)], T + 400_000)
        self.assertEqual(dormiu["incidentes"][0]["texto"], "Computador suspenso.")
        reinicio = [self.bat(local(1, 8)), self.parada(local(1, 8) + 1), self.ini(local(1, 8) + 300_000)]
        r = c.disponibilidade(reinicio, self.AGORA)
        self.assertEqual(r["incidentes"], [{"data": "2026-12-01", "tipo": "reinicio", "duracao_s": 299, "texto": "Reiniciado."}])
        self.assertEqual(r["dias"][-1]["eventos"], ["reiniciado 4 min"])

    def test_dia_desligado_de_proposito(self):
        regs = [self.bat(local(26, 8, mes=11)), self.parada(local(26, 9, mes=11)), self.ini(local(28, 9, mes=11), "b")]
        r = c.disponibilidade(regs, self.AGORA)
        estados = {d["data"]: (d["estado"], d["eventos"]) for d in r["dias"]}
        self.assertEqual(estados["2026-11-27"], ("desligado", ["desligado de propósito 48 h"]))
        self.assertEqual(estados["2026-11-26"][0], "no_ar")
        self.assertEqual(estados["2026-11-28"][0], "no_ar")


class Alertas(unittest.TestCase):
    def test_estado_inicial(self):
        self.assertEqual(c.estado_alerta(), {"ativo": False, "desde": None, "acima": None, "abaixo": None, "sem_leitura": False})

    def test_sem_leitura_marca_e_a_primeira_leitura_desmarca(self):
        e, ev = c.passo_alerta(c.estado_alerta(), None, 10, 85, 80, 300)
        self.assertEqual((e["sem_leitura"], ev), (True, None))
        e, _ = c.passo_alerta(e, 10, 11, 85, 80, 300)
        self.assertIs(e["sem_leitura"], False)

    def test_saida_acompanha_o_limite(self):
        self.assertEqual(c.saida_do_limite(c.REGRAS[0], None), 0.5)
        self.assertAlmostEqual(c.saida_do_limite(c.REGRAS[0], 70), 70 * 80 / 85)
        self.assertEqual(c.saida_do_limite(c.REGRAS[1], 90), 85)

    def test_texto_de_cada_regra(self):
        casos = (("cpu", 90.4, 85, 300, "90% na média do último minuto · regra: acima de 85% por 5 min"),
                 ("cpu", 90.5, 85.5, 10, "91% na média do último minuto · regra: acima de 85,5% por 10 s"),
                 ("memoria", 95.6, 90, 60, "96% agora · regra: acima de 90% por 1 min"),
                 ("api", 412.2, 300, 10, "p95 413 ms · regra: acima de 300 ms por 10 s"),
                 ("disco", 91.2, 90, 3600, "91% cheio · regra: acima de 90% por 1 h"),
                 ("sinal", 3.14, 2, 60, "perda de 3,1% (pode ser aba escondida) · regra: acima de 2% por 1 min"),
                 ("cpu", None, 85, 300, "sem leitura · regra: acima de 85% por 5 min"),
                 ("api", None, 1500, 90, "sem leitura · regra: acima de 1,5 s por 1 min"),
                 ("estado_disco", 1, None, 0, "O Windows avisa um disco com problema."),
                 ("backup", 1, None, 0, "O backup automático falhou ou está atrasado."))
        for ident, valor, limite, dur, texto in casos:
            self.assertEqual(c.texto_alerta(ident, valor, limite, dur), texto)


class Gargalos(unittest.TestCase):
    def um(self, ident, **mudar):
        return c.detectar(dados(**mudar))[ident]

    def test_cada_achado_com_todos_os_textos(self):
        self.assertEqual(self.um("encaixe", motor_rodando=True, cpu=85.0, p95_com=(155.0, 20), p95_sem=(100.0, 20)), {
            "titulo": "Encaixe ocupa quase todo o processador", "medida": "processador em 85%",
            "texto": "Com o encaixe rodando, a API responde 1,6× mais devagar (p95 155 ms contra 100 ms sem encaixe).",
            "sugestao": "Pode ajudar encaixar com menos núcleos ou fora do horário de pico.", "nivel": "ruim", "impacto": 55})
        self.assertEqual(self.um("gravacoes", store_juntos=3, store_p95=450.0), {
            "titulo": "Gravações ao mesmo tempo", "medida": "p95 450 ms",
            "texto": "Houve 3 gravações dos dados ao mesmo tempo e a gravação passou do limite nos últimos 5 minutos.",
            "sugestao": "Pode ajudar espalhar as gravações grandes ao longo do dia.", "nivel": "atencao", "impacto": 50})
        self.assertEqual(self.um("antivirus", antivirus=(7, 10)), {
            "titulo": "Antivírus junto com gravação lenta", "medida": "7 dos últimos 10 min",
            "texto": "O uso alto do antivírus coincidiu com gravações acima do limite. Não prova que um provoca o outro.",
            "sugestao": "Vale conferir com quem cuida do computador os horários das verificações.", "nivel": "atencao",
            "impacto": 70})
        self.assertEqual(self.um("sinal", sinal=3.0), {
            "titulo": "Aparelho perdendo batimentos", "medida": "perda de 3,0% em 5 min",
            "texto": "Pode ser rede fraca no local ou aba escondida: o servidor não distingue.",
            "sugestao": "Pode ajudar conferir o sinal onde o aparelho fica.", "nivel": "atencao", "impacto": 50})
        self.assertEqual(self.um("memoria", memoria_servidor=reta(4, 200 * MIB, 60 * MIB)), {
            "titulo": "Memória do servidor crescendo", "medida": "+60 MB por dia",
            "texto": "A memória usada pelo server.py sobe de forma contínua há 72 horas.",
            "sugestao": "Reiniciar o Piu Core libera a memória; vale acompanhar até achar a causa.", "nivel": "atencao",
            "impacto": 60})
        self.assertEqual(self.um("disco", disco=reta(10, 35 * GB, GB)), {
            "titulo": "Disco enchendo", "medida": "chega a 90% em cerca de 45 dias",
            "texto": "No ritmo dos últimos 10 dias o disco está ficando cheio.",
            "sugestao": "Pode ajudar mover cópias antigas para outro disco.", "nivel": "atencao", "impacto": 50})

    def test_impacto_pequeno_nao_vira_um_ponto(self):
        self.assertEqual(self.um("sinal", sinal=2.004)["impacto"], 0)
        self.assertEqual(self.um("sinal", sinal=2.1)["impacto"], 5)

    def test_memoria_do_servidor_janela_de_tres_dias_e_minimo(self):
        achado = self.um("memoria", memoria_servidor=reta(2, 200 * MIB, 60 * MIB))
        self.assertIn("há 48 horas", achado["texto"])   # exatamente dois dias já basta
        self.assertIn("há 60 horas", self.um("memoria", memoria_servidor=reta(2.5, 200 * MIB, 60 * MIB))["texto"])
        self.assertIsNone(self.um("memoria", memoria_servidor=reta(1.99, 200 * MIB, 60 * MIB)))
        self.assertIn("há 72 horas", self.um("memoria", memoria_servidor=reta(9, 200 * MIB, 60 * MIB))["texto"])

    def test_disco_dias_de_dados_e_horizonte(self):
        self.assertIsInstance(self.um("disco", disco=reta(7, 30 * GB, GB)), dict)
        self.assertIsNone(self.um("disco", disco=reta(6.99, 30 * GB, GB)))
        self.assertIs(self.um("disco", disco=reta(10, 39.75 * GB, 0.5 * GB)), False)   # 90,5 dias
        achado = self.um("disco", disco=reta(10, 40.25 * GB, 0.5 * GB))                  # 89,5 dias
        self.assertEqual(achado["medida"], "chega a 90% em cerca de 90 dias")


def cap(**mudar):
    base = {"disco": [], "disco_total": 100 * GB, "disco_usado": 40 * GB, "memoria_pico": [], "memoria_pct": 50.0,
            "rodando": 1, "fila": 0, "telas": 4, "pico": 8, "carga": []}
    base.update(mudar)
    return base


class Capacidade(unittest.TestCase):
    def itens(self, **mudar):
        return {i["id"]: i for i in c.capacidade(cap(**mudar))["itens"]}

    def test_resposta_completa_com_projecao(self):
        r = c.capacidade(cap(disco=reta(10, 30 * GB, GB), memoria_pico=reta(10, 50, 1)))
        self.assertEqual(r, {"dias": 10, "resumo": "No ritmo atual, o primeiro limite é a memória, em cerca de 30 dias.", "itens": [
            {"id": "disco", "nome": "Disco", "pct": 40.0, "marca": 90.0, "valor": "40,0 de 100,0 GB",
             "texto": "Cresce 1,0 GB por dia (últimos 10 dias). Chega em 90% em cerca de 50 dias."},
            {"id": "memoria", "nome": "Memória no horário de pico", "pct": 60.0, "marca": 50.0, "valor": "pico 60% · agora 50%",
             "texto": "O pico sobe 1,0 ponto por dia (últimos 10 dias). Chega em 90% em cerca de 30 dias."},
            {"id": "encaixes", "nome": "Encaixes ao mesmo tempo", "pct": 50.0, "marca": None, "valor": "1 rodando · 0 na fila",
             "texto": "O Piu Core roda até 2 encaixes ao mesmo tempo e guarda 6 na fila."},
            {"id": "usuarios", "nome": "Telas ao mesmo tempo", "pct": None, "marca": None, "valor": "4 agora · pico 8 hoje",
             "texto": "Sem base para estimar o teto."}]})

    def test_uma_casa_decimal_nos_percentuais(self):
        i = self.itens(disco_usado=100 * GB / 3, memoria_pct=61.234)
        self.assertEqual((i["disco"]["pct"], i["disco"]["valor"]), (33.3, "33,3 de 100,0 GB"))
        self.assertEqual((i["memoria"]["pct"], i["memoria"]["marca"], i["memoria"]["valor"]), (61.2, 61.2, "pico 61% · agora 61%"))

    def test_pico_de_memoria_so_olha_as_ultimas_24_leituras(self):
        pontos = [(h * 3600, 10.0) for h in range(100)]
        for onde in (30, 75):   # fora das 24 últimas, perto do começo e na borda
            alto = list(pontos)
            alto[onde] = (alto[onde][0], 99.0)
            self.assertEqual(self.itens(memoria_pico=alto)["memoria"]["pct"], 50.0, onde)
        alto = list(pontos)
        alto[76] = (alto[76][0], 99.0)   # a primeira das 24
        self.assertEqual(self.itens(memoria_pico=alto)["memoria"]["pct"], 99.0)

    def test_encaixes_tetos(self):
        self.assertEqual(self.itens(rodando=0)["encaixes"]["pct"], 0.0)
        self.assertEqual(self.itens(rodando=1)["encaixes"]["pct"], 50.0)
        self.assertEqual(self.itens(rodando=3)["encaixes"]["pct"], 100.0)

    def test_telas_pico_zero_e_teto(self):
        self.assertEqual(self.itens(pico=None)["usuarios"]["valor"], "4 agora · pico 0 hoje")
        reta5 = [(n, 20 * n + 60) for n in range(1, 6)]
        com = self.itens(carga=reta5, telas=4, pico=None)["usuarios"]
        self.assertEqual((com["pct"], com["marca"]), (33.3, 0.0))
        self.assertEqual(com["texto"], "Pela relação medida, a resposta passa de 300 ms com cerca de 12 telas.")
        self.assertEqual(self.itens(carga=reta5, telas=20, pico=30)["usuarios"]["pct"], 100.0)
        self.assertEqual(self.itens(carga=reta5, telas=20, pico=30)["usuarios"]["marca"], 100.0)
        self.assertIn("Sem base", self.itens(carga=reta5[:4])["usuarios"]["texto"])
        lenta = [(n, 100 + 0.5 * n) for n in range(1, 6)]   # sobe menos de 1 por tela
        self.assertIn("cerca de 400 telas", self.itens(carga=lenta)["usuarios"]["texto"])
        quase = [(n, 200 + 100 * n) for n in range(1, 6)]   # o teto calculado seria de 1 tela
        self.assertEqual(self.itens(carga=quase, telas=1)["usuarios"]["pct"], 100.0)
        self.assertEqual(self.itens(carga=quase, telas=1)["usuarios"]["texto"],
                         "Pela relação medida, a resposta passa de 300 ms com cerca de 1 telas.")

    def test_resumos(self):
        self.assertEqual(c.capacidade(cap(disco_total=None, disco_usado=None, memoria_pct=None, rodando=None, telas=None))["resumo"], "")
        self.assertEqual(c.capacidade(cap(disco=reta(2.5, 40 * GB, GB)))["resumo"], "Coletando dados · 2 de 7 dias.")
        sete = c.capacidade(cap(disco=reta(7, 30 * GB, GB)))
        self.assertEqual(sete["resumo"], "No ritmo atual, o primeiro limite é o disco, em cerca de 53 dias.")
        self.assertEqual(self.itens(disco=reta(6.99, 30 * GB, GB))["disco"]["texto"], "Coletando dados · 6 de 7 dias.")
        self.assertTrue(self.itens(disco=reta(7, 30 * GB, GB))["disco"]["texto"].startswith("Cresce 1,0 GB por dia (últimos 7 dias)."))

    def test_usado_sem_total_nao_vira_item(self):
        self.assertNotIn("disco", self.itens(disco_total=None))
        self.assertNotIn("disco", self.itens(disco_total=0))
        self.assertNotIn("disco", self.itens(disco_usado=None))


class Processos(unittest.TestCase):
    def pid(self, cpu, threads=2):
        return [{"pid": 10, "nome": "python.exe", "cpu": cpu, "memoria": 5, "threads": threads}]

    def cpu(self, antes, agora, dt, threads=4):
        return c.processos_resumo(self.pid(antes), self.pid(agora), dt, threads, 10)[0]["cpu"]

    def test_intervalo_confiavel_de_0_2_a_10_segundos(self):
        for dt, ok in ((0.19, False), (0.2, True), (10.0, True), (10.01, False)):
            self.assertEqual(self.cpu(0, 2_000_000, dt) is not None, ok, dt)

    def test_cpu_da_maquina_com_uma_casa(self):
        self.assertEqual(self.cpu(0, 20_000_000, 1.0), 50.0)
        self.assertEqual(self.cpu(0, 1_234_567, 1.0), 3.1)
        self.assertEqual(self.cpu(5, 20_000_005, 2.0, threads=2), 50.0)

    def test_contador_que_voltou_nao_e_cpu_negativa(self):
        self.assertEqual(self.cpu(100, 50, 1.0), 0.0)

    def test_primeira_leitura_sem_cpu_nem_estimativa(self):
        r = c.processos_resumo(None, self.pid(99), 1.0, 4, 10)[0]
        self.assertEqual((r["cpu"], r["memoria"], r["threads"], r["exe"]), (None, 5, 2, "python.exe"))


class Rotas(unittest.TestCase):
    def test_toda_rota_fixa_se_reconhece(self):
        for caminho in sorted(c._FIXAS):
            self.assertEqual(c.rota(caminho, 200), caminho)
            self.assertEqual(c.rota(caminho, 404), caminho)
        self.assertEqual(c.rota("/api/nao-existe", 200), "outras")
        self.assertEqual(c.rota("/api/project/abc/delete", 200), "/api/project/:id/delete")

    def test_rotas_longas_nao_entram_na_api(self):
        for nome in sorted(c._LONGAS):
            self.assertFalse(c.conta_na_api(nome), nome)
        self.assertFalse(c.conta_na_api("/api/backup/agora"))
        self.assertTrue(c.conta_na_api("/api/store"))
        self.assertFalse(c.conta_na_api("/index.html"))


class Taxas(unittest.TestCase):
    def test_processador_com_um_so_ponto_de_tempo(self):
        self.assertEqual(c.cpu_pct((0, 0), (0, 1)), 100.0)
        self.assertIsNone(c.cpu_pct((0, 0), (0, 0)))
        self.assertEqual(c.cpu_pct((0, 0), (5, 10)), 50.0)

    def test_placa_zerada_fica_fora_e_as_outras_somam(self):
        antes = {"x%d" % i: (100, 100) for i in range(30)}
        agora = {k: (50, 50) for k in antes}   # todas voltaram atrás
        agora["boa"] = (300, 500)
        antes["boa"] = (100, 100)
        self.assertEqual(c.taxa_rede(antes, agora, 2.0), {"in": 100.0, "out": 200.0})
        self.assertEqual(c.taxa_rede({"a": (1, 1)}, {"a": (3, 5)}, 1.0), {"in": 2.0, "out": 4.0})
        self.assertIsNone(c.taxa_rede({"a": (5, 5)}, {"a": (1, 1)}, 1.0))


class SaudeExata(unittest.TestCase):
    def test_sem_nenhuma_leitura(self):
        s = c.saude({})
        self.assertEqual((s["nota"], s["avaliado"], s["titulo"], s["texto"], s["perdas"]),
                         (None, 0, "Coletando dados.", "Faltam leituras para dar a nota.", []))
        self.assertEqual(s["fora"], [
            {"id": "cpu", "nome": "processador", "motivo": "Ainda não há leituras suficientes do processador."},
            {"id": "memoria", "nome": "memória", "motivo": "Memória sem leitura."},
            {"id": "api", "nome": "tempo de resposta", "motivo": "Menos de 20 pedidos nos últimos 5 minutos."},
            {"id": "disco", "nome": "espaço em disco", "motivo": "Espaço em disco sem leitura."},
            {"id": "backup", "nome": "backup", "motivo": "Backup sem leitura."},
            {"id": "estado_disco", "nome": "estado dos discos", "motivo": "O sistema não informou o estado dos discos."},
            {"id": "sinal", "nome": "sinal dos aparelhos",
             "motivo": "Nenhum aparelho com batimentos suficientes nos últimos 5 minutos."}])
        self.assertEqual(c.saude({"backup": "desligado"})["fora"][4]["motivo"], "O backup automático está desligado.")

    def cheio(self, **mudar):
        base = {"cpu": 100.0, "memoria": 100.0, "api": 3000.0, "disco": {"nome": "C:", "pct": 100.0}, "backup": "ok",
                "estado_disco": "Healthy", "sinal": 0.0}
        base.update(mudar)
        return c.saude(base)

    def test_a_frase_de_cada_perda(self):
        s = self.cheio(sinal=50.0, estado_disco="Warning", backup="falhou")
        frases = {p["id"]: p["texto"] for p in s["perdas"]}
        self.assertEqual(frases, {
            "cpu": "Processador em 100% na média do último minuto (limite 85%).",
            "memoria": "Memória em 100% agora (limite 90%).",
            "api": "Resposta da API em até 3,0 s nos últimos 5 minutos (limite 300 ms).",
            "disco": "Disco C: 100% cheio (limite 90%).",
            "backup": "O último backup automático falhou.",
            "estado_disco": "O Windows informa um disco com aviso de saúde.",
            "sinal": "Um aparelho perdeu 50,0% dos batimentos em 5 minutos (limite 2%); pode ser aba escondida."})
        self.assertEqual(self.cheio(backup="atrasado")["perdas"][-1]["texto"], "O backup automático está atrasado.")
        self.assertEqual(sorted(p["pontos"] for p in s["perdas"]), [5.0, 5.0, 10.0, 15.0, 20.0, 20.0, 20.0])

    def test_texto_com_as_tres_maiores_perdas(self):
        s = self.cheio()
        self.assertEqual(s["texto"], "Processador em 100% na média do último minuto (limite 85%). Memória em 100% agora "
                                     "(limite 90%). Resposta da API em até 3,0 s nos últimos 5 minutos (limite 300 ms).")
        self.assertEqual(self.cheio(cpu=0.0, memoria=0.0, api=0.0, disco={"nome": "C:", "pct": 0.0})["texto"],
                         "Nenhuma das medidas avaliadas passou de 80% do limite.")

    def test_pontos_com_uma_casa_e_perda_pequena_aparece(self):
        def so_cpu(v):
            return c.saude({"cpu": v, "memoria": 0.0, "disco": {"nome": "C:", "pct": 0.0}, "backup": "ok"})["perdas"]
        self.assertEqual(so_cpu(80.0)[0]["pontos"], 14.1)
        self.assertEqual([p["pontos"] for p in so_cpu(68.425)], [0.5])
        self.assertEqual(so_cpu(68.0), [])

    def test_nota_a_partir_de_50_pontos_avaliados(self):
        com50 = c.saude({"cpu": 0.0, "memoria": 0.0, "backup": "ok"})
        self.assertEqual((com50["avaliado"], com50["nota"]), (50, 100))
        com45 = c.saude({"cpu": 0.0, "memoria": 0.0, "sinal": 0.0})
        self.assertEqual((com45["avaliado"], com45["nota"]), (45, None))
        self.assertEqual(c.nota(10.0, 50), 80)

    def test_os_quatro_titulos(self):
        self.assertEqual(c.titulo(None, []), "Coletando dados.")
        self.assertEqual(c.titulo(100, []), "Estável. Tudo respondendo.")
        self.assertEqual(c.titulo(85, [{"nome": "memória"}]), "Estável. Atenção a: memória.")
        self.assertEqual(c.titulo(84, []), "Estável, com ponto de atenção.")
        self.assertEqual(c.titulo(70, []), "Estável, com ponto de atenção.")
        self.assertEqual(c.titulo(69, []), "Sobrecarregado agora.")


class PecasExatas(unittest.TestCase):
    def test_sem_nenhuma_fonte(self):
        self.assertEqual(c.pecas(None, None, None), [
            {"id": "servidor", "nome": "server.py", "valor": "no ar", "nivel": "ok"},
            {"id": "motor", "nome": "motor", "valor": "—", "nivel": "neutro"},
            {"id": "store", "nome": "store", "valor": "—", "nivel": "neutro"},
            {"id": "dwgconv", "nome": "dwgconv", "valor": "—", "nivel": "neutro"},
            {"id": "backup", "nome": "backup", "valor": "—", "nivel": "neutro"}])

    def peca(self, ident, *args, **kw):
        return next(p for p in c.pecas(*args, **kw) if p["id"] == ident)

    def test_motor(self):
        for motor, esperado in (({"rodando": [1], "disponivel": True}, ("ocupado", "atencao")),
                                ({"rodando": [], "disponivel": True}, ("livre", "ok")),
                                ({"rodando": [], "disponivel": False}, ("não encontrado", "ruim")),
                                ({"rodando": [], "disponivel": None}, ("—", "neutro"))):
            p = self.peca("motor", motor, None, None)
            self.assertEqual((p["valor"], p["nivel"], p["nome"]), esperado + ("motor",))

    def test_dwgconv_e_backup(self):
        self.assertEqual([self.peca("dwgconv", None, v, None)["valor"] for v in (True, False)], ["pronto", "ausente"])
        self.assertEqual([self.peca("dwgconv", None, v, None)["nivel"] for v in (True, False)], ["ok", "atencao"])
        for estado, nivel in (("ok", "ok"), ("falhou", "ruim"), ("atrasado", "atencao"), ("desligado", "neutro")):
            p = self.peca("backup", None, None, estado)
            self.assertEqual((p["valor"], p["nivel"]), (estado, nivel))

    def test_tempos_contra_o_limite(self):
        self.assertEqual(self.peca("servidor", None, None, None, 300.0)["nivel"], "ok")
        self.assertEqual(self.peca("servidor", None, None, None, 301.0)["valor"], "p95 301 ms")
        self.assertEqual(self.peca("servidor", None, None, None, 301.0)["nivel"], "atencao")
        self.assertEqual(self.peca("store", None, None, None, None, 400.0, 500.0)["nivel"], "ok")
        self.assertEqual(self.peca("store", None, None, None, None, 600.0, 500.0)["valor"], "p95 600 ms")
        self.assertEqual(self.peca("store", None, None, None, None, 600.0, 500.0)["nivel"], "atencao")


def registro(t, n=60, cpu=(10.0, 20.0), rotas=None, **mais):
    base = {"t": t, "vida": "a", "n": n, "cpu": list(cpu), "mem": [50.0, 60.0], "rede_in": None, "rede_out": None,
            "disco_le": None, "disco_grava": None, "telas": 2, "req": 0, "erros": 0, "rotas": rotas or {}, "api": [0.0, 0],
            "srv": None, "disco": None, "av": None, "store_lento": False}
    base.update(mais)
    return base


class HistoricoExato(unittest.TestCase):
    AGORA = 10_000_000_000

    def test_tabela_de_rotas_do_periodo(self):
        rotas = {"GET /api/store": [{5: 15, 6: 5}, 20, 1], "POST /api/store": [{3: 20}, 20, 0], "GET /api/eu": [{3: 19}, 19, 0],
                 "GET /index.html": [{3: 99}, 99, 0]}
        h = c.historico("1h", [registro(self.AGORA - 60_000, rotas=rotas)], self.AGORA)
        self.assertEqual(h["rotas"], [
            {"metodo": "GET", "rota": "/api/store", "n": 20, "erros": 1, "por_min": 20.0, "p95": c.FAIXAS[6]},
            {"metodo": "POST", "rota": "/api/store", "n": 20, "erros": 0, "por_min": 20.0, "p95": c.FAIXAS[3]},
            {"metodo": "GET", "rota": "/api/eu", "n": 19, "erros": 0, "por_min": 19.0, "p95": None}])

    def test_por_minuto_com_uma_casa(self):
        h = c.historico("1h", [registro(self.AGORA - 60_000, n=180, rotas={"GET /api/eu": [{3: 7}, 7, 0]})], self.AGORA)
        self.assertEqual(h["rotas"][0]["por_min"], 2.3)

    def test_empates_e_dez_linhas(self):
        rotas = {"GET /api/r%02d" % i: [{3: 20}, 20, 0] for i in range(12)}
        rotas["GET /api/mais"] = [{3: 30}, 30, 0]
        h = c.historico("1h", [registro(self.AGORA - 60_000, rotas=rotas)], self.AGORA)
        nomes = [x["rota"] for x in h["rotas"]]
        self.assertEqual(len(nomes), 10)
        self.assertEqual(nomes[:3], ["/api/mais", "/api/r00", "/api/r01"])   # mais pedidos primeiro, depois pelo nome

    def test_mais_lenta_primeiro_e_sem_percentil_por_ultimo(self):
        rotas = {"GET /api/rapida": [{3: 25}, 25, 0], "GET /api/lenta": [{9: 25}, 25, 0], "GET /api/pouca": [{20: 2}, 2, 0]}
        h = c.historico("1h", [registro(self.AGORA - 60_000, rotas=rotas)], self.AGORA)
        self.assertEqual([x["rota"] for x in h["rotas"]], ["/api/lenta", "/api/rapida", "/api/pouca"])

    def test_ponto_com_vinte_pedidos_ja_tem_percentis(self):
        p = c.ponto(registro(5, rotas={"GET /api/eu": [{3: 20}, 20, 0]}))
        self.assertEqual((p["p50"], p["p95"], p["p99"], p["telas"], p["n"], p["erros"]), (c.FAIXAS[3],) * 3 + (2, 0, 0))
        self.assertEqual(c.ponto(registro(5, req=7, erros=2, telas=None))["n"], 7)
        sem = dict(registro(5))
        del sem["req"], sem["erros"], sem["telas"]
        self.assertEqual((c.ponto(sem)["n"], c.ponto(sem)["erros"], c.ponto(sem)["telas"]), (0, 0, None))

    def test_ponto_de_um_minuto_fica_onde_ele_foi_gravado(self):
        h = c.historico("1h", [registro(self.AGORA - 90_000)], self.AGORA)
        self.assertEqual([p["t"] for p in h["pontos"]], [self.AGORA - 90_000])

    def test_periodo_inclui_os_dois_extremos(self):
        de = self.AGORA - 3_600_000
        regs = [registro(de - 1), registro(de), registro(self.AGORA), registro(self.AGORA + 1)]
        self.assertEqual([p["t"] for p in c.historico("1h", regs, self.AGORA)["pontos"]], [de, self.AGORA])

    def test_lacuna_so_acima_de_um_passo_e_meio(self):
        a = self.AGORA - 3_000_000
        for depois, lacunas in ((90_000, []), (90_001, [[a + 60_000, a + 60_000 + 90_001]])):
            regs = [registro(a), registro(a + 60_000 + depois), registro(self.AGORA - 60_000)]
            h = c.historico("1h", regs, self.AGORA)
            self.assertEqual([x for x in h["lacunas"] if x[0] == a + 60_000], lacunas, depois)

    def test_lacuna_do_comeco_e_do_fim(self):
        de = self.AGORA - 3_600_000
        fim_exato = self.AGORA - 150_000   # o ponto acaba 90 s antes de agora: um passo e meio, sem lacuna
        self.assertEqual(c.historico("1h", [registro(fim_exato)], self.AGORA)["lacunas"], [[de, fim_exato]])
        um_a_mais = self.AGORA - 150_001
        self.assertEqual(c.historico("1h", [registro(um_a_mais)], self.AGORA)["lacunas"],
                         [[de, um_a_mais], [um_a_mais + 60_000, self.AGORA]])
        meio = self.AGORA - 1_800_000
        sem = c.historico("1h", [registro(de + 90_000), registro(meio)], self.AGORA)["lacunas"]
        self.assertNotIn(de, [x[0] for x in sem])
        com = c.historico("1h", [registro(de + 90_001), registro(meio)], self.AGORA)["lacunas"]
        self.assertEqual(com[0], [de, de + 90_001])

    def test_media_e_pico_do_processador_com_uma_casa(self):
        regs = [registro(self.AGORA - 120_000, cpu=(33.333, 12.345)), registro(self.AGORA - 60_000, cpu=(33.333, 12.345))]
        self.assertEqual(c.historico("1h", regs, self.AGORA)["nucleo"], {"pico": 12.345, "media": 33.3})


class Agregados(unittest.TestCase):
    def amostra(self, cpu, **mais):
        base = {"cpu": cpu, "mem": {"usada": 40, "total": 100}, "rede": {"in": 1.0, "out": 2.0}, "disco": {"le": 3.0, "grava": 4.0},
                "telas": 1}
        base.update(mais)
        return base

    def test_uma_casa_na_media_e_no_pico(self):
        r = c.agregar_amostras([self.amostra(10.0), self.amostra(10.0), self.amostra(13.0 + 0.345)])
        self.assertEqual(r["cpu"], [11.1, 13.3])

    def test_juntar_com_peso_zero_e_sem_contadores(self):
        r = c.juntar([registro(1, n=0, cpu=(5.0, 7.0))], 9)
        self.assertEqual((r["cpu"], r["vida"], r["req"], r["erros"]), ([0.0, 7.0], "a", 0, 0))
        sem = dict(registro(1))
        del sem["req"], sem["erros"]
        self.assertEqual((c.juntar([sem], 9)["req"], c.juntar([sem], 9)["erros"]), (0, 0))
        r = c.juntar([registro(1, cpu=(1.0, 1.0)), registro(2, cpu=(0.0, 0.0), vida="b"), registro(3, cpu=(0.0, 0.0), vida="b")], 9)
        self.assertEqual((r["cpu"], r["vida"]), ([0.3, 1.0], "b"))

    def test_erros_da_mesma_rota_somam(self):
        a = registro(1, rotas={"GET /api/eu": [{3: 1}, 1, 1]})
        b = registro(2, rotas={"GET /api/eu": [{3: 1}, 1, 2]})
        self.assertEqual(c.juntar([a, b], 9)["rotas"]["GET /api/eu"], [{3: 2}, 2, 3])


class ProdutoTexto(unittest.TestCase):
    def test_nome_de_cada_peca(self):
        pecas = {p["id"]: p["nome"] for p in c.pecas({"rodando": [], "disponivel": True}, True, "ok", 10.0, 10.0)}
        self.assertEqual(pecas, {"servidor": "server.py", "motor": "motor", "store": "store", "dwgconv": "dwgconv", "backup": "backup"})
        self.assertEqual({p["id"]: p["nome"] for p in c.pecas(None, False, "falhou", 10.0, 10.0)}["dwgconv"], "dwgconv")

    def test_lista_das_rotas_conhecidas(self):
        self.assertEqual(sorted(c._FIXAS), sorted([
            "/", "/index.html", "/app.js", "/geomopt.js", "/geomopt.worker.js", "/api/eu", "/api/modules", "/api/presence",
            "/api/login", "/api/logout", "/api/store", "/api/history", "/api/rede", "/api/usuarios", "/api/usuarios/criar",
            "/api/usuarios/editar", "/api/usuarios/excluir", "/api/backup", "/api/backup/config", "/api/backup/agora",
            "/api/backup/restaurar", "/api/modulos", "/api/modulos/instalar", "/api/modulos/remover", "/api/licenca",
            "/api/dwg", "/api/cdr", "/api/eps", "/api/dxf-dwg", "/api/nest/start"]))
        self.assertEqual(sorted(c._LONGAS), ["/api/cdr", "/api/dwg", "/api/dxf-dwg", "/api/eps", "/api/login", "/api/nest/start"])


class CapacidadeMais(unittest.TestCase):
    def test_sem_nenhum_dado_nao_ha_dias_coletados(self):
        r = c.capacidade(cap(disco=[], memoria_pico=[]))
        self.assertEqual((r["dias"], r["resumo"]), (0, "Coletando dados · 0 de 7 dias."))

    def test_projecao_do_disco_com_um_ponto_por_dia(self):
        achado = c.detectar(dados(disco=reta(10, 35 * GB, GB, passo_h=24)))["disco"]
        self.assertEqual(achado["medida"], "chega a 90% em cerca de 45 dias")

    def test_marca_do_pico_com_uma_casa(self):
        carga = [(n, 20 * n + 60) for n in range(1, 6)]
        item = {i["id"]: i for i in c.capacidade(cap(carga=carga, telas=4, pico=7))["itens"]}["usuarios"]
        self.assertEqual((item["pct"], item["marca"]), (33.3, 58.3))


class DiaSemParada(unittest.TestCase):
    def test_parada_sozinha_num_dia_nao_o_faz_estar_no_ar(self):
        agora = local(1, 15)
        regs = [{"t": local(30, 23, 59, 11), "tipo": "batimento", "vida": "a"},
                {"t": local(1, 0, 0), "tipo": "parada", "vida": "a"}]
        r = c.disponibilidade(regs, agora)
        self.assertNotEqual(r["dias"][-1]["estado"], "no_ar")


if __name__ == "__main__":
    unittest.main()

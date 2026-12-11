"""O medidor nos limites de tempo e de tamanho, com o relógio na mão: cada janela dos dois lados e cada texto que vai para
a tela. Os testes do outro arquivo olham o comportamento; estes travam o que a mutação mostrou solto.
"""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import monitoramento_calc as calc  # noqa: E402
import monitoramento_gancho as g  # noqa: E402
from test_monitoramento_gancho import TAB, WIN, Base, em  # noqa: E402

OUTRA = "Mozilla/5.0 (Macintosh; Intel Mac OS X)"


class Constantes(unittest.TestCase):
    def test_janelas_e_tetos(self):
        self.assertEqual((g.JANELA_ROTAS_MIN, g.JANELA_ERROS_MIN, g.JANELA_SAUDE_MIN, g.MAX_ROTAS, g.ROTAS_NA_TELA, g.MAX_TELAS),
                         (15, 60, 5, 60, 10, 500))
        self.assertEqual((g.ATIVA_S, g.SOME_S, g.SEM_SINAL_S, g.OCIOSO_S, g.SINAL_JANELA_S, g.EXTRA_S, g.LENTO_CADA_S,
                          g.CALOR_DIAS, g.CALOR_MIN), (60, 600, 10, 600, 300, 4, 10, 7, 5))
        self.assertEqual(g.DIAS, ("seg", "ter", "qua", "qui", "sex", "sáb", "dom"))
        self.assertEqual(g.ETAPAS, (("store", "gravação dos dados", "/api/store"), ("eps", "conferência EPS", "/api/eps"),
                                    ("dwg", "conversor DWG", "/api/dwg")))
        self.assertEqual(g.ACESSOS, {200: ("entradas", "entrada", "Entrada de %s"), 401: ("erradas", "errada", "Senha errada de %s"),
                                     429: ("bloqueadas", "bloqueada", "Acesso bloqueado: %s")})

    def test_estado_de_partida(self):
        m = g.Medidor(relogio=lambda: 1.0, hora=lambda: em("2026-12-01 08:00:00"))
        self.assertEqual((m._curva, m._ordem, m._dia, m._eventos_hoje, m._evento_id, m.motor_rodando, m.limite_api),
                         ({}, 0, None, 0, 0, False, 300.0))
        self.assertEqual((m._acessos, m._eventos.maxlen, m._acesso_eventos.maxlen),
                         ({"entradas": 0, "erradas": 0, "bloqueadas": 0}, 50, 20))

    def test_sobrepostos_e_percentil(self):
        self.assertEqual(g._sobrepostos([(0, 10), (20, 30), (21, 31)]), 2)
        self.assertEqual(g._sobrepostos([(0, 5), (5, 10)]), 1)   # encostar não é sobrepor
        self.assertEqual(g._sobrepostos([]), 0)
        self.assertEqual(g._p95({3: 95, 5: 5}), calc.FAIXAS[3])
        self.assertEqual(g._p95({3: 94, 5: 6}), calc.FAIXAS[5])
        self.assertIsNone(g._p95({3: 19}))
        self.assertEqual(g._p95({3: 20}), calc.FAIXAS[3])


class Pedidos(Base):
    def test_head_conta_e_o_resto_vira_outro(self):
        self.pedido(metodo="HEAD")
        self.pedido(metodo="PUT", caminho="/api/store")
        metodos = {(x["metodo"], x["rota"]) for x in self.resumo()["rotas"]}
        self.assertEqual(metodos, {("HEAD", "/api/eu"), ("OUTRO", "/api/store")})

    def test_erro_que_nao_e_acao_de_tela(self):
        self.bate()
        self.pedido("/api/local/producao/x", "POST", status=400, aba=TAB)
        self.assertIsNone(self.resumo()["sessoes"]["lista"][0]["modulo"])
        self.pedido("/api/local/producao/x", "POST", status=399, aba=TAB)
        self.assertEqual(self.resumo()["sessoes"]["lista"][0]["modulo"], "producao")

    def test_modulo_com_nome_grande_e_cortado_em_vinte(self):
        self.bate()
        self.pedido("/api/local/" + "m" * 25 + "/x", "POST", aba=TAB)
        self.assertEqual(self.resumo()["sessoes"]["lista"][0]["modulo"], "m" * 20)

    def test_get_sem_aba_so_vale_com_ip_e_aparelho_iguais(self):
        self.bate(aba="aaaaaaaa-0001", ip="192.0.2.1", ua=WIN)
        self.bate(aba="aaaaaaaa-0002", ip="192.0.2.1", ua=OUTRA)
        self.pedido("/api/local/demandas/x", ip="192.0.2.1", ua=WIN)
        modulos = {t["n"]: t["modulo"] for t in self.resumo()["sessoes"]["lista"]}
        self.assertEqual(modulos, {1: "demandas", 2: None})

    def test_acessos_com_texto_e_hora(self):
        for status, ip, texto, tipo in ((200, "192.0.2.7", "Entrada de 192.0.2.7", "entrada"),
                                        (401, "192.0.2.8", "Senha errada de 192.0.2.8", "errada"),
                                        (429, "", "Acesso bloqueado: endereço desconhecido", "bloqueada")):
            self.r.anda(1)
            self.pedido("/api/login", "POST", status=status, ip=ip)
            s = self.resumo()
            self.assertEqual(s["eventos"][0], {"id": s["eventos"][0]["id"], "t": int(self.r.parede * 1000), "tipo": "entrada",
                                               "texto": texto})
            self.assertEqual(s["seguranca"]["eventos"][0], {"t": int(self.r.parede * 1000), "tipo": tipo, "ip": ip})
        self.assertEqual([self.resumo()["seguranca"][k] for k in ("entradas", "erradas", "bloqueadas_hoje")], [1, 1, 1])

    def test_evento_de_erro_com_hora_e_ordem(self):
        self.pedido("/api/store", "POST", status=500)
        self.r.anda(2)
        self.pedido("/api/eu", status=0)
        a, b = self.resumo()["eventos"][1], self.resumo()["eventos"][0]
        self.assertEqual((a["id"], a["t"], a["texto"]), (1, int(em("2026-12-01 08:00:00") * 1000), "POST /api/store respondeu 500"))
        self.assertEqual((b["id"], b["tipo"], b["texto"]), (2, "erro", "GET /api/eu perdeu a conexão"))

    def test_mil_ocorrencias_do_mesmo_erro_e_vinte_erros_na_lista(self):
        for _ in range(1001):
            self.pedido("/api/store", "POST", status=500)
        self.assertEqual(self.resumo()["erros"][0]["vezes"], 1000)
        for i in range(25):
            self.pedido("/api/store", "POST", status=501 + i)
        self.assertEqual(len(self.resumo()["erros"]), 20)

    def test_erro_de_um_dia_inteiro_ainda_conta_e_o_de_depois_nao(self):
        self.pedido("/api/store", "POST", status=500)
        self.r.anda(86400)
        self.assertEqual(self.resumo()["erros"][0]["vezes"], 1)
        self.r.anda(0.001)
        self.assertEqual(self.resumo()["erros"], [])

    def test_erro_velho_sai_e_o_recente_fica(self):
        self.pedido("/api/store", "POST", status=500)
        self.r.anda(90000)
        self.pedido("/api/eu", status=500)
        self.assertEqual([x["rota"] for x in self.resumo()["erros"]], ["/api/eu"])

    def test_aviso_de_lentidao_logo_no_primeiro_segundo_do_relogio(self):
        self.r.mono = 5.0
        self.pedido("/api/store", "POST", ms=500.0)
        self.assertEqual([e["tipo"] for e in self.resumo()["eventos"]], ["lento"])
        self.assertEqual(self.resumo()["eventos"][0]["texto"], "POST /api/store levou 500 ms")

    def test_lento_so_acima_do_limite_da_regra(self):
        self.m.limite_api = calc.FAIXAS[10]
        for _ in range(20):
            self.pedido(ms=calc.FAIXAS[10])
        self.assertFalse(self.m.colher()["lento"])
        for _ in range(20):
            self.pedido(ms=calc.FAIXAS[11])
        self.assertTrue(self.m.colher()["lento"])

    def test_colheita_soma_erros_tempos_e_gravacao_lenta(self):
        self.pedido("/api/store", "POST", status=500, ms=0.123)
        self.pedido("/api/store", "POST", status=500, ms=0.456)
        c = self.m.colher()
        self.assertEqual(c["rotas"]["POST /api/store"][1:], [2, 2])
        self.assertEqual(c["api"], [0.6, 2])
        self.pedido("/api/store", "POST", ms=300.0)
        self.assertFalse(self.m.colher()["store_lento"])
        self.pedido("/api/store", "POST", ms=300.1)
        self.assertTrue(self.m.colher()["store_lento"])


class Janelas(Base):
    def test_minutos_e_pedidos_antigos_saem_na_hora_certa(self):
        self.r.mono = 1200.0   # minuto 20
        self.pedido()
        self.r.anda(60)
        self.pedido()
        self.assertEqual(sorted(self.m._minutos), [20, 21])
        self.assertEqual(len(self.m._andamento), 1)   # o de 60 s atrás já saiu
        self.r.anda(0.5)
        self.pedido()
        self.assertEqual(len(self.m._andamento), 2)
        self.r.mono = 1200.0 + 60 * 60
        self.pedido()
        self.assertEqual(sorted(self.m._minutos), [21, 80])   # o minuto de uma hora atrás saiu

    def test_por_motor_guarda_os_minutos_seguidos_e_solta_o_de_uma_hora(self):
        self.r.mono = 1200.0
        self.pedido()
        self.r.anda(60)
        self.pedido()
        self.assertEqual(sorted(self.m._por_motor), [20, 21])
        self.r.mono = 1200.0 + 3600
        self.pedido()
        self.assertEqual(sorted(self.m._por_motor), [21, 80])

    def test_gravacoes_saem_apos_cinco_minutos_exatos(self):
        self.pedido("/api/store", "POST", ms=10.0)
        self.r.anda(300)
        self.pedido("/api/store", "POST", ms=10.0)
        self.assertEqual(len(self.m._gravacoes), 1)

    def test_calor_solta_o_dia_de_sete_dias_atras(self):
        self.pedido()
        self.r.anda(7 * 86400)
        self.pedido()
        self.assertEqual(len(self.m._calor), 1)
        self.r.anda(86400)
        self.pedido()
        self.assertEqual(len(self.m._calor), 2)

    def test_batimentos_de_mais_de_cinco_minutos_saem(self):
        self.bate()
        self.batidas(60)   # o do começo fica a 300 s do último
        (tela,) = self.m._telas.values()
        self.assertEqual(len(tela["batidas"]), 60)
        self.assertEqual(self.m._tela(self.r.mono, tela)["recebidos"], 60)
        self.r.anda(5)   # o primeiro já tem exatos 300 s: sai da conta
        self.assertEqual(self.m._tela(self.r.mono, tela)["recebidos"], 59)

    def test_batimento_a_menos_de_quatro_segundos_nao_conta(self):
        self.bate()
        self.r.anda(4)
        self.bate()
        (tela,) = self.m._telas.values()
        self.assertEqual(len(tela["batidas"]), 2)
        self.r.anda(3)
        self.bate()
        self.assertEqual(len(tela["batidas"]), 2)
        self.r.anda(1)
        self.bate()
        self.assertEqual(len(tela["batidas"]), 3)   # 4 s desde o último contado, mesmo com 1 s entre os dois

    def test_tela_com_sessenta_segundos_de_silencio_ainda_e_ativa(self):
        self.bate()
        self.r.anda(60)
        self.assertEqual(self.m.tirar_segundo()[1], 1)
        self.r.anda(0.1)
        self.assertEqual(self.m.tirar_segundo()[1], 0)

    def test_batida_de_exatos_cinco_minutos_nao_entra_na_conta_do_aparelho(self):
        self.bate()
        self.r.anda(300)
        (tela,) = self.m._telas.values()
        self.assertEqual(self.m._tela(self.r.mono, tela)["recebidos"], 0)

    def test_vinte_batimentos_ja_dao_perda_no_aparelho_e_no_grupo(self):
        self.bate(papel="completo")
        self.batidas(19)   # 20 batimentos recebidos, nenhum perdido
        s = self.resumo()
        self.assertEqual(s["sessoes"]["lista"][0]["perda"], 0.0)
        self.assertEqual(s["caminho"]["grupos"], [{"papel": "completo", "telas": 1, "perda": 0.0}])

    def test_dezenove_batimentos_ainda_nao_dao_perda(self):
        self.bate(papel="completo")
        self.batidas(18)   # só 19 batimentos: pouco para julgar
        s = self.resumo()
        self.assertIsNone(s["sessoes"]["lista"][0]["perda"])
        self.assertIsNone(s["caminho"]["grupos"][0]["perda"])

    def test_gravacoes_juntas_somem_depois_de_cinco_minutos(self):
        self.pedido("/api/store", "POST", ms=100.0)
        self.pedido("/api/store", "POST", ms=100.0)
        self.assertEqual(self.m.para_gargalos()["store_juntos"], 2)
        self.r.anda(300)
        self.assertEqual(self.m.para_gargalos()["store_juntos"], 0)

    def test_gravacoes_em_sequencia_nao_se_sobrepoem(self):
        self.pedido("/api/store", "POST", ms=100.0)
        self.r.anda(1)
        self.pedido("/api/store", "POST", ms=100.0)
        self.assertEqual(self.m.para_gargalos()["store_juntos"], 1)

    def test_gravacao_que_comecou_um_pouco_antes_do_fim_da_outra(self):
        self.r.mono = 2000.0
        self.pedido("/api/store", "POST", ms=100.0)   # de 1999,9 a 2000
        self.r.mono = 2000.1
        self.pedido("/api/store", "POST", ms=100.05)  # de 1999,99995 a 2000,1
        self.assertEqual(self.m.para_gargalos()["store_juntos"], 2)

    def test_p95_da_gravacao_e_do_encaixe_nas_janelas(self):
        self.r.mono = 1200.0
        self.m.motor_rodando = True
        for _ in range(20):
            self.pedido("/api/store", "POST", ms=10.0)
        g_ = self.m.para_gargalos()
        self.assertEqual((g_["p95_com"][1], g_["p95_sem"][1], g_["store_p95"]), (20, 0, calc.FAIXAS[calc.faixa(10.0)]))
        self.r.mono = 1200.0 + 15 * 60   # exatamente a janela
        self.assertEqual(self.m.para_gargalos()["p95_com"], (None, 0))
        self.r.mono = 1200.0 + 60 * 60
        self.assertEqual(self.m.para_gargalos()["p95_sem"], (None, 0))

    def test_simultaneos_com_o_comeco_exato_do_pedido(self):
        self.r.mono = 1999.0005
        self.pedido(ms=0.1)      # de 1999,0004 a 1999,0005
        self.r.mono = 2000.0
        self.pedido(ms=1000.0)   # de 1999 a 2000
        self.assertEqual(self.resumo()["caminho"]["simultaneos"], 2)

    def test_simultaneos_so_do_ultimo_minuto(self):
        self.pedido(ms=500.0)
        self.pedido(ms=500.0)
        self.assertEqual(self.resumo()["caminho"]["simultaneos"], 2)
        self.r.anda(60)
        self.assertEqual(self.resumo()["caminho"]["simultaneos"], 0)
        self.r.mono -= 59.9
        self.assertEqual(self.resumo()["caminho"]["simultaneos"], 2)

    def test_pedidos_por_segundo_dos_ultimos_dez(self):
        for _ in range(13):
            self.pedido()
        self.assertEqual(self.resumo()["caminho"]["req_s"], 1.3)
        self.r.anda(10)
        self.assertEqual(self.resumo()["caminho"]["req_s"], 0.0)


class Tabela(Base):
    def test_ordem_das_rotas_e_nomes_das_etapas(self):
        self.r.anda(600)   # a tabela cobre 10 min
        for _ in range(100):
            self.pedido("/api/store", ms=200.0)
        for _ in range(20):
            self.pedido("/api/eu", ms=3.0)
        for _ in range(30):
            self.pedido("/api/history")
        for _ in range(5):
            self.pedido("/api/rede")
        self.pedido("/api/eps", "POST")
        rotas = self.resumo()["rotas"]
        self.assertEqual([x["rota"] for x in rotas], ["/api/store", "/api/history", "/api/eu", "/api/rede", "/api/eps"])
        lenta = rotas[0]
        self.assertEqual((lenta["n"], lenta["por_min"], lenta["p95"]), (100, 10.0, calc.FAIXAS[calc.faixa(200.0)]))
        self.assertEqual(rotas[1]["por_min"], 3.0)
        self.assertEqual([e["nome"] for e in self.resumo()["caminho"]["etapas"]],
                         ["gravação dos dados", "conferência EPS", "conversor DWG"])

    def test_empate_de_tempo_fica_com_quem_tem_mais_pedidos(self):
        for _ in range(20):
            self.pedido("/api/eu", ms=10.0)
        for _ in range(30):
            self.pedido("/api/store", ms=10.0)
        self.assertEqual([x["rota"] for x in self.resumo()["rotas"]], ["/api/store", "/api/eu"])

    def test_por_minuto_com_uma_casa_decimal(self):
        self.r.anda(180)
        for _ in range(7):
            self.pedido("/api/eu")
        self.assertEqual(self.resumo()["rotas"][0]["por_min"], 2.3)

    def test_dez_rotas_na_tela(self):
        for i in range(12):
            self.pedido("/api/local/m%02d/ab" % i)
        self.assertEqual(len(self.resumo()["rotas"]), 10)

    def test_minuto_fora_da_janela_de_quinze_nao_entra(self):
        self.r.mono = 300.0   # minuto 5
        self.pedido("/api/history")
        self.r.mono = 1200.0   # minuto 20
        self.pedido("/api/rede")
        self.assertEqual([x["rota"] for x in self.resumo()["rotas"]], ["/api/rede"])


class Sessoes(Base):
    def test_cada_papel_no_seu_contador_e_o_que_sai_da_lista(self):
        self.bate(aba="aaaaaaaa-0001", papel="maquina", ip="192.0.2.1")
        self.bate(aba="aaaaaaaa-0002", papel="completo", ip="192.0.2.2")
        self.bate(aba="aaaaaaaa-0003", papel="operador", ip="192.0.2.3")
        s = self.resumo()
        self.assertEqual([s["sessoes"][k] for k in ("agora", "maquina", "completo", "chao", "ociosos", "pico_hoje")], [3, 1, 1, 1, 0, 0])
        self.assertEqual(sorted(s["sessoes"]["lista"][0]), ["aparelho", "desde", "estado", "ip", "modulo", "n", "ocioso", "papel",
                                                           "perda", "sinal_s"])
        self.assertEqual(sorted(s["sessoes"]), ["agora", "chao", "completo", "curva", "desde", "lista", "maquina", "ociosos",
                                                "pico_hoje"])
        self.assertEqual([g_["papel"] for g_ in s["caminho"]["grupos"]], ["maquina", "completo", "operador"])
        self.m.tirar_segundo()
        self.assertEqual(self.resumo()["sessoes"]["pico_hoje"], 3)

    def test_curva_do_dia_sem_telas_tem_pico_zero(self):
        self.assertEqual(self.resumo()["sessoes"]["pico_hoje"], 0)

    def test_evento_de_fora_do_pedido(self):
        self.m.evento("motor", "Encaixe iniciado")
        e = self.resumo()["eventos"][0]
        self.assertEqual(e, {"id": 1, "t": int(self.r.parede * 1000), "tipo": "motor", "texto": "Encaixe iniciado"})


class Calor(Base):
    def test_hora_que_vira_media_com_uma_casa_e_a_semente_soma(self):
        quando = int(em("2026-12-01 07:00:00") * 1000)
        self.m.semear_calor([(quando, 10.0, 3), (quando + 60_000, 4.0, 3)])
        calor = self.resumo()["calor"]
        self.assertEqual(calor["linhas"][1]["horas"][7], 2.3)   # 14 ms em 6 pedidos
        self.assertEqual(len(calor["linhas"][0]["horas"]), 24)
        self.assertEqual(calor["pior"], {"dia": "ter", "hora": 7, "ms": 2.3})

    def test_dia_de_sete_dias_atras_ja_saiu_do_mapa(self):
        sete = int(em("2026-11-24 07:00:00") * 1000)
        seis = int(em("2026-11-25 07:00:00") * 1000)
        self.m.semear_calor([(sete, 50.0, 5), (seis, 30.0, 5)])
        calor = self.resumo()["calor"]
        self.assertIsNone(calor["linhas"][1]["horas"][7])   # terça, 24/11
        self.assertEqual(calor["linhas"][2]["horas"][7], 6.0)   # quarta, 25/11


if __name__ == "__main__":
    unittest.main()

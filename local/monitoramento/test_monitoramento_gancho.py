"""Medidor do Monitoramento: o que ele guarda de cada pedido (rotas, telas, acessos, erros, eventos), com relógio
falso. Nada aqui usa rede nem disco.
"""

import json
import sys
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import monitoramento_gancho as g  # noqa: E402

WIN = "Mozilla/5.0 (Windows NT 10.0)"
TAB = "aaaaaaaa-1111"


def em(texto):
    return time.mktime(time.strptime(texto, "%Y-%m-%d %H:%M:%S"))


class Relogio:
    def __init__(self, parede="2026-12-01 08:00:00"):   # terça-feira
        self.mono, self.parede = 1000.0, em(parede)

    def anda(self, s):
        self.mono += s
        self.parede += s


class Base(unittest.TestCase):
    def setUp(self):
        self.r = Relogio()
        self.m = g.Medidor(relogio=lambda: self.r.mono, hora=lambda: self.r.parede)

    def pedido(self, caminho="/api/eu", metodo="GET", status=200, ms=5.0, ip="192.0.2.10", papel="completo", ua=WIN, aba=None):
        self.m.observar(metodo, caminho, status, ms, 10, ip, papel, ua, aba)

    def bate(self, aba=TAB, **kw):
        kw.setdefault("caminho", "/api/presence")
        self.pedido(metodo="POST", aba=aba, **kw)

    def batidas(self, n, intervalo=5, **kw):
        for _ in range(n):
            self.r.anda(intervalo)
            self.bate(**kw)

    def resumo(self, bloqueios=None, rede=None):
        return self.m.resumo(bloqueios, rede)


class Amostra(Base):
    def test_conta_por_segundo_e_zera(self):
        self.pedido()
        self.pedido(status=500)
        self.pedido(status=0)
        self.pedido(status=404)
        self.assertEqual(self.m.tirar_segundo(), ({"n": 4, "erros": 2}, 0))
        self.assertEqual(self.m.tirar_segundo(), ({"n": 0, "erros": 0}, 0))

    def test_os_proprios_pedidos_ficam_de_fora(self):
        for caminho in ("/api/local/monitoramento/ao-vivo/3", "/api/local/monitoramento", "/local/monitoramento/monitoramento.js"):
            self.pedido(caminho, status=500)
        self.assertEqual(self.m.tirar_segundo()[0], {"n": 0, "erros": 0})
        r = self.resumo()
        self.assertEqual((r["rotas"], r["erros"], r["eventos"], r["caminho"]["req_s"]), ([], [], [], 0.0))
        self.pedido("/api/local/monitoramento-outro")
        self.assertEqual(self.m.tirar_segundo()[0]["n"], 1)


class Rotas(Base):
    def test_percentil_so_com_vinte_pedidos(self):
        for _ in range(19):
            self.pedido("/api/store", "POST", ms=80)
        linha = self.resumo()["rotas"][0]
        self.assertEqual((linha["metodo"], linha["rota"], linha["n"], linha["p95"]), ("POST", "/api/store", 19, None))
        self.pedido("/api/store", "POST", ms=80)
        p95 = self.resumo()["rotas"][0]["p95"]
        self.assertTrue(80 <= p95 <= 92, p95)

    def test_ordem_pela_mais_lenta_e_ids_juntos(self):
        for i in range(20):
            self.pedido("/api/nest/poll/job%d" % i, ms=10)
            self.pedido("/api/store", "POST", ms=200)
        self.pedido("/api/dwg", "POST", ms=3000)
        linhas = self.resumo()["rotas"]
        self.assertEqual([x["rota"] for x in linhas], ["/api/store", "/api/nest/poll/:id", "/api/dwg"])
        self.assertEqual(linhas[1]["n"], 20)

    def test_so_rotas_da_api_na_tabela(self):
        self.pedido("/app.js")
        self.pedido("/nada", status=404)
        self.assertEqual(self.resumo()["rotas"], [])

    def test_por_minuto_pelo_tempo_coberto(self):
        for _ in range(6):
            self.pedido()
        self.assertEqual(self.resumo()["rotas"][0]["por_min"], 6.0)   # menos de 1 min de medição conta como 1
        self.r.anda(180)
        self.assertEqual(self.resumo()["rotas"][0]["por_min"], 2.0)

    def test_janela_de_quinze_minutos_e_erros_de_uma_hora(self):
        self.pedido(status=500)
        self.r.anda(14 * 60)
        self.pedido()
        linha = self.resumo()["rotas"][0]
        self.assertEqual((linha["n"], linha["erros"]), (2, 1))
        self.r.anda(60)
        linha = self.resumo()["rotas"][0]
        self.assertEqual((linha["n"], linha["erros"]), (1, 1))
        self.r.anda(46 * 60)
        self.assertEqual(self.resumo()["rotas"], [])

    def test_teto_de_rotas(self):
        letras = "abcdefghij"
        for i in range(80):
            self.pedido("/api/local/producao/%s%s" % (letras[i // 10], letras[i % 10]) + "x")
        self.assertLessEqual(len(self.m._rotas), g.MAX_ROTAS + 1)
        outras = sum(1 for k in self.m._minutos[max(self.m._minutos)] if k[1] == "outras")
        self.assertEqual(outras, 1)

    def test_metodo_desconhecido(self):
        self.pedido("/api/eu", "PROPFIND", status=501)
        self.assertEqual(self.resumo()["erros"][0]["metodo"], "OUTRO")

    def test_entradas_da_saude(self):
        for _ in range(20):
            self.pedido("/api/eu", ms=50)
            self.pedido("/api/store", "POST", ms=400)
            self.pedido("/api/dwg", "POST", ms=60000)
        s = self.resumo()["saude"]
        self.assertTrue(400 <= s["api"] <= 460, s["api"])
        self.assertTrue(400 <= s["store"] <= 460)
        self.r.anda(5 * 60)
        self.assertEqual(self.resumo()["saude"], {"api": None, "store": None, "sinal": None})

    def test_rota_longa_nao_entra_na_saude(self):
        for _ in range(30):
            self.pedido("/api/dwg", "POST", ms=60000)
        self.assertIsNone(self.resumo()["saude"]["api"])

    def test_etapas_do_caminho(self):
        for ms in (10.0,) * 20:
            self.pedido("/api/store", "POST", ms=ms)
        self.pedido("/api/dwg", "POST", ms=2800)
        self.pedido("/api/store", "GET", ms=999)   # ler não é gravar
        etapas = {e["id"]: e for e in self.resumo()["caminho"]["etapas"]}
        self.assertEqual(list(etapas), ["store", "eps", "dwg"])
        self.assertEqual((etapas["store"]["n"], etapas["store"]["ultimo_ms"]), (20, 10.0))
        self.assertTrue(10 <= etapas["store"]["p95"] <= 11.5)
        self.assertEqual((etapas["dwg"]["n"], etapas["dwg"]["p95"], etapas["dwg"]["ultimo_ms"]), (1, None, 2800))
        self.assertEqual((etapas["eps"]["n"], etapas["eps"]["ultimo_ms"]), (0, None))

    def test_pedidos_por_segundo_e_simultaneos(self):
        self.r.anda(100)
        self.pedido(ms=3000)
        self.r.anda(1)
        self.pedido(ms=3000)       # começou enquanto o primeiro rodava
        self.r.anda(10)
        self.pedido(ms=100)
        c = self.resumo()["caminho"]
        self.assertEqual((c["req_s"], c["simultaneos"]), (0.1, 2))
        self.r.anda(61)
        c = self.resumo()["caminho"]
        self.assertEqual((c["req_s"], c["simultaneos"]), (0.0, 0))

    def test_encostar_nao_e_simultaneo(self):
        self.pedido(ms=1000)
        self.r.anda(1)
        self.pedido(ms=1000)
        self.assertEqual(self.resumo()["caminho"]["simultaneos"], 1)


class Telas(Base):
    def test_uma_tela_por_aba_com_batimento(self):
        self.bate()
        self.bate(aba="bbbbbbbb-2222", ip="192.0.2.11", ua="Mozilla/5.0 (Linux; Android 14) Mobile", papel="operador")
        self.bate(aba="cccccccc-3333", status=401)   # sem sessão não é tela
        self.pedido("/api/eu", aba="dddddddd-4444")   # só o presence abre tela
        s = self.resumo()["sessoes"]
        self.assertEqual((s["agora"], s["maquina"], s["completo"], s["chao"], s["ociosos"]), (2, 0, 1, 1, 0))
        self.assertEqual([(x["n"], x["aparelho"], x["papel"], x["ip"]) for x in s["lista"]],
                         [(1, "computador Windows", "completo", "192.0.2.10"), (2, "celular Android", "operador", "192.0.2.11")])
        self.assertEqual(s["lista"][0]["desde"], int(self.r.parede * 1000))
        texto = json.dumps(self.resumo())
        for proibido in (TAB, "bbbbbbbb-2222", "Mozilla"):
            self.assertNotIn(proibido, texto)

    def test_teto_de_telas(self):
        for i in range(g.MAX_TELAS + 20):
            self.bate(aba="aba-%08d" % i)
        self.assertEqual(self.resumo()["sessoes"]["agora"], g.MAX_TELAS)

    def estado(self):
        return self.resumo()["sessoes"]["lista"]

    def test_sem_sinal_ausente_e_saida(self):
        self.bate()
        for passo, estado in ((10, "ativo"), (1, "sem_sinal"), (49, "sem_sinal"), (1, "ausente"), (539, "ausente")):
            self.r.anda(passo)
            linha = self.estado()[0]
            self.assertEqual((linha["estado"], linha["sinal_s"]), (estado, int(self.r.mono - 1000)))
        self.assertEqual(self.resumo()["sessoes"]["agora"], 0)
        self.r.anda(1)
        self.assertEqual(self.estado(), [])

    def test_ativa_conta_ate_sessenta_segundos(self):
        self.bate()
        self.r.anda(60)
        self.assertEqual(self.resumo()["sessoes"]["agora"], 1)
        self.r.anda(1)
        self.assertEqual(self.resumo()["sessoes"]["agora"], 0)

    def test_perda_so_com_batimentos_suficientes(self):
        self.bate()
        self.batidas(18)
        self.assertIsNone(self.estado()[0]["perda"])   # 19 esperados
        self.assertIsNone(self.resumo()["saude"]["sinal"])
        self.batidas(1)
        self.assertEqual(self.estado()[0]["perda"], 0.0)

    def test_buraco_conta_como_perda_na_volta(self):
        self.bate()
        self.batidas(19)
        self.r.anda(20)   # faltaram 3
        self.bate()
        self.assertEqual(self.estado()[0]["perda"], 100.0 * 3 / 24)
        self.assertEqual(self.resumo()["saude"]["sinal"], 100.0 * 3 / 24)

    def test_ausencia_longa_nao_e_perda(self):
        self.bate()
        self.batidas(19)
        self.r.anda(61)
        self.bate()
        self.assertEqual(self.estado()[0]["perda"], 0.0)

    def test_perda_esquece_depois_de_cinco_minutos(self):
        self.bate()
        self.batidas(3)
        self.r.anda(30)
        self.bate()
        self.batidas(60)
        self.assertEqual(self.estado()[0]["perda"], 0.0)

    def test_batimento_extra_nao_dilui_a_perda(self):
        self.bate()
        self.batidas(19)
        self.r.anda(20)
        self.bate()
        for _ in range(3):   # a página bate de novo a cada ação
            self.r.anda(0.5)
            self.bate()
        self.assertEqual(self.estado()[0]["perda"], 100.0 * 3 / 24)

    def test_pior_aparelho_na_saude_e_perda_por_papel(self):
        self.bate()
        self.bate(aba="bbbbbbbb-2222", papel="operador")
        for i in range(20):
            self.r.anda(5)
            self.bate()
            if i not in (5, 6):
                self.bate(aba="bbbbbbbb-2222", papel="operador")
        r = self.resumo()
        self.assertAlmostEqual(r["saude"]["sinal"], 100.0 * 2 / 21)
        grupos = {x["papel"]: (x["telas"], x["perda"]) for x in r["caminho"]["grupos"]}
        self.assertEqual(grupos["completo"], (1, 0.0))
        self.assertAlmostEqual(grupos["operador"][1], 100.0 * 2 / 21)

    def test_ociosa_depois_de_dez_minutos_sem_acao(self):
        self.bate()
        self.batidas(119)
        self.assertFalse(self.estado()[0]["ocioso"])   # 595 s
        self.batidas(1)
        self.assertTrue(self.estado()[0]["ocioso"])
        self.assertEqual(self.resumo()["sessoes"]["ociosos"], 1)
        self.pedido("/api/store", "POST", aba=TAB)
        self.assertFalse(self.estado()[0]["ocioso"])

    def test_modulo_pela_aba_ou_pelo_unico_aparelho(self):
        self.bate()
        self.assertIsNone(self.estado()[0]["modulo"])
        self.pedido("/api/local/producao/apontar", "POST", aba=TAB)
        self.assertEqual(self.estado()[0]["modulo"], "producao")
        self.pedido("/api/local/demandas")           # GET não leva a aba: vale se só há uma tela deste aparelho
        self.assertEqual(self.estado()[0]["modulo"], "demandas")
        self.bate(aba="bbbbbbbb-2222")
        self.pedido("/api/local/custos")             # duas telas iguais: não adivinha
        self.assertEqual([x["modulo"] for x in self.estado()], ["demandas", None])
        self.pedido("/api/local/xyz", status=404, aba=TAB)
        self.assertEqual(self.estado()[0]["modulo"], "demandas")

    def test_pico_e_curva_de_hoje(self):
        self.assertEqual(self.resumo()["sessoes"]["curva"], [])
        self.bate()
        self.bate(aba="bbbbbbbb-2222")
        self.assertEqual(self.m.tirar_segundo()[1], 2)
        self.r.anda(3600)
        self.bate()
        self.m.tirar_segundo()
        s = self.resumo()["sessoes"]
        self.assertEqual((s["pico_hoje"], s["curva"]), (2, [[8, 2], [9, 1]]))
        self.r.anda(24 * 3600)
        self.m.tirar_segundo()
        s = self.resumo()["sessoes"]
        self.assertEqual((s["pico_hoje"], s["curva"]), (0, [[9, 0]]))


class Seguranca(Base):
    def entra(self, status, ip="192.0.2.77"):
        self.pedido("/api/login", "POST", status=status, ip=ip, papel=None)

    def test_conta_entradas_erradas_e_bloqueadas_de_hoje(self):
        for status in (200, 401, 401, 429, 400, 403):
            self.entra(status)
        self.pedido("/api/login", "GET", status=401)
        s = self.resumo()["seguranca"]
        self.assertEqual((s["entradas"], s["erradas"], s["bloqueadas_hoje"]), (1, 2, 1))
        self.assertEqual([e["tipo"] for e in s["eventos"]], ["bloqueada", "errada", "errada", "entrada"])
        self.assertEqual(s["eventos"][0]["ip"], "192.0.2.77")
        self.r.anda(24 * 3600)
        s = self.resumo()["seguranca"]
        self.assertEqual((s["entradas"], s["erradas"], s["bloqueadas_hoje"]), (0, 0, 0))

    def test_bloqueados_agora_e_rede_vem_do_nucleo(self):
        s = self.resumo(bloqueios=[{"ip": "192.0.2.9", "ate": 1796000000.5}],
                        rede={"on": True, "porta": 8080, "enderecos": ["192.0.2.5"], "dominio": True})["seguranca"]
        self.assertEqual(s["bloqueados"], [{"ip": "192.0.2.9", "ate": 1796000000500}])
        self.assertEqual(s["rede"], {"on": True, "porta": 8080, "dominio": True})
        s = self.resumo()["seguranca"]
        self.assertEqual((s["bloqueados"], s["rede"]), (None, None))

    def test_lista_curta(self):
        for _ in range(40):
            self.entra(401)
        self.assertEqual(len(self.resumo()["seguranca"]["eventos"]), 20)


class ErrosEEventos(Base):
    def test_erros_agrupados_sem_mensagem(self):
        self.pedido("/api/store", "POST", status=500)
        self.r.anda(5)
        self.pedido("/api/store", "POST", status=500)
        self.pedido("/api/project/abc", status=0)
        self.pedido("/api/store", "POST", status=409)   # recusa esperada não é erro
        erros = self.resumo()["erros"]
        self.assertEqual([(e["rota"], e["status"], e["vezes"]) for e in erros],
                         [("/api/project/:id", 0, 1), ("/api/store", 500, 2)])
        self.assertEqual(erros[1]["ultimo"], int(self.r.parede * 1000))
        self.r.anda(24 * 3600 + 1)
        self.assertEqual(self.resumo()["erros"], [])

    def test_eventos_de_erro_lentidao_e_entrada(self):
        self.pedido("/api/store", "POST", status=500)
        self.pedido("/api/eu", ms=300)                  # no limite não é lento
        self.pedido("/api/eu", ms=412.4)
        self.pedido("/api/dwg", "POST", ms=9000)        # rota longa não é lentidão
        self.pedido("/api/login", "POST", status=401, ip="192.0.2.77")
        ev = self.resumo()["eventos"]
        self.assertEqual([(e["tipo"], e["texto"]) for e in ev], [
            ("entrada", "Senha errada de 192.0.2.77"), ("lento", "GET /api/eu levou 413 ms"),
            ("erro", "POST /api/store respondeu 500")])
        self.assertEqual([e["id"] for e in ev], [3, 2, 1])

    def test_conexao_que_caiu_e_aviso_de_lentidao_a_cada_dez_segundos(self):
        self.pedido("/api/eu", status=0)
        self.assertEqual(self.resumo()["eventos"][0]["texto"], "GET /api/eu perdeu a conexão")
        for _ in range(5):
            self.pedido("/api/store", "POST", ms=500)
        self.r.anda(10)
        self.pedido("/api/store", "POST", ms=500)
        self.assertEqual([e["tipo"] for e in self.resumo()["eventos"]], ["lento", "lento", "erro"])

    def test_so_nove_na_tela_e_contagem_do_dia(self):
        for i in range(60):
            self.m.evento("motor", "evento %d" % i)
        r = self.resumo()
        self.assertEqual((len(r["eventos"]), r["eventos"][0]["texto"], r["eventos_hoje"]), (9, "evento 59", 60))
        self.r.anda(24 * 3600)
        self.assertEqual(self.resumo()["eventos_hoje"], 0)


class Calor(Base):
    def test_media_por_dia_e_hora(self):
        vazio = self.resumo()["calor"]
        self.assertEqual([x["dia"] for x in vazio["linhas"]], ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"])
        self.assertEqual((vazio["pior"], vazio["melhor"]), (None, None))
        for ms in (10, 20, 30, 40, 50):
            self.pedido(ms=ms)
        for _ in range(4):
            self.pedido(ms=999, caminho="/api/dwg")     # rota longa fora
        c = self.resumo()["calor"]
        self.assertEqual(c["linhas"][1]["horas"][8], 30.0)
        self.assertEqual(sum(v is not None for x in c["linhas"] for v in x["horas"]), 1)
        self.r.anda(3600)
        for _ in range(5):
            self.pedido(ms=500)
        c = self.resumo()["calor"]
        self.assertEqual((c["pior"], c["melhor"]), ({"dia": "ter", "hora": 9, "ms": 500.0}, {"dia": "ter", "hora": 8, "ms": 30.0}))
        self.assertEqual(c["desde"], int(em("2026-12-01 08:00:00") * 1000))

    def test_poucos_pedidos_nao_pintam(self):
        for _ in range(4):
            self.pedido(ms=100)
        self.assertIsNone(self.resumo()["calor"]["linhas"][1]["horas"][8])

    def test_so_os_ultimos_sete_dias(self):
        for _ in range(5):
            self.pedido(ms=100)
        self.r.anda(7 * 24 * 3600)
        self.pedido(ms=1)
        self.assertIsNone(self.resumo()["calor"]["linhas"][1]["horas"][8])


class Concorrencia(Base):
    def test_muitas_threads_nao_perdem_pedidos(self):
        parar = threading.Event()
        falhas = []

        def le():
            while not parar.is_set():
                try:
                    self.resumo()
                    self.m.tirar_segundo()
                except Exception as exc:
                    falhas.append(exc)
                    return

        leitor = threading.Thread(target=le)
        leitor.start()

        def pede(k):
            for i in range(300):
                self.bate(aba="aba-%02d-%04d" % (k, i % 20))
                self.pedido("/api/store", "POST", status=500 if i % 50 == 0 else 200)

        ts = [threading.Thread(target=pede, args=(k,)) for k in range(6)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(30)
        parar.set()
        leitor.join(30)
        self.assertEqual(falhas, [])
        linha = next(x for x in self.resumo()["rotas"] if x["rota"] == "/api/store")
        self.assertEqual((linha["n"], linha["erros"]), (1800, 36))

    def test_observar_e_rapido(self):
        inicio = time.perf_counter()
        for i in range(5000):
            self.pedido("/api/store", "POST", ms=i % 50, aba=TAB)
        self.assertLess((time.perf_counter() - inicio) / 5000, 0.0005)   # menos de 0,5 ms por pedido, com folga


if __name__ == "__main__":
    unittest.main()

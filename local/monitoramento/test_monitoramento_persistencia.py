"""A fase que grava: o que o medidor entrega a cada minuto, os registros por minuto e por hora, e o coletor com tudo
ligado (alertas, gargalos, capacidade, disponibilidade, hardware, processos). Leitor e relógio falsos, pasta temporária.
"""

import json
import os
import sys
import tempfile
import threading
import time
import tracemalloc
import types
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
import engine  # noqa: E402
import monitoramento_calc as c  # noqa: E402
import monitoramento_coleta as base  # noqa: E402
import monitoramento_coletor as mc  # noqa: E402
import monitoramento_dados as d  # noqa: E402
import monitoramento_gravador as g  # noqa: E402
from monitoramento_gancho import Medidor  # noqa: E402
from test_monitoramento_coletor import LeitorFalso, Relogio, nucleo  # noqa: E402

MIN, HORA = 60_000, 3_600_000


def em(texto):
    return time.mktime(time.strptime(texto, "%Y-%m-%d %H:%M:%S"))


class Base(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp(prefix="nest-mon-pers-"))
        antes = os.environ.get("NEST_DATA")
        os.environ["NEST_DATA"] = str(self.pasta)
        self.addCleanup(lambda: os.environ.__setitem__("NEST_DATA", antes) if antes else os.environ.pop("NEST_DATA", None))
        for p in (unittest.mock.patch.object(os, "fsync"), unittest.mock.patch.object(engine, "find_motor", lambda: "motor")):
            p.start()
            self.addCleanup(p.stop)
        g._VIDAS.clear()
        self.r = Relogio()
        self.r.parede = em("2026-12-01 08:00:30")
        self.medidor = Medidor(relogio=lambda: self.r.mono, hora=lambda: self.r.parede)
        self.dados = d.Dados()

    def pedido(self, caminho="/api/eu", metodo="GET", status=200, ms=5.0, aba=None):
        self.medidor.observar(metodo, caminho, status, ms, 1, "192.0.2.10", "completo", "Windows", aba)


class Colheita(Base):
    def test_entrega_o_que_juntou_e_recomeca(self):
        for _ in range(3):
            self.pedido(ms=10)
        self.pedido("/api/dwg", "POST", ms=5000)
        self.pedido("/app.js")
        x = self.medidor.colher()
        self.assertEqual(x["rotas"]["GET /api/eu"], [{c.faixa(10): 3}, 3, 0])
        self.assertEqual(sorted(x["rotas"]), ["GET /api/eu", "POST /api/dwg"])
        self.assertEqual((x["api"], x["lento"], x["store_lento"]), ([30.0, 3], False, False))
        self.assertEqual(self.medidor.colher(), {"rotas": {}, "api": [0.0, 0], "lento": False, "store_lento": False})

    def test_minuto_lento_pelo_p95_com_vinte_pedidos(self):
        for n, lento in ((19, False), (20, True)):
            for _ in range(n):
                self.pedido(ms=400)
            self.assertEqual(self.medidor.colher()["lento"], lento, n)
        self.medidor.limite_api = 1000.0
        for _ in range(20):
            self.pedido(ms=400)
        self.assertFalse(self.medidor.colher()["lento"])
        self.assertEqual([e for e in self.medidor.resumo(None, None)["eventos"] if e["tipo"] == "lento"].__len__(), 1)

    def test_gravacao_lenta_marcada(self):
        self.pedido("/api/store", "POST", ms=299)
        self.assertFalse(self.medidor.colher()["store_lento"])
        self.pedido("/api/store", "GET", ms=999)
        self.pedido("/api/store", "POST", ms=301)
        self.assertTrue(self.medidor.colher()["store_lento"])

    def test_separa_com_e_sem_encaixe(self):
        for _ in range(20):
            self.pedido(ms=10)
        self.medidor.motor_rodando = True
        for _ in range(20):
            self.pedido(ms=100)
        x = self.medidor.para_gargalos()
        self.assertEqual((x["p95_sem"][1], x["p95_com"][1]), (20, 20))
        self.assertLess(x["p95_sem"][0], 12)
        self.assertGreater(x["p95_com"][0], 99)
        self.r.anda(16 * 60)
        x = self.medidor.para_gargalos()
        self.assertEqual((x["p95_com"], x["p95_sem"][1]), ((None, 0), 20))   # com encaixe: 15 min; sem: 1 h
        self.r.anda(46 * 60)
        self.assertEqual(self.medidor.para_gargalos()["p95_sem"], (None, 0))

    def test_gravacoes_ao_mesmo_tempo_nos_ultimos_cinco_minutos(self):
        self.assertEqual(self.medidor.para_gargalos()["store_juntos"], 0)
        self.pedido("/api/store", "POST", ms=900)
        self.r.anda(0.5)
        self.pedido("/api/store", "POST", ms=900)
        x = self.medidor.para_gargalos()
        self.assertEqual(x["store_juntos"], 2)
        self.assertIsNone(x["store_p95"])   # menos de 20
        self.r.anda(301)
        self.assertEqual(self.medidor.para_gargalos()["store_juntos"], 0)

    def test_semear_o_mapa_com_o_gravado(self):
        antes = int(em("2026-11-30 07:00:00") * 1000)
        self.medidor.semear_calor([(antes, 5000.0, 10), (antes + HORA, 100.0, 0),
                                   (antes - 30 * 24 * HORA, 1.0, 100)])
        calor = self.medidor.resumo(None, None)["calor"]
        self.assertEqual(calor["linhas"][0]["horas"][7], 500.0)
        self.assertEqual(calor["desde"], antes - 30 * 24 * HORA)
        self.assertEqual(sum(v is not None for l in calor["linhas"] for v in l["horas"]), 1)


def amostra(t, cpu=20.0, req=2):
    return {"s": 1, "t": t, "cpu": cpu, "mem": {"usada": 40, "total": 100}, "rede": None, "disco": None,
            "telas": 3, "req": {"n": req, "erros": 1}}


def colheita(soma=50.0, n=5, lento=False):
    return {"rotas": {"GET /api/eu": [{3: n}, n, 0]}, "api": [soma, n], "lento": lento, "store_lento": False}


class Minutos(Base):
    def gravador(self):
        x = g.Gravador(self.dados, base.Leitor(), hora=lambda: self.r.parede, vida="v1")
        x.abrir()
        x.carregar()
        return x

    def minuto(self, x, **kw):
        x.fechar_minuto([amostra(1)] * 3, colheita(**kw), {"srv": 1000, "disco": [40, 100], "av": 7.0})
        self.r.anda(60)

    def test_grava_o_minuto_e_o_batimento(self):
        x = self.gravador()
        self.minuto(x, lento=True)
        (m,) = self.dados.registro("minutos").ler()
        self.assertEqual((m["t"], m["vida"], m["n"], m["req"], m["erros"]), (int(em("2026-12-01 08:00:00") * 1000), "v1", 3, 6, 3))
        self.assertEqual((m["cpu"], m["telas"], m["srv"], m["disco"], m["av"]), ([20.0, 20.0], 3, 1000, [40, 100], 7.0))
        self.assertEqual(m["rotas"]["GET /api/eu"], [{"3": 5}, 5, 0])
        self.assertEqual(self.dados.registro("batimentos").ler()[-1]["lento"], True)
        self.assertEqual(self.dados.registro("horas").ler(), [])

    def linhas_do_gravador(self, passo, voltas, sono=0):
        """As linhas que o gravador escreveria, sem escrever: [(arquivo, linha)]."""
        linhas = []
        dados = types.SimpleNamespace(registro=lambda nome: types.SimpleNamespace(
            acrescentar=lambda *x: linhas.extend((nome, v) for v in x)))
        leitor = base.Leitor()
        leitor.sono_ms = lambda: sono
        x = g.Gravador(dados, leitor, hora=lambda: self.r.parede, vida="9f2c41d0a7be")
        for _ in range(voltas):
            passo(x)
        return linhas

    def test_trinta_dias_de_batimento_ligado_o_dia_todo_cabem(self):
        def passo(x):
            self.r.anda(60)
            x.batimento(False)
        # um computador que já dormiu meses (contador grande), 45 dias ligado direto
        linhas = [v for _, v in self.linhas_do_gravador(passo, 45 * 1440, sono=10 ** 10)]
        arquivo = d.Registro(self.pasta / "monitoramento" / "batimentos.jsonl", d.TETOS["batimentos"])
        with unittest.mock.patch.object(d.os, "fsync"):
            for dia in range(45):
                arquivo.acrescentar(*linhas[dia * 1440:(dia + 1) * 1440])
                if dia < 31:
                    continue
                with open(arquivo.caminho, "rb") as fh:
                    mais_velha = json.loads(fh.readline())["t"]
                guardado = (linhas[(dia + 1) * 1440 - 1]["t"] - mais_velha) / 86_400_000
                self.assertGreaterEqual(guardado, 30, "dia %d" % dia)

    def test_batimento_nao_grava_o_que_e_zero(self):
        def passo(x):
            x.batimento(False)
        ((_, linha),) = self.linhas_do_gravador(passo, 1)
        self.assertEqual(sorted(linha), ["t", "tipo", "vida"])
        ((_, linha),) = self.linhas_do_gravador(lambda x: x.batimento(True), 1, sono=7)
        self.assertEqual((linha["sono"], linha["lento"]), (7, True))

    def test_um_dia_de_minutos_e_um_mes_de_horas_movimentados_cabem(self):
        def rotas(n, faixas):
            return {"GET /api/local/demandas/rota%02d" % i: [{20 + k: 12 for k in range(faixas)}, 12 * faixas, 0]
                    for i in range(n)}

        def passo(x):
            self.r.anda(60)
            x.fechar_minuto([amostra(1)] * 60, dict(colheita(), rotas=rotas(20, 10)),
                            {"srv": 31_000_000, "disco": [157_936_091_136, 238_992_486_400], "av": 7.0})
        minutos = [v for nome, v in self.linhas_do_gravador(passo, 1) if nome == "minutos"]
        hora = c.juntar([dict(minutos[0], rotas=rotas(16, 20))] * 60, 0)
        for nome, linha, quantas in (("minutos", minutos[0], 24 * 60), ("horas", hora, 30 * 24)):
            tamanho = len(json.dumps(linha, separators=(",", ":"))) + 1
            self.assertLessEqual(tamanho * quantas, d.TETOS[nome] * d.FICA, "%s: %d bytes por linha" % (nome, tamanho))

    def pico(self, funcao):
        tracemalloc.start()
        try:
            funcao()
            return tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()

    def test_o_historico_de_um_dia_nao_segura_todos_os_minutos(self):
        agora = int(self.r.parede * 1000)
        cheio = {"GET /api/eu%d" % i: [{str(k): 12 for k in range(20, 30)}, 120, 0] for i in range(20)}
        self.dados.registro("minutos").acrescentar(*[
            {"t": agora - (1440 - i) * MIN, "n": 60, "req": 2400, "cpu": [10.0, 20.0], "rotas": cheio} for i in range(1440)])
        coletor = mc.Coletor(leitor=LeitorFalso(), nucleo=nucleo(), pasta=lambda: self.pasta, dados=self.dados,
                             hora=lambda: self.r.parede)
        achado = []
        pico = self.pico(lambda: achado.append(coletor.historico("24h")))
        self.assertEqual(sum(p["n"] for p in achado[0]["pontos"]), 1440 * 2400)
        self.assertEqual(achado[0]["rotas"][0]["n"], 1440 * 120)
        # o arquivo em bytes e os 288 pontos de 5 min somados; guardar os 1440 registros dava mais de 5 vezes
        self.assertLess(pico, 2.5 * self.dados.registro("minutos").caminho.stat().st_size)

    def test_um_periodo_curto_nao_carrega_o_arquivo_inteiro_na_memoria(self):
        x = self.gravador()
        agora = int(self.r.parede * 1000)
        cheio = {"GET /api/eu%d" % i: [{str(k): 12 for k in range(20, 30)}, 120, 0] for i in range(20)}
        self.dados.registro("minutos").acrescentar(*[
            {"t": agora - (1500 - i) * MIN, "n": 60, "rotas": cheio} for i in range(1500)])
        tamanho = self.dados.registro("minutos").caminho.stat().st_size
        achados = []
        pico = self.pico(lambda: achados.extend(x.para_historico("15min", agora)))
        self.assertEqual(len(achados), 15)
        self.assertLess(pico, 2 * tamanho)

    def test_a_disponibilidade_de_um_mes_nao_vira_milhares_de_objetos(self):
        agora = int(self.r.parede * 1000)
        batimentos = self.dados.registro("batimentos")
        batimentos.acrescentar({"t": agora - 40001 * MIN, "tipo": "inicio", "vida": "v0"}, *[
            {"t": agora - (40000 - i) * MIN, "tipo": "batimento", "vida": "v0"} for i in range(40000)])
        coletor = mc.Coletor(leitor=LeitorFalso(), nucleo=nucleo(), pasta=lambda: self.pasta, dados=self.dados,
                             hora=lambda: self.r.parede)
        pico = self.pico(coletor._resumir_historia)
        self.assertEqual((coletor._disponibilidade["quedas"], coletor._disponibilidade["pct"]), (0, 100.0))
        self.assertLess(pico, 3 * batimentos.caminho.stat().st_size)

    def test_ao_ligar_as_horas_ja_fechadas_nao_voltam_para_a_memoria(self):
        agora = int(self.r.parede * 1000)
        cheia = agora - agora % HORA
        cheio = {"GET /api/eu%d" % i: [{str(k): 12 for k in range(20, 30)}, 120, 0] for i in range(20)}
        self.dados.registro("minutos").acrescentar(*[
            {"t": cheia - (1200 - i) * MIN, "n": 60, "rotas": cheio} for i in range(1200)])
        self.dados.registro("horas").acrescentar(*[{"t": cheia - h * HORA, "n": 3600} for h in range(20, 0, -1)])
        x = g.Gravador(self.dados, base.Leitor(), hora=lambda: self.r.parede, vida="v1")
        pico = self.pico(x.carregar)
        self.assertEqual((len(x.ultimos(100)), len(x.horas())), (60, 20))
        self.assertEqual(x.ultimos(1)[0]["t"], cheia - MIN)
        self.assertLess(pico, 2 * self.dados.registro("minutos").caminho.stat().st_size)

    def test_consolida_a_hora_quando_ela_vira(self):
        x = self.gravador()
        for _ in range(61):
            self.minuto(x)
        self.assertEqual(len(self.dados.registro("horas").ler()), 1)   # o minuto das 09:00 fechou a hora das 08
        h = self.dados.registro("horas").ler()[0]
        self.assertEqual((h["t"], h["n"], h["api"]), (int(em("2026-12-01 08:00:00") * 1000), 180, [3000.0, 300]))
        self.assertEqual([r["t"] for r in x.horas()], [h["t"]])
        self.assertEqual(len(x.ultimos(10)), 10)

    def test_ao_religar_recupera_as_horas_que_faltaram(self):
        x = self.gravador()
        for _ in range(30):
            self.minuto(x)
        self.r.anda(3 * 3600)
        y = self.gravador()
        self.assertEqual(len(y.horas()), 1)
        self.assertEqual(len(self.dados.registro("horas").ler()), 1)
        self.assertEqual(len(self.gravador().horas()), 1)   # não consolida duas vezes

    def test_ultimos_minutos_e_horas_para_o_historico(self):
        x = self.gravador()
        for _ in range(75):
            self.minuto(x)
        agora = int(self.r.parede * 1000)
        self.assertEqual(len(x.para_historico("1h", agora)), 59)
        sete = x.para_historico("7d", agora)
        self.assertEqual([r["n"] for r in sete][0], 180)
        self.assertEqual(sum(r["n"] for r in sete), 225)   # a hora fechada e os minutos soltos da atual

    def test_horas_velhas_saem_da_memoria(self):
        velho = {"t": int((self.r.parede - 31 * 86400) * 1000), "n": 1, "rotas": {}}
        novo = dict(velho, t=int((self.r.parede - 2 * 86400) * 1000))
        self.dados.registro("horas").acrescentar(velho, novo, {"torto": 1})
        self.assertEqual([r["t"] for r in self.gravador().horas()], [novo["t"]])


class LeitorCheio(LeitorFalso):
    def __init__(self):
        super().__init__()
        self.estado_disco = "Healthy"
        self.cpu_motor = 0

    def processos(self):
        self.cpu_motor += 10_000_000
        return [{"pid": os.getpid(), "nome": "python.exe", "threads": 9, "cpu": 0, "memoria": 123},
                {"pid": 99999, "nome": "MsMpEng.exe", "threads": 2, "cpu": self.cpu_motor, "memoria": 5}]

    def discos(self):
        return [{"nome": "SSD", "tipo": "SSD", "tamanho": 1, "estado": self.estado_disco, "desgaste": None, "horas": None,
                 "temperatura": None, "erros": None}]

    def energia(self):
        return {"na_tomada": True, "bateria_pct": None, "autonomia_min": None, "nobreak": False}

    def ler_rapido(self):
        return dict(super().ler_rapido(), memoria={"usada": 12, "total": 16})

    def sono_ms(self):
        return 0

    def ouvir_fechamento(self, ao_fechar):
        return lambda: None


class ColetorCompleto(Base):
    def setUp(self):
        super().setUp()
        self.l = LeitorCheio()
        self.c = self.novo()
        (self.pasta / "store.json").write_text('{"rev": 1}', encoding="utf-8")

    def novo(self, **mudar):
        args = dict(leitor=self.l, nucleo=nucleo(), relogio=lambda: self.r.mono, hora=lambda: self.r.parede,
                    pasta=lambda: self.pasta, medidor=self.medidor, dados=self.dados, vida="v1")
        args.update(mudar)
        coletor = mc.Coletor(**args)
        coletor.abrir_registros()
        return coletor

    def voltas(self, n=1, s=1.0):
        for _ in range(n):
            self.c.passo_processos()
            self.c.passo()
            self.c.passo_gravar()
            self.r.anda(s)

    def estado(self):
        return self.c.ao_vivo(0)["estado"]

    def liga(self):
        self.c.passo_lento()
        self.voltas(3)
        return self.estado()

    def test_estado_completo_com_as_chaves_do_contrato(self):
        exemplo = json.loads((HERE / "contrato.json").read_text(encoding="utf-8"))["ao_vivo"]["estado"]
        self.pedido("/api/presence", "POST", aba="aaaaaaaa-1111")
        e = self.liga()
        self.assertEqual(sorted(e), sorted(exemplo))
        for bloco in ("alertas", "hardware", "integridade", "capacidade", "disponibilidade"):
            self.assertIsNotNone(e[bloco], bloco)
            self.assertEqual(sorted(e[bloco]), sorted(exemplo[bloco]), bloco)
        self.assertEqual(sorted(e["processos"][0]), sorted(exemplo["processos"][0]))
        self.assertEqual(sorted(e["integridade"]["store"]), sorted(exemplo["integridade"]["store"]))
        self.assertEqual(sorted(e["disponibilidade"]["dias"][0]), sorted(exemplo["disponibilidade"]["dias"][0]))
        self.assertEqual(e["gargalos"], [])
        json.dumps(e, allow_nan=False)

    def test_processos_hardware_e_integridade(self):
        e = self.liga()
        v = {p["id"]: p for p in e["processos"]}
        self.assertEqual((v["servidor"]["memoria"], v["servidor"]["tendencia"], v["motor"]["tendencia"]),
                         (123, "coletando dados", "parado"))
        self.assertGreater(v["antivirus"]["cpu"], 0)
        self.assertEqual((e["hardware"]["discos"][0]["estado"], e["hardware"]["energia"]["nobreak"]), ("Healthy", False))
        i = e["integridade"]
        self.assertEqual((i["store"]["valido"], i["restauracao"], i["linhas_ruins"], i["logs"]["limite"]), (True, None, 0, 4))
        self.assertGreaterEqual(i["dados"]["arquivos"], 1)
        self.voltas(5)
        self.assertEqual(self.estado()["saude"]["avaliado"], 65)
        self.assertNotIn("estado_disco", [f["id"] for f in e["saude"]["fora"]])
        self.assertNotIn("processos", e["indisponivel"])

    def test_disco_com_aviso_dispara_o_alerta_e_baixa_a_nota(self):
        self.l.estado_disco = "Warning"
        e = self.liga()
        self.assertEqual([a["regra"] for a in e["alertas"]["ativos"]], ["estado_disco"])
        self.assertIn("estado_disco", [p["id"] for p in e["saude"]["perdas"]])
        self.voltas(1)
        self.assertEqual([x["evento"] for x in self.dados.registro("alertas").ler()], ["abriu"])
        self.assertIn("alerta", [x["tipo"] for x in self.estado()["eventos"]])

    def test_hardware_que_falha_fica_indisponivel(self):
        def falha():
            raise OSError("sem permissão")

        self.l.discos = self.l.energia = self.l.processos = falha
        with self.assertLogs(mc.LOG, "ERROR"):
            e = self.liga()
        self.assertIsNone(e["hardware"])
        self.assertIsNone(e["processos"])
        self.assertIn("processos", e["indisponivel"])
        self.assertIn("estado_disco", [f["id"] for f in e["saude"]["fora"]])

    def test_discos_so_a_cada_dez_minutos(self):
        chamadas = []
        original = self.l.discos
        self.l.discos = lambda: chamadas.append(1) or original()
        self.c.passo_lento()
        self.r.anda(599)
        self.c.passo_lento()
        self.assertEqual(len(chamadas), 1)
        self.r.anda(1)
        self.c.passo_lento()
        self.assertEqual(len(chamadas), 2)

    def test_regra_nova_vale_na_hora_e_a_nota_usa_o_limite(self):
        self.liga()
        vista = self.c.regra({"rev": 0, "id": "memoria", "ligada": True, "limite": 50, "duracao_s": 10})
        self.assertEqual(vista["rev"], 1)
        self.voltas(12)
        e = self.estado()
        self.assertEqual([a["regra"] for a in e["alertas"]["ativos"]], ["memoria"])
        self.assertIn("limite 50%", e["saude"]["texto"])
        ident = e["alertas"]["ativos"][0]["id"]
        self.assertTrue(self.c.reconhecer({"id": ident, "rev": 1})["ativos"][0]["reconhecido"])
        with self.assertRaises(d.ErroRegra):
            self.c.reconhecer({"id": ident, "rev": 0})

    def test_regras_ilegiveis_mantem_as_ultimas_e_avisam(self):
        self.liga()
        self.c.regra({"rev": 0, "id": "cpu", "ligada": False})
        (self.pasta / "monitoramento.json").write_text("{quebrado", encoding="utf-8")
        (self.pasta / "monitoramento.json.bak").unlink(missing_ok=True)
        self.c.passo_lento()
        self.voltas(1)
        a = self.estado()["alertas"]
        self.assertIn("ilegível", a["aviso"])
        self.assertFalse(a["regras"][0]["ligada"])
        with self.assertRaises(d.ErroRegra):
            self.c.regra({"rev": 5, "id": "cpu", "ligada": True})

    def test_grava_um_minuto_a_cada_sessenta_segundos(self):
        self.liga()
        self.voltas(61)
        minutos = self.dados.registro("minutos").ler()
        self.assertEqual(len(minutos), 1)
        self.assertGreaterEqual(minutos[0]["n"], 55)
        self.assertEqual((minutos[0]["srv"], minutos[0]["vida"]), (123, "v1"))
        self.assertGreater(minutos[0]["av"], 0)
        tipos = [x["tipo"] for x in self.dados.registro("batimentos").ler()]
        self.assertEqual(tipos, ["inicio", "batimento"])
        d_ = self.estado()["disponibilidade"]
        self.assertEqual((d_["pct"], d_["dias"][-1]["estado"]), (100.0, "no_ar"))

    def test_historico(self):
        self.liga()
        self.voltas(125)
        h = self.c.historico("1h")
        self.assertEqual((h["periodo"], len(h["pontos"])), ("1h", 2))
        self.assertEqual(sorted(h), sorted(list(json.loads((HERE / "contrato.json").read_text(encoding="utf-8"))["historico"])))

    def test_fechar_de_vez_marca_a_parada(self):
        self.liga()
        self.c.parar(final=True)
        self.assertEqual(self.dados.registro("batimentos").ler()[-1]["tipo"], "parada")

    def test_recarregar_nao_marca_parada(self):
        self.liga()
        self.c.parar()
        self.assertEqual([x["tipo"] for x in self.dados.registro("batimentos").ler()], ["inicio"])

    def test_quatro_threads_e_nenhuma_sobra(self):
        c_ = mc.Coletor(leitor=self.l, nucleo=nucleo(), pasta=lambda: self.pasta, medidor=Medidor(), dados=self.dados,
                        intervalo=0.01, intervalo_lento=0.01, vida="v2")
        self.addCleanup(c_.parar)
        c_.iniciar()
        nomes = sorted(t.name for t in threading.enumerate() if t.name.startswith("monitoramento-"))
        self.assertEqual(nomes, ["monitoramento-gravador", "monitoramento-lento", "monitoramento-processos", "monitoramento-rapido"])
        fim = time.monotonic() + 5
        while not c_.ao_vivo(0)["estado"]["processos"]:
            self.assertLess(time.monotonic(), fim)
            time.sleep(0.02)
        c_.parar()
        self.assertEqual([t for t in threading.enumerate() if t.name.startswith("monitoramento-")], [])


if __name__ == "__main__":
    unittest.main()

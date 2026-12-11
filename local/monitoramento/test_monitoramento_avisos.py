"""Alertas em funcionamento (disparar, reconhecer, encerrar, histórico), gargalos e as agregações do histórico."""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
import monitoramento_avisos as av  # noqa: E402
import monitoramento_calc as c  # noqa: E402


def regras(**mudar):
    out = {r["id"]: {"ligada": True, "limite": r["limite"], "duracao_s": r["duracao_s"], "_rv": 0} for r in c.REGRAS}
    for ident, campos in mudar.items():
        out[ident].update(campos)
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.t = [1_796_000_000.0]
        self.a = av.Avisos(hora=lambda: self.t[0], vida="v1")
        self.r = regras()

    def passa(self, s=1, **valores):
        self.t[0] += s
        self.a.passo(valores, self.r)

    def ativos(self):
        return self.a.vista(0, self.r, "")["ativos"]


class Alertas(Base):
    def test_dispara_com_texto_e_encerra_com_historico(self):
        self.passa(memoria=95)
        self.assertEqual(self.ativos(), [])
        self.passa(60, memoria=95)
        (x,) = self.ativos()
        self.assertEqual((x["regra"], x["nivel"], x["titulo"], x["reconhecido"], x["sem_leitura"]),
                         ("memoria", "ruim", "Memória alta", False, False))
        self.assertEqual(x["texto"], "95% agora · regra: acima de 90% por 1 min")
        self.assertEqual(x["desde"], int(self.t[0] * 1000))
        desde = x["desde"]
        self.passa(memoria=50)
        self.passa(60, memoria=50)
        self.assertEqual(self.ativos(), [])
        self.assertEqual(self.a.vista(0, self.r, "")["historico"], [
            {"regra": "memoria", "titulo": "Memória alta", "de": desde, "ate": int(self.t[0] * 1000), "motivo": "voltou ao normal"}])
        linhas = self.a.colher()
        self.assertEqual([x["evento"] for x in linhas], ["abriu", "fechou"])
        self.assertEqual(linhas[0]["id"], linhas[1]["id"])
        self.assertEqual(self.a.colher(), [])

    def test_usa_o_limite_e_a_duracao_da_regra(self):
        self.r = regras(memoria={"limite": 60, "duracao_s": 10})
        self.passa(memoria=61)
        self.passa(10, memoria=61)
        self.assertEqual(self.ativos()[0]["texto"], "61% agora · regra: acima de 60% por 10 s")
        self.passa(memoria=57)          # saída proporcional: 60 × 85/90 = 56,7
        self.passa(60, memoria=57)
        self.assertTrue(self.ativos())
        self.passa(memoria=56)
        self.passa(60, memoria=56)
        self.assertEqual(self.ativos(), [])

    def test_sim_ou_nao_dispara_e_sai_na_hora(self):
        self.passa(backup=1, estado_disco=0)
        self.assertEqual([x["regra"] for x in self.ativos()], ["backup"])
        self.passa(backup=0)
        self.assertEqual(self.ativos(), [])

    def test_sem_leitura_fica_marcado(self):
        self.passa(backup=1)
        self.passa(backup=None)
        self.assertTrue(self.ativos()[0]["sem_leitura"])
        self.passa()   # valor nem veio
        self.assertEqual(len(self.ativos()), 1)

    def test_desligar_a_regra_encerra(self):
        self.passa(backup=1)
        self.r = regras(backup={"ligada": False})
        self.passa(backup=1)
        v = self.a.vista(0, self.r, "")
        self.assertEqual((v["ativos"], v["historico"][0]["motivo"]), ([], "regra desligada"))
        self.r = regras()
        self.passa(backup=1)
        self.assertEqual(len(self.ativos()), 1)   # dispara de novo, com outro número

    def test_reconhecer_vale_so_para_aquele_disparo(self):
        self.passa(backup=1)
        ident = self.ativos()[0]["id"]
        self.a.reconhecer(ident, 0, self.r)
        self.assertTrue(self.ativos()[0]["reconhecido"])
        self.passa(backup=0)
        self.passa(backup=1)
        novo = self.ativos()[0]
        self.assertEqual((novo["reconhecido"], novo["id"] == ident), (False, False))

    def test_reconhecer_inexistente_ou_com_revisao_velha(self):
        self.passa(backup=1)
        ident = self.ativos()[0]["id"]
        for alvo, rev, status in (("v1-999", 0, 404), (None, 0, 404), (["x"], 0, 404), (ident, None, 409), (ident, True, 409)):
            with self.assertRaises(av.ErroRegra) as e:
                self.a.reconhecer(alvo, rev, self.r)
            self.assertEqual(e.exception.status, status, (alvo, rev))
        self.r = regras(backup={"_rv": 3})
        self.assertRaises(av.ErroRegra, self.a.reconhecer, ident, 2, self.r)
        self.a.reconhecer(ident, 3, self.r)

    def test_vista_das_regras(self):
        v = self.a.vista(7, regras(cpu={"ligada": False}), "arquivo ruim")
        self.assertEqual((v["rev"], v["aviso"], [x["id"] for x in v["regras"]]), (7, "arquivo ruim", [r["id"] for r in c.REGRAS]))
        self.assertEqual(v["regras"][0], {"id": "cpu", "nome": "Processador acima do limite", "ligada": False, "limite": 85,
                                          "duracao_s": 300, "min": 50, "max": 100, "som": False})

    def test_historico_do_arquivo_e_abertos_de_antes(self):
        antigas = [
            {"evento": "abriu", "id": "v0-1", "regra": "cpu", "titulo": "Processador alto", "t": 1000},
            {"evento": "fechou", "id": "v0-1", "t": 2000, "motivo": "voltou ao normal"},
            {"evento": "abriu", "id": "v0-2", "regra": "disco", "titulo": "Disco quase cheio", "t": 3000},
            {"evento": "abriu", "id": "v1-9", "regra": "backup", "titulo": "Backup com problema", "t": 4000},
            {"evento": "fechou", "id": "sumido", "t": 5000, "motivo": "x"}, {"torto": 1}]
        self.a.carregar(antigas)
        h = self.a.vista(0, self.r, "")["historico"]
        self.assertEqual([(x["regra"], x["de"], x["motivo"]) for x in h],
                         [("backup", 4000, "monitoramento recarregado"), ("disco", 3000, "servidor reiniciado"),
                          ("cpu", 1000, "voltou ao normal")])
        self.assertEqual([(x["id"], x["motivo"]) for x in self.a.colher()],
                         [("v0-2", "servidor reiniciado"), ("v1-9", "monitoramento recarregado")])
        self.passa(backup=1)
        self.assertNotIn(self.ativos()[0]["id"], ("v1-9",))

    def test_historico_curto(self):
        for _ in range(30):
            self.passa(backup=1)
            self.passa(backup=0)
        self.assertEqual(len(self.a.vista(0, self.r, "")["historico"]), 10)


def achado(impacto):
    return {"titulo": "T%d" % impacto, "medida": "m", "texto": "x", "sugestao": "s", "nivel": "atencao", "impacto": impacto}


class Gargalos(Base):
    def ver(self, s=1, **achados):
        self.t[0] += s
        return self.a.gargalos(achados)

    def test_so_aparece_quando_dispara_e_em_ordem_de_impacto(self):
        self.assertEqual(self.ver(sinal=False, disco=None), [])
        r = self.ver(sinal=achado(10), disco=achado(80))
        self.assertEqual([(x["id"], x["impacto"]) for x in r], [("disco", 80), ("sinal", 10)])
        self.assertEqual(sorted(r[0]), ["desde", "id", "impacto", "medida", "nivel", "sugestao", "texto", "titulo"])

    def test_encaixe_precisa_de_trinta_segundos(self):
        self.assertEqual(self.ver(encaixe=achado(5)), [])
        self.assertEqual(self.ver(29, encaixe=achado(5)), [])
        self.assertEqual(len(self.ver(1, encaixe=achado(5))), 1)

    def test_some_depois_de_um_minuto_normal_e_fica_sem_dado(self):
        primeiro = self.ver(sinal=achado(10))[0]["desde"]
        self.assertEqual(len(self.ver(sinal=False)), 1)
        self.assertEqual(len(self.ver(59, sinal=False)), 1)
        self.assertEqual(self.ver(1, sinal=False), [])
        self.ver(sinal=achado(10))
        r = self.ver(3600, sinal=None)
        self.assertEqual(len(r), 1)   # sem dado não encerra; mostra a última evidência
        self.assertNotEqual(r[0]["desde"], primeiro)


def amostra(t, cpu=10.0, mem=50, rede=100.0, disco=5.0, telas=1):
    return {"t": t, "cpu": cpu, "mem": None if mem is None else {"usada": mem, "total": 100},
            "rede": None if rede is None else {"in": rede, "out": rede / 2},
            "disco": None if disco is None else {"le": disco, "grava": disco * 2, "fila": 0}, "telas": telas}


class Agregados(unittest.TestCase):
    def test_media_e_pico_ignorando_o_que_falta(self):
        r = c.agregar_amostras([amostra(1, 10, 50, 100, 5, 1), amostra(2, 30, 70, 300, 15, 4), amostra(3, None, None, None, None, None)])
        self.assertEqual(r, {"n": 3, "cpu": [20.0, 30.0], "mem": [60.0, 70.0], "rede_in": [200.0, 300.0],
                             "rede_out": [100.0, 150.0], "disco_le": [10.0, 15.0], "disco_grava": [20.0, 30.0], "telas": 4})
        vazio = c.agregar_amostras([])
        self.assertEqual((vazio["n"], vazio["cpu"], vazio["telas"]), (0, None, None))

    def reg(self, t, n, cpu, pico, hist, erros=0, **mudar):
        base = {"t": t, "vida": "a", "n": n, "cpu": [cpu, pico], "mem": [50.0, 60.0], "rede_in": None, "rede_out": None,
                "disco_le": None, "disco_grava": None, "telas": 2, "req": sum(hist.values()), "erros": erros,
                "rotas": {"GET /api/eu": [hist, sum(hist.values()), erros]}, "api": [100.0, sum(hist.values())],
                "srv": 100, "disco": [10, 100], "av": None, "store_lento": False}
        base.update(mudar)
        return base

    def test_juntar_pondera_pela_quantidade(self):
        a = self.reg(0, 60, 10.0, 40.0, {3: 2}, srv=100, av=5.0)
        b = self.reg(60000, 20, 50.0, 90.0, {3: 1, 9: 4}, erros=1, telas=5, srv=200, disco=[20, 100], av=12.0, store_lento=True)
        j = c.juntar([a, b], 0)
        self.assertEqual((j["t"], j["n"], j["cpu"], j["telas"], j["req"], j["erros"]), (0, 80, [20.0, 90.0], 5, 7, 1))
        self.assertEqual(j["rotas"]["GET /api/eu"], [{3: 3, 9: 4}, 7, 1])
        self.assertEqual((j["api"], j["srv"], j["disco"], j["av"], j["store_lento"], j["rede_in"]),
                         ([200.0, 7], 125.0, [20, 100], 12.0, True, None))

    def test_chaves_de_texto_do_arquivo_viram_numeros(self):
        a = self.reg(0, 1, 1.0, 1.0, {3: 1})
        a["rotas"] = {"GET /api/eu": [{"3": 1}, 1, 0]}
        self.assertEqual(c.juntar([a, a], 0)["rotas"]["GET /api/eu"][0], {3: 2})

    def test_ponto_com_percentis_so_da_api_rapida(self):
        a = self.reg(0, 60, 10.0, 40.0, {3: 30})
        a["rotas"]["POST /api/dwg"] = [{60: 50}, 50, 0]
        p = c.ponto(a)
        self.assertEqual(sorted(p), sorted(["t", "cpu", "mem", "rede_in", "rede_out", "disco_le", "disco_grava", "telas",
                                            "p50", "p95", "p99", "n", "erros"]))
        self.assertEqual((p["p50"], p["p95"], p["p99"]), (c.FAIXAS[3],) * 3)
        poucos = c.ponto(self.reg(0, 60, 10.0, 40.0, {3: 19}))
        self.assertIsNone(poucos["p95"])

    def test_historico_por_periodo(self):
        agora = 10_000_000_000
        minuto = [self.reg(agora - i * 60000, 60, 10.0, 20.0 + (i == 3) * 50, {3: 5}) for i in range(100, 0, -1)]
        h = c.historico("1h", minuto, agora)
        self.assertEqual((h["v"], h["periodo"], h["passo_s"], h["de"], h["ate"], len(h["pontos"])), (1, "1h", 60, agora - 3600000, agora, 60))
        self.assertEqual(h["nucleo"], {"pico": 70.0, "media": 10.0})
        self.assertEqual(h["lacunas"], [])
        self.assertEqual(h["rotas"][0]["rota"], "/api/eu")
        self.assertEqual((h["rotas"][0]["n"], h["rotas"][0]["por_min"]), (300, 5.0))
        dia = c.historico("24h", minuto, agora)
        self.assertEqual(dia["passo_s"], 300)
        self.assertLessEqual(len(dia["pontos"]), 22)
        self.assertEqual(sum(1 for _ in dia["pontos"]), len({p["t"] for p in dia["pontos"]}))
        self.assertEqual(dia["lacunas"], [[agora - 86400000, dia["pontos"][0]["t"]]])

    def test_lacuna_no_meio_e_periodo_vazio(self):
        agora = 10_000_000_000
        regs = [self.reg(agora - 3600000, 60, 1.0, 1.0, {3: 1}), self.reg(agora - 60000, 60, 1.0, 1.0, {3: 1})]
        h = c.historico("1h", regs, agora)
        self.assertEqual(h["lacunas"], [[agora - 3600000 + 60000, agora - 60000]])
        v = c.historico("7d", [], agora)
        self.assertEqual((v["pontos"], v["rotas"], v["nucleo"], v["passo_s"]), ([], [], {"pico": None, "media": None}, 3600))
        self.assertEqual(v["lacunas"], [[v["de"], agora]])

    def test_registro_fora_de_ordem_entra_no_ponto_dele(self):
        agora = 10_000_200_000   # múltiplo de 300 s: o primeiro grupo de 5 min começa certinho
        t = agora - 900_000
        regs = [self.reg(t, 60, 10.0, 10.0, {3: 20}), self.reg(t + 300_000, 60, 50.0, 50.0, {3: 5}),
                self.reg(t + 60_000, 60, 30.0, 90.0, {9: 20})]   # o relógio voltou
        h = c.historico("24h", iter(regs), agora)
        self.assertEqual([(p["t"], p["cpu"], p["n"], p["p95"]) for p in h["pontos"]],
                         [(t, [20.0, 90.0], 40, c.FAIXAS[9]), (t + 300_000, [50.0, 50.0], 5, None)])
        self.assertEqual((h["rotas"][0]["n"], h["rotas"][0]["por_min"], h["nucleo"]), (45, 15.0, {"pico": 90.0, "media": 35.0}))

    def test_periodos_conhecidos(self):
        self.assertEqual(list(c.PERIODOS), ["15min", "1h", "24h", "7d"])


class SaudeComRegras(unittest.TestCase):
    def test_limite_da_regra_muda_a_nota(self):
        e = {"cpu": 50.0, "memoria": 10.0, "disco": {"nome": "C:", "pct": 10.0}, "backup": "ok"}
        s = c.saude(e, dict(c.LIMITES, cpu=50.0))
        self.assertEqual([(p["id"], p["pontos"]) for p in s["perdas"]], [("cpu", 20.0)])
        self.assertIn("limite 50%", s["texto"])

    def test_estado_dos_discos(self):
        for estado, pontos in (("Healthy", None), ("Warning", 5.0), ("Unhealthy", 10.0)):
            s = c.saude({"cpu": 1.0, "memoria": 1.0, "disco": {"nome": "C:", "pct": 1.0}, "backup": "ok", "estado_disco": estado})
            self.assertEqual(s["avaliado"], 75)
            self.assertEqual([p["pontos"] for p in s["perdas"]], [] if pontos is None else [pontos], estado)
        self.assertIn("disco com aviso", s["texto"])

    def test_pior_estado(self):
        self.assertEqual(c.pior_disco([{"estado": "Healthy"}, {"estado": "Warning"}]), "Warning")
        self.assertEqual(c.pior_disco([{"estado": "Warning"}, {"estado": "Unhealthy"}]), "Unhealthy")
        self.assertEqual(c.pior_disco([{"estado": "Healthy"}, {"estado": ""}]), "Healthy")
        for nada in ([], [{"estado": ""}], None):
            self.assertIsNone(c.pior_disco(nada))

    def test_pecas_com_o_limite_da_regra(self):
        p = {x["id"]: x["nivel"] for x in c.pecas(None, None, None, 120.0, 90.0, limite_api=100.0)}
        self.assertEqual((p["servidor"], p["store"]), ("atencao", "ok"))


if __name__ == "__main__":
    unittest.main()

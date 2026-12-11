"""Cálculos puros do Monitoramento: taxas pelo intervalo medido, saúde, estado do backup e peças."""

import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import monitoramento_calc as c  # noqa: E402


class Cpu(unittest.TestCase):
    def test_um_menos_ocioso_sobre_total(self):
        self.assertEqual(c.cpu_pct((100, 1000), (900, 2000)), 20.0)
        self.assertEqual(c.cpu_pct((0, 0), (0, 1000)), 100.0)
        self.assertEqual(c.cpu_pct((0, 0), (1000, 1000)), 0.0)

    def test_uma_casa(self):
        self.assertEqual(c.cpu_pct((0, 0), (2, 3)), 33.3)

    def test_sem_base_ou_contador_que_voltou(self):
        for antes, agora in ((None, (1, 2)), ((1, 2), None), ((5, 10), (5, 10)), ((5, 10), (6, 9)),
                             ((5, 10), (4, 20)), ((0, 10), (20, 20))):
            self.assertIsNone(c.cpu_pct(antes, agora), (antes, agora))

    def test_nucleos(self):
        self.assertEqual(c.nucleos_pct([(0, 0), (0, 0)], [(50, 100), (100, 100)]), [50.0, 0.0])
        self.assertEqual(c.nucleos_pct([(0, 0), (9, 9)], [(50, 100), (9, 9)]), [50.0, None])

    def test_nucleos_sem_base_ou_quantidade_diferente(self):
        for antes, agora in ((None, [(1, 2)]), ([(1, 2)], None), ([(1, 2)], [(1, 3), (1, 3)]), ([], [])):
            self.assertIsNone(c.nucleos_pct(antes, agora), (antes, agora))


class Taxas(unittest.TestCase):
    def test_pelo_intervalo_medido(self):
        self.assertEqual(c.taxa(1000, 4000, 1.5), 2000.0)
        self.assertEqual(c.taxa(7, 7, 1.0), 0.0)

    def test_limites_do_intervalo(self):
        self.assertEqual(c.taxa(0, 10, 0.2), 50.0)
        self.assertEqual(c.taxa(0, 10, 10.0), 1.0)
        for dt in (0.19, 10.01, 0, -1, None):
            self.assertIsNone(c.taxa(0, 10, dt), dt)

    def test_sem_base_ou_contador_zerado(self):
        for antes, agora in ((None, 1), (1, None), (10, 9)):
            self.assertIsNone(c.taxa(antes, agora, 1.0), (antes, agora))

    def test_rede_soma_as_placas_que_continuam(self):
        antes = {"a": (100, 10), "b": (200, 20), "saiu": (5, 5)}
        agora = {"a": (300, 30), "b": (700, 50), "nova": (999, 999)}
        self.assertEqual(c.taxa_rede(antes, agora, 2.0), {"in": 350.0, "out": 25.0})

    def test_rede_placa_com_contador_zerado_fica_fora(self):
        antes = {"a": (100, 10), "b": (200, 20)}
        agora = {"a": (50, 90), "b": (300, 40)}
        self.assertEqual(c.taxa_rede(antes, agora, 1.0), {"in": 100.0, "out": 20.0})
        self.assertIsNone(c.taxa_rede({"a": (100, 10)}, {"a": (50, 90)}, 1.0))
        self.assertIsNone(c.taxa_rede({"a": (100, 10)}, {"a": (150, 5)}, 1.0))

    def test_rede_sem_base(self):
        for antes, agora, dt in ((None, {}, 1), ({}, None, 1), ({"a": (1, 1)}, {"b": (1, 1)}, 1),
                                 ({}, {}, 1), ({"a": (1, 1)}, {"a": (2, 2)}, 11)):
            self.assertIsNone(c.taxa_rede(antes, agora, dt), (antes, agora, dt))

    def test_disco(self):
        antes = {"le": 1000, "grava": 2000, "fila": 9}
        agora = {"le": 3000, "grava": 2500, "fila": 2}
        self.assertEqual(c.taxa_disco(antes, agora, 2.0), {"le": 1000.0, "grava": 250.0, "fila": 2})

    def test_disco_sem_base_mantem_a_fila_atual(self):
        agora = {"le": 1, "grava": 1, "fila": 3}
        self.assertEqual(c.taxa_disco(None, agora, 1.0), {"le": None, "grava": None, "fila": 3})
        self.assertEqual(c.taxa_disco({"le": 0, "grava": 9}, agora, 1.0), {"le": 1.0, "grava": None, "fila": 3})
        self.assertIsNone(c.taxa_disco(agora, None, 1.0))

    def test_porcentagem(self):
        self.assertEqual(c.pct(1, 4), 25.0)
        for usada, total in ((None, 4), (1, None), (1, 0)):
            self.assertIsNone(c.pct(usada, total))

    def test_media_da_cpu_no_ultimo_minuto(self):
        agora = 100_000
        amostras = [{"t": agora - 60_000, "cpu": 100.0}, {"t": agora - 59_999, "cpu": 10.0}]
        amostras += [{"t": agora - i * 1000, "cpu": 20.0} for i in range(4)]
        amostras.append({"t": agora, "cpu": None})
        self.assertEqual(c.media_cpu(amostras, agora), 18.0)

    def test_media_precisa_de_cinco_leituras(self):
        quatro = [{"t": 1000 * i, "cpu": 50.0} for i in range(4)]
        self.assertIsNone(c.media_cpu(quatro, 4000))
        self.assertEqual(c.media_cpu(quatro + [{"t": 4000, "cpu": 50.0}], 4000), 50.0)


def entradas(**mudar):
    base = {"cpu": 10.0, "memoria": 10.0, "disco": {"nome": "C:", "pct": 10.0}, "backup": "ok"}
    base.update(mudar)
    return base


class Saude(unittest.TestCase):
    def test_tudo_folgado(self):
        s = c.saude(entradas())
        self.assertEqual((s["nota"], s["avaliado"], s["perdas"]), (100, 65, []))
        self.assertEqual(s["titulo"], "Estável. Tudo respondendo.")
        self.assertEqual(s["texto"], "Nenhuma das medidas avaliadas passou de 80% do limite.")
        self.assertEqual([f["id"] for f in s["fora"]], ["api", "estado_disco", "sinal"])

    def test_desconto_comeca_em_80_por_cento_do_limite(self):
        self.assertEqual(c.saude(entradas(cpu=68.0))["perdas"], [])
        meio = c.saude(entradas(cpu=76.5))
        self.assertEqual([(p["id"], p["pontos"]) for p in meio["perdas"]], [("cpu", 10.0)])
        self.assertEqual(meio["nota"], 85)
        self.assertEqual(meio["titulo"], "Estável. Atenção a: processador.")
        self.assertIn("Processador em 77%", meio["texto"])
        for valor in (85.0, 100.0):
            self.assertEqual(c.saude(entradas(cpu=valor))["perdas"][0]["pontos"], 20.0)

    def test_limites_de_memoria_e_disco(self):
        s = c.saude(entradas(memoria=81.0, disco={"nome": "D:", "pct": 90.0}))
        self.assertEqual([(p["id"], p["pontos"]) for p in s["perdas"]], [("disco", 15.0), ("memoria", 10.0)])
        self.assertIn("Disco D: 90% cheio", s["perdas"][0]["texto"])
        self.assertIn("Memória em 81%", s["perdas"][1]["texto"])
        self.assertEqual(c.saude(entradas(memoria=72.0))["perdas"], [])

    def test_backup(self):
        for estado, trecho in (("falhou", "falhou"), ("atrasado", "atrasado")):
            s = c.saude(entradas(backup=estado))
            self.assertEqual([(p["id"], p["pontos"]) for p in s["perdas"]], [("backup", 10.0)])
            self.assertIn(trecho, s["texto"])
        desligado = c.saude(entradas(backup="desligado"))
        self.assertEqual((desligado["avaliado"], desligado["perdas"]), (55, []))
        self.assertIn("desligado", next(f for f in desligado["fora"] if f["id"] == "backup")["motivo"])

    def test_faixas_do_titulo(self):
        # perdas de 15 pontos em 65: 77 -> ponto de atenção
        atencao = c.saude(entradas(disco={"nome": "C:", "pct": 95.0}))
        self.assertEqual((atencao["nota"], atencao["titulo"]), (77, "Estável, com ponto de atenção."))
        ruim = c.saude(entradas(cpu=99.0, memoria=99.0))
        self.assertEqual((ruim["nota"], ruim["titulo"]), (38, "Sobrecarregado agora."))

    def test_corte_exato_das_faixas(self):
        self.assertEqual(c.titulo(85, []), "Estável. Tudo respondendo.")
        self.assertEqual(c.titulo(84, []), "Estável, com ponto de atenção.")
        self.assertEqual(c.titulo(70, []), "Estável, com ponto de atenção.")
        self.assertEqual(c.titulo(69, []), "Sobrecarregado agora.")
        self.assertEqual(c.titulo(None, []), "Coletando dados.")

    def test_arredonda_metade_para_cima(self):
        self.assertEqual(c.nota(0.75, 50), 99)   # 98,5; o round() do Python daria 98
        self.assertEqual(c.nota(0.0, 50), 100)
        self.assertEqual(c.nota(50.0, 50), 0)
        self.assertIsNone(c.nota(0.0, 49))

    def test_sem_nota_abaixo_de_50_pontos(self):
        s = c.saude(entradas(cpu=None, backup="desligado"))
        self.assertEqual((s["nota"], s["avaliado"], s["titulo"]), (None, 35, "Coletando dados."))
        self.assertEqual(s["texto"], "Faltam leituras para dar a nota.")
        exato = c.saude(entradas(disco=None, backup="ok"))
        self.assertEqual((exato["avaliado"], exato["nota"]), (50, 100))

    def test_item_sem_dado_vai_para_fora_com_motivo(self):
        s = c.saude({"cpu": None, "memoria": None, "disco": None, "backup": None})
        self.assertEqual(s["avaliado"], 0)
        self.assertEqual([f["id"] for f in s["fora"]], ["cpu", "memoria", "api", "disco", "backup", "estado_disco", "sinal"])
        self.assertTrue(all(f["motivo"] for f in s["fora"]))


def resumo(**mudar):
    base = {"auto": True, "intervalo_h": 24, "ultimo": None,
            "recente": {"data": "2026-12-01T03:00:00", "bytes": 1, "sem_fiscal": False}}
    base.update(mudar)
    return base


def em(texto):
    return time.mktime(time.strptime(texto, "%Y-%m-%dT%H:%M:%S"))


class Backup(unittest.TestCase):
    def test_em_dia_ate_o_intervalo_mais_uma_hora(self):
        self.assertEqual(c.estado_backup(resumo(), em("2026-12-02T04:00:00")), "ok")
        self.assertEqual(c.estado_backup(resumo(), em("2026-12-02T04:00:01")), "atrasado")

    def test_falha_vale_mais_que_a_data(self):
        r = resumo(ultimo={"quando": "2026-12-01T05:00:00", "ok": False})
        self.assertEqual(c.estado_backup(r, em("2026-12-01T06:00:00")), "falhou")
        r["ultimo"]["ok"] = True
        self.assertEqual(c.estado_backup(r, em("2026-12-01T06:00:00")), "ok")

    def test_desligado_sem_copia_e_sem_leitura(self):
        self.assertEqual(c.estado_backup(resumo(auto=False, ultimo={"ok": False}), 0), "desligado")
        self.assertEqual(c.estado_backup(resumo(recente=None), 0), "atrasado")
        self.assertIsNone(c.estado_backup(None, 0))


class Pecas(unittest.TestCase):
    def ver(self, motor=None, dwgconv=None, backup=None):
        return {p["id"]: (p["valor"], p["nivel"]) for p in c.pecas(motor, dwgconv, backup)}

    def test_ordem_e_servidor(self):
        lista = c.pecas(None, None, None)
        self.assertEqual([p["id"] for p in lista], ["servidor", "motor", "store", "dwgconv", "backup"])
        self.assertEqual((lista[0]["nome"], lista[0]["valor"]), ("server.py", "no ar"))

    def test_sem_leitura(self):
        v = self.ver()
        for chave in ("motor", "store", "dwgconv", "backup"):
            self.assertEqual(v[chave], ("—", "neutro"), chave)

    def test_motor(self):
        self.assertEqual(self.ver(motor={"disponivel": False, "rodando": []})["motor"], ("não encontrado", "ruim"))
        self.assertEqual(self.ver(motor={"disponivel": True, "rodando": [{}]})["motor"], ("ocupado", "atencao"))
        self.assertEqual(self.ver(motor={"disponivel": True, "rodando": []})["motor"], ("livre", "ok"))
        self.assertEqual(self.ver(motor={"disponivel": None, "rodando": []})["motor"], ("—", "neutro"))
        self.assertEqual(self.ver(motor={"disponivel": None, "rodando": [{}]})["motor"], ("ocupado", "atencao"))

    def test_dwgconv_e_backup(self):
        self.assertEqual(self.ver(dwgconv=True)["dwgconv"], ("pronto", "ok"))
        self.assertEqual(self.ver(dwgconv=False)["dwgconv"], ("ausente", "atencao"))
        esperado = {"ok": "ok", "falhou": "ruim", "atrasado": "atencao", "desligado": "neutro"}
        for estado, nivel in esperado.items():
            self.assertEqual(self.ver(backup=estado)["backup"], (estado, nivel))

    def test_tempo_de_resposta(self):
        def ver(**kw):
            return {p["id"]: (p["valor"], p["nivel"]) for p in c.pecas(None, None, None, **kw)}

        self.assertEqual(ver(p95_api=11.2, p95_store=84.0)["servidor"], ("p95 12 ms", "ok"))
        self.assertEqual(ver(p95_api=11.2, p95_store=84.0)["store"], ("p95 84 ms", "ok"))
        self.assertEqual(ver(p95_api=300.0, p95_store=300.0)["servidor"], ("p95 300 ms", "ok"))
        self.assertEqual(ver(p95_api=300.5, p95_store=2150.0)["servidor"], ("p95 301 ms", "atencao"))
        self.assertEqual(ver(p95_store=2150.0)["store"], ("p95 2,1 s", "atencao"))


class Percentis(unittest.TestCase):
    def hist(self, valores):
        h = {}
        for v in valores:
            h[c.faixa(v)] = h.get(c.faixa(v), 0) + 1
        return h

    def test_faixas_em_progressao_de_um_e_quinze(self):
        self.assertEqual((c.FAIXAS[0], c.FAIXAS[-1]), (0.5, 120000.0))
        for a, b in zip(c.FAIXAS, c.FAIXAS[1:]):
            self.assertTrue(1.0 < b / a <= 1.15 + 1e-9, (a, b))

    def test_nunca_abaixo_do_real_e_ate_quinze_por_cento_acima(self):
        for v in (0.6, 1.0, 7.3, 84.0, 299.0, 300.0, 301.0, 4321.0, 119999.0, 120000.0):
            achado = c.percentil(self.hist([v]), 95)
            self.assertGreaterEqual(achado, v)
            self.assertLessEqual(achado, v * 1.15 + 1e-9)

    def test_bordas(self):
        self.assertEqual(c.faixa(0), 0)
        self.assertEqual(c.faixa(0.5), 0)
        self.assertEqual(c.faixa(0.5000001), 1)
        self.assertEqual(c.faixa(c.FAIXAS[10]), 10)
        self.assertEqual(c.percentil(self.hist([0.01]), 50), 0.5)
        self.assertEqual(c.percentil(self.hist([120000.5]), 50), c.ACIMA)
        self.assertGreater(c.ACIMA, 120000)

    def test_posicao_do_percentil(self):
        h = self.hist([1.0] * 19 + [1000.0])
        self.assertLess(c.percentil(h, 95), 2)        # o 19º de 20
        self.assertGreaterEqual(c.percentil(h, 96), 1000)
        self.assertGreaterEqual(c.percentil(h, 100), 1000)
        self.assertLess(c.percentil(h, 1), 2)
        meio = self.hist([10.0, 20.0, 30.0, 40.0])
        self.assertTrue(20 <= c.percentil(meio, 50) <= 23)

    def test_vazio(self):
        self.assertIsNone(c.percentil({}, 95))

    def test_percentil_de_valores_soltos(self):
        valores = [float(v) for v in range(20, 0, -1)]
        self.assertEqual(c.percentil_dos(valores, 95), 19.0)
        self.assertEqual(c.percentil_dos(valores, 100), 20.0)
        self.assertEqual(c.percentil_dos(valores, 1), 1.0)
        self.assertEqual(c.percentil_dos([7.0], 95), 7.0)
        self.assertIsNone(c.percentil_dos([], 95))


class Rotas(unittest.TestCase):
    def test_conhecidas_ficam_como_sao(self):
        for r in ("/", "/app.js", "/api/store", "/api/presence", "/api/login", "/api/nest/start", "/api/backup/agora",
                  "/api/usuarios/criar", "/api/dxf-dwg"):
            self.assertEqual(c.rota(r, 200), r)
            self.assertEqual(c.rota(r, 404), r)

    def test_identificadores_saem_do_nome(self):
        casos = {"/api/nest/poll/abc123": "/api/nest/poll/:id", "/api/nest/stop/ff00": "/api/nest/stop/:id",
                 "/api/project/p_1": "/api/project/:id", "/api/product/x/delete": "/api/product/:id/delete",
                 "/api/local/demandas": "/api/local/demandas",
                 "/api/local/demandas/demanda/criar": "/api/local/demandas/demanda/criar",
                 "/api/local/producao/fila/abc123": "/api/local/producao/fila/:id",
                 "/api/local/producao/chapa/x9/ver": "/api/local/producao/chapa/:id",
                 "/api/local/indicadores/painel/2026-01-01/2026-01-31/-/-": "/api/local/indicadores/painel/:id",
                 "/api/local/fiscal/aa/bb/cc/dd": "/api/local/fiscal/aa/bb/:id",
                 "/api/local/fiscal/Joao%20Silva": "/api/local/fiscal/:id",
                 "/local/fiscal/fiscal.js": "/local/fiscal/:arquivo"}
        for caminho, esperado in casos.items():
            self.assertEqual(c.rota(caminho, 200), esperado, caminho)

    def test_o_resto_vira_outras(self):
        for caminho, status in (("/etc/passwd", 404), ("/api/inventada", 200), ("/api/nest/poll/", 200),
                                ("/api/nest/poll/a/b", 200), ("/api/local/xyz/listar", 404), ("/local/xyz/a.js", 404),
                                ("/api/local/../x", 200), ("/local/fiscal/a/b.js", 200), ("", 400),
                                ("/api/local/" + "m" * 21, 200), ("/api/project/a/b", 200)):
            self.assertEqual(c.rota(caminho, status), "outras", caminho)

    def test_quais_contam_no_tempo_da_api(self):
        for r in ("/api/store", "/api/nest/poll/:id", "/api/local/demandas", "/api/presence"):
            self.assertTrue(c.conta_na_api(r), r)
        for r in ("/api/dwg", "/api/cdr", "/api/eps", "/api/dxf-dwg", "/api/nest/start", "/api/login", "/api/backup",
                  "/api/backup/restaurar", "/app.js", "/local/fiscal/:arquivo", "outras"):
            self.assertFalse(c.conta_na_api(r), r)


class Sinal(unittest.TestCase):
    def test_batimentos_que_faltaram(self):
        casos = {0: 0, 5: 0, 9.99: 0, 10: 1, 12.4: 1, 12.5: 2, 20: 3, 60: 11, 60.01: 0, 3600: 0}
        for intervalo, esperado in casos.items():
            self.assertEqual(c.faltas(intervalo), esperado, intervalo)

    def test_perda(self):
        self.assertEqual(c.perda(1, 3), 25.0)
        self.assertEqual(c.perda(0, 9), 0.0)
        self.assertIsNone(c.perda(0, 0))

    def test_aparelho_pelo_navegador(self):
        casos = {"Mozilla/5.0 (iPhone; CPU iPhone OS)": "iPhone", "Mozilla/5.0 (iPad; CPU OS)": "iPad",
                 "Mozilla/5.0 (Linux; Android 14) Mobile Safari": "celular Android",
                 "Mozilla/5.0 (Linux; Android 14) Safari": "tablet Android",
                 "Mozilla/5.0 (Windows NT 10.0)": "computador Windows", "Mozilla/5.0 (Macintosh; Intel)": "Mac",
                 "Mozilla/5.0 (X11; Linux x86_64)": "computador Linux", "curl/8": "aparelho", "": "aparelho"}
        for ua, nome in casos.items():
            self.assertEqual(c.aparelho(ua), nome, ua)


class SaudeDosPedidos(unittest.TestCase):
    def test_tempo_da_api(self):
        self.assertEqual(c.saude(entradas(api=240.0))["perdas"], [])
        s = c.saude(entradas(api=270.0))
        self.assertEqual([(p["id"], p["pontos"]) for p in s["perdas"]], [("api", 10.0)])
        self.assertEqual(s["texto"], "Resposta da API em até 270 ms nos últimos 5 minutos (limite 300 ms).")
        self.assertEqual(c.saude(entradas(api=9000.0))["perdas"][0]["pontos"], 20.0)
        self.assertEqual(s["avaliado"], 85)

    def test_sinal_dos_aparelhos(self):
        self.assertEqual(c.saude(entradas(sinal=1.6))["perdas"], [])
        s = c.saude(entradas(sinal=1.8))
        self.assertEqual([(p["id"], p["pontos"]) for p in s["perdas"]], [("sinal", 2.5)])
        self.assertIn("perdeu 1,8% dos batimentos", s["texto"])
        self.assertIn("aba escondida", s["texto"])
        self.assertEqual((c.saude(entradas(sinal=40.0))["perdas"][0]["pontos"], s["avaliado"]), (5.0, 70))
        self.assertEqual(c.saude(entradas(sinal=0.0))["perdas"], [])

    def test_sem_dados_dizem_por_que(self):
        motivos = {f["id"]: f["motivo"] for f in c.saude(entradas())["fora"]}
        self.assertIn("20 pedidos", motivos["api"])
        self.assertIn("batimentos", motivos["sinal"])


if __name__ == "__main__":
    unittest.main()

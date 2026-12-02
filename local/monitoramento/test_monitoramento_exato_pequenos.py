"""Gravação, alertas, integridade, API e leitores nos detalhes que a mutação mostrou soltos: o arquivo cru, as mensagens
de erro, os limites de tempo e o que cada ramo devolve.
"""

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import monitoramento_avisos as av  # noqa: E402
import monitoramento_calc as calc  # noqa: E402
import monitoramento_coleta as base  # noqa: E402
import monitoramento_coleta_linux as linux  # noqa: E402
import monitoramento_dados as md  # noqa: E402
import monitoramento_gravador as g  # noqa: E402
import monitoramento_integridade as integ  # noqa: E402
from test_monitoramento_dados import Base as DBase  # noqa: E402
from test_monitoramento_persistencia import HORA, MIN, Base as PBase, amostra, colheita, em  # noqa: E402

DIA = 86_400_000


class Arquivo(DBase):
    def reg(self, teto=1000, onde=None):
        return md.Registro(onde or self.pasta / "monitoramento" / "x.jsonl", teto)

    def test_numeros(self):
        self.assertEqual((md.MIB, md.CORTA_EM, md.FICA), (1048576, 0.9, 0.7))
        self.assertEqual(md.TETOS, {"minutos": 6291456, "horas": 4456448, "batimentos": 5242880, "alertas": 524288})

    def test_arquivo_cru_sem_linha_em_branco_nem_escape(self):
        r = self.reg(onde=self.pasta / "a" / "b" / "x.jsonl")   # duas pastas que ainda não existem
        r.acrescentar({"x": "ç"})
        r.acrescentar({"t": 3})
        self.assertEqual(r.caminho.read_bytes(), '{"x":"ç"}\n{"t":3}\n'.encode("utf-8"))

    def test_linha_do_tamanho_exato_do_limite(self):
        r = self.reg()
        r.acrescentar({"x": "a" * 691})   # 700 bytes: 70% do teto
        self.assertEqual(r.caminho.stat().st_size, 700)
        r.acrescentar({"x": "a" * 692})   # 701: não cabe
        self.assertEqual(r.caminho.stat().st_size, 700)

    def test_poda_deixa_so_o_que_cabe_em_setenta_por_cento(self):
        r = self.reg()
        linhas = [{"x": "%02d" % i + "a" * 89} for i in range(10)]   # 100 bytes cada
        r.acrescentar(*linhas)   # 1000 bytes: passou de 90%
        self.assertEqual([x["x"][:2] for x in r.ler()], ["03", "04", "05", "06", "07", "08", "09"])
        outro = self.reg(onde=self.pasta / "y.jsonl")
        outro.acrescentar(*linhas[:9])   # 900 bytes: exatamente 90%, ainda não poda
        self.assertEqual(len(outro.ler()), 9)

    def regras(self, item):
        (self.pasta / "monitoramento.json").write_text(
            json.dumps({"rev": 1, "regras": {"estado_disco": item}}), encoding="utf-8")

    def test_regra_sim_ou_nao_so_aceita_duracao_zero_inteira(self):
        ok = {"ligada": True, "limite": None, "duracao_s": 0, "_rv": 0}
        self.regras(ok)
        self.assertEqual(md.ler_regras()[1]["estado_disco"]["duracao_s"], 0)
        for ruim in (dict(ok, duracao_s=0.0), dict(ok, duracao_s=5), dict(ok, duracao_s=True)):
            self.regras(ruim)
            with self.assertRaises(md.ErroRegra) as erro:
                md.ler_regras()
            self.assertEqual(erro.exception.status, 503)

    def test_cada_mensagem_de_erro_das_regras(self):
        def erro(corpo):
            with self.assertRaises(md.ErroRegra) as e:
                md.salvar_regra(corpo)
            return e.exception.status, str(e.exception)
        self.assertEqual(erro({"id": "nada", "ligada": True}), (400, "Regra desconhecida."))
        self.assertEqual(erro({"id": "cpu", "ligada": 1}), (400, "Diga se a regra fica ligada."))
        self.assertEqual(erro({"id": "cpu", "ligada": True, "limite": 49}), (400, "Limite fora da faixa."))
        self.assertEqual(erro({"id": "cpu", "ligada": True, "duracao_s": 9}), (400, "Duração fora da faixa (10 segundos a 1 hora)."))
        self.assertEqual(erro({"id": "cpu", "ligada": True, "rev": 0.5}), (409, "Essa regra foi alterada em outro aparelho."))
        (self.pasta / "monitoramento.json").write_text("{quebrado", encoding="utf-8")
        self.assertEqual(erro({"id": "cpu", "ligada": True, "rev": 0}), (503, "O arquivo das regras de aviso está ilegível."))


class Gravacao(PBase):
    def gravador(self, **mudar):
        args = dict(hora=lambda: self.r.parede, vida="v1")
        args.update(mudar)
        return g.Gravador(self.dados, base.Leitor(), **args)

    def minuto(self, x):
        x.fechar_minuto([amostra(1)] * 3, colheita(), {"srv": 1000, "disco": [40, 100], "av": 7.0})
        self.r.anda(60)

    def test_numeros_e_nomes(self):
        self.assertEqual((g.HORA_MS, g.DIA_MS, g.GUARDA_HORAS_MS), (3_600_000, 86_400_000, 30 * 86_400_000))
        self.assertEqual(g.LOG.name, "nest.server")
        x = self.gravador()
        self.assertEqual((x._ultimos.maxlen, x._desfaz, x._horas, x._hora), (60, None, [], []))

    def test_parada_espera_no_maximo_meio_segundo_pela_trava(self):
        x = self.gravador()
        x.abrir()
        solta, pronta = threading.Event(), threading.Event()

        def segura():
            with x._trava:
                pronta.set()
                solta.wait(5)
        t = threading.Thread(target=segura, daemon=True)
        t.start()
        pronta.wait(5)
        antes = time.monotonic()
        x.parada()
        espera = time.monotonic() - antes
        solta.set()
        t.join(5)
        self.assertTrue(0.4 < espera < 1.2, espera)
        self.assertEqual(self.dados.registro("batimentos").ler()[-1]["tipo"], "parada")

    def test_falha_ao_deixar_de_ouvir_o_fechamento_vai_para_o_log(self):
        x = self.gravador()
        x.leitor.ouvir_fechamento = lambda ao_fechar: self.quebra
        x.abrir()
        with self.assertLogs(g.LOG, "ERROR") as captura:
            x.fechar(False)
        self.assertIn("monitoramento: falha ao deixar de ouvir o fechamento", "\n".join(captura.output))

    def quebra(self):
        raise OSError("quebrou")

    def test_ao_ligar_a_hora_de_agora_fica_solta_e_a_anterior_vira_registro(self):
        agora = int(self.r.parede * 1000)
        cheia = agora - agora % HORA
        self.dados.registro("minutos").acrescentar(
            {"t": cheia - 30 * MIN, "n": 60}, {"t": cheia - 29 * MIN, "n": 60}, {"t": cheia, "n": 60})
        x = self.gravador()
        x.carregar()
        self.assertEqual([r["t"] for r in x._hora], [cheia])
        self.assertEqual([(r["t"], r["n"]) for r in self.dados.registro("horas").ler()], [(cheia - HORA, 120)])

    def test_hora_que_comecou_no_meio_fecha_com_o_horario_cheio(self):
        self.r.parede = em("2026-12-01 08:30:30")
        x = self.gravador()
        x.abrir()
        x.carregar()
        for _ in range(31):   # de 08:30 a 09:00
            self.minuto(x)
        (h,) = self.dados.registro("horas").ler()
        self.assertEqual((h["t"], h["n"]), (int(em("2026-12-01 08:00:00") * 1000), 30 * 3))

    def test_horas_de_mais_de_trinta_dias_saem_e_a_do_limite_fica(self):
        x = self.gravador()
        corte = int(self.r.parede * 1000) - 30 * DIA
        x._horas = [{"t": corte - 1}, {"t": corte}, {"t": corte + 1}]
        self.assertEqual([h["t"] for h in x.horas()], [corte, corte + 1])

    def test_periodo_de_sete_dias_comeca_exatamente_sete_dias_atras(self):
        x = self.gravador()
        agora = int(self.r.parede * 1000)
        desde = agora - 7 * DIA
        x._horas = [{"t": desde - 300_000}, {"t": desde}, {"t": desde + 1}]
        self.assertEqual([r["t"] for r in x.para_historico("7d", agora)], [desde, desde + 1])

    def test_guarda_os_sessenta_ultimos_minutos(self):
        x = self.gravador()
        x.abrir()
        x.carregar()
        for _ in range(70):
            self.minuto(x)
        self.assertEqual(len(x.ultimos(100)), 60)

    def test_minuto_lento_de_gravacao_vai_no_registro(self):
        x = self.gravador()
        x.fechar_minuto([amostra(1)] * 3, dict(colheita(), store_lento=True), {})
        self.assertIs(self.dados.registro("minutos").ler()[0]["store_lento"], True)


class AvisosExatos(unittest.TestCase):
    def setUp(self):
        self.t = 1_796_122_800.0
        self.a = av.Avisos(hora=lambda: self.t, vida="v1")
        self.regras = {i: {"ligada": True, "limite": r["limite"], "duracao_s": r["duracao_s"], "_rv": 0}
                       for i, r in ((r["id"], r) for r in calc.REGRAS)}

    def passa(self, valores, s=0):
        self.t += s
        self.a.passo(valores, self.regras)

    def ciclo(self):
        self.passa({"estado_disco": 1})
        self.passa({"estado_disco": 0})

    def ids(self):
        return [x["id"] for x in self.a.vista(0, self.regras, "")["ativos"]]

    def test_historico_guarda_cinquenta(self):
        for _ in range(60):
            self.ciclo()
        self.assertEqual(len(self.a._historico), 50)

    def test_ids_seguem_a_contagem_a_partir_de_um(self):
        self.passa({"estado_disco": 1})
        self.assertEqual(self.ids(), ["v1-1"])
        self.passa({"estado_disco": 0})
        self.passa({"estado_disco": 1})
        self.assertEqual(self.ids(), ["v1-2"])

    def test_linha_gravada_ao_fechar(self):
        self.passa({"estado_disco": 1})
        self.a.colher()
        self.passa({"estado_disco": 0}, 5)
        self.assertEqual(self.a.colher(), [{"evento": "fechou", "id": "v1-1", "t": int(self.t * 1000), "motivo": "voltou ao normal"}])

    def test_regra_desligada_nao_para_as_seguintes(self):
        self.regras["cpu"]["ligada"] = False
        self.passa({"cpu": 99.0, "memoria": 99.0}, 0)
        self.passa({"cpu": 99.0, "memoria": 99.0}, 61)
        self.assertEqual([x["regra"] for x in self.a.vista(0, self.regras, "")["ativos"]], ["memoria"])

    def test_o_mais_novo_primeiro_e_o_reconhecido_por_ultimo(self):
        self.passa({"estado_disco": 1})
        self.passa({"estado_disco": 1, "backup": 1}, 5)
        self.passa({"estado_disco": 1, "backup": 1, "memoria": 99.0}, 5)
        self.passa({"estado_disco": 1, "backup": 1, "memoria": 99.0}, 61)
        self.assertEqual([x["regra"] for x in self.a.vista(0, self.regras, "")["ativos"]], ["memoria", "backup", "estado_disco"])
        self.a.reconhecer(self.ids()[0], 0, self.regras)
        self.assertEqual([x["regra"] for x in self.a.vista(0, self.regras, "")["ativos"]], ["backup", "estado_disco", "memoria"])

    def test_mensagens_do_reconhecer(self):
        self.passa({"estado_disco": 1})
        with self.assertRaises(md.ErroRegra) as e:
            self.a.reconhecer("outro", 0, self.regras)
        self.assertEqual((e.exception.status, str(e.exception)), (404, "Esse alerta já não está ativo."))
        self.regras["estado_disco"]["_rv"] = 4
        with self.assertRaises(md.ErroRegra) as e:
            self.a.reconhecer("v1-1", 3, self.regras)
        self.assertEqual((e.exception.status, str(e.exception)), (409, "A regra deste alerta mudou. Confira de novo."))
        self.a.reconhecer("v1-1", 4, self.regras)
        self.assertTrue(self.a.vista(4, self.regras, "")["ativos"][0]["reconhecido"])

    def test_gargalo_que_continua_nao_some_e_guarda_o_comeco_exato(self):
        achado = {"titulo": "x", "impacto": 40}
        inicio = self.t
        for _ in range(21):   # 200 s seguidos
            self.t += 10
            lista = self.a.gargalos({"sinal": achado})
            self.assertEqual([x["id"] for x in lista], ["sinal"])
        self.assertEqual(lista[0]["desde"], int((inicio + 10) * 1000))

    def test_alerta_aberto_por_esta_execucao_nao_repete_numero(self):
        self.a.carregar([{"evento": "abriu", "id": "v1-5", "regra": "cpu", "titulo": "Processador alto", "t": 1}])
        self.passa({"estado_disco": 1})
        self.assertEqual(self.ids(), ["v1-6"])
        self.assertEqual(self.a.vista(0, self.regras, "")["historico"][0]["motivo"], "monitoramento recarregado")


class IntegridadeExata(unittest.TestCase):
    def setUp(self):
        self.p = Path(tempfile.mkdtemp(prefix="nest-integ-exato-"))
        self.addCleanup(shutil.rmtree, self.p, True)

    def test_json_ilegivel_e_falso_nao_desconhecido(self):
        (self.p / "store.json").write_text("{quebrado", encoding="utf-8")
        self.assertIs(integ.store_info(self.p, True)["valido"], False)
        (self.p / "store.json").write_text("[1]", encoding="utf-8")
        self.assertIs(integ.store_info(self.p, True)["valido"], False)

    def test_atalhos_nao_contam_nem_levam_para_fora_da_pasta(self):
        fora = Path(tempfile.mkdtemp(prefix="nest-integ-fora-"))
        self.addCleanup(shutil.rmtree, fora, True)
        (fora / "grande.bin").write_bytes(b"x" * 100)
        (fora / "pasta").mkdir()
        (fora / "pasta" / "dentro.bin").write_bytes(b"y" * 50)
        (self.p / "a.json").write_bytes(b"123")
        try:
            os.symlink(fora / "grande.bin", self.p / "atalho.bin")
            os.symlink(fora / "pasta", self.p / "atalho-pasta", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("este sistema não deixa criar atalhos")
        self.assertEqual(integ.contar(self.p), (1, 3))

    def test_pasta_dos_registros_que_falha_nao_derruba(self):
        with unittest.mock.patch.object(Path, "glob", side_effect=OSError("sem acesso")):
            self.assertEqual(integ.logs(self.p), {"arquivos": 0, "bytes": 0, "limite": 4})


class ApiExata(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("monitoramento_api_exato", HERE / "api.py")
        cls.api = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.api)

    def setUp(self):
        self.api._COLETOR = None
        self.addCleanup(setattr, self.api, "_COLETOR", None)
        self.parou = []

    def falso(self):
        parou = self.parou

        class Coletor:
            def ao_vivo(self, n):
                return {"seq": n}

            def historico(self, p):
                return {"periodo": p}

            def regra(self, corpo):
                return {"regra": corpo}

            def reconhecer(self, corpo):
                return {"reconhecido": corpo}

            def parar(self, final):
                parou.append(final)
        self.api._COLETOR = Coletor()

    def erro(self, metodo, rest, ctx=None):
        with self.assertRaises(self.api.ApiError) as e:
            self.api.handle(metodo, rest, {"a": 1}, ctx or {"papel": "maquina"})
        return e.exception.status, str(e.exception)

    def test_cada_mensagem(self):
        self.assertEqual(self.erro("GET", "ao-vivo/1"), (503, "O monitoramento ainda não começou a coletar."))
        self.falso()
        self.assertEqual(self.erro("GET", "ao-vivo/1", {"papel": "operador"}), (403, "Só o administrador vê o monitoramento."))
        self.assertEqual(self.erro("GET", "ao-vivo/x1"), (400, "Número de amostra inválido."))
        self.assertEqual(self.erro("GET", "historico/2d"), (400, "Período desconhecido."))
        self.assertEqual(self.erro("GET", "outra"), (404, "Caminho do monitoramento desconhecido."))

    def test_quem_pode(self):
        self.falso()
        for ctx, vale in (({"papel": "maquina"}, True), ({"papel": "completo", "admin": True}, True),
                          ({"papel": "completo", "admin": False}, False), ({"papel": "completo", "admin": 1}, False),
                          ({"papel": "completo"}, False), ({"papel": "operador", "admin": True}, False), ({}, False)):
            try:
                self.api.handle("GET", "ao-vivo/3", {}, ctx)
                chegou = True
            except self.api.ApiError as exc:
                chegou = False
                self.assertEqual(exc.status, 403)
            self.assertEqual(chegou, vale, ctx)

    def test_cada_rota_vai_para_o_seu_lugar(self):
        self.falso()
        ctx = {"papel": "maquina"}
        self.assertEqual(self.api.handle("GET", "ao-vivo/12", {}, ctx), {"seq": 12})
        self.assertEqual(self.api.handle("GET", "historico/24h", {}, ctx), {"periodo": "24h"})
        self.assertEqual(self.api.handle("POST", "regra", {"a": 1}, ctx), {"regra": {"a": 1}})
        self.assertEqual(self.api.handle("POST", "alerta/reconhecer", {"a": 2}, ctx), {"reconhecido": {"a": 2}})
        for metodo, rest in (("GET", "alerta/reconhecer"), ("POST", "alerta/reconhecer2"), ("POST", "ao-vivo/1"),
                             ("GET", "regra"), ("POST", "outra")):
            self.assertEqual(self.erro(metodo, rest)[0], 404, (metodo, rest))

    def test_parar_sem_dizer_nada_nao_e_o_fim_do_servidor(self):
        self.falso()
        self.api.parar()
        self.falso()
        self.api.parar(True)
        self.assertEqual(self.parou, [False, True])


class LeitorBase(unittest.TestCase):
    def test_mensagens_do_leitor_sem_fonte(self):
        for nome, texto in (("processos", "lista de processos indisponível neste sistema"),
                            ("discos", "estado dos discos indisponível neste sistema"),
                            ("energia", "energia indisponível neste sistema")):
            with self.assertRaises(OSError) as e:
                getattr(base.Leitor(), nome)()
            self.assertEqual(str(e.exception), texto)

    def test_fechamento_e_sono_sem_fonte(self):
        self.assertIsNone(base.Leitor().ouvir_fechamento(lambda: None)())
        self.assertIsNone(base.Leitor().sono_ms())

    def test_espaco_pula_pasta_que_nao_existe_e_segue(self):
        pasta = tempfile.mkdtemp(prefix="nest-espaco-")
        self.addCleanup(shutil.rmtree, pasta, True)
        r = base.Leitor().ler_espaco({"a": os.path.join(pasta, "nao", "existe"), "b": pasta})
        self.assertEqual([(x["id"], x["nome"]) for x in r], [("b", Path(pasta).resolve().drive or "/")])
        self.assertEqual(sorted(r[0]), ["id", "livre", "nome", "total"])


def monta(raiz, arquivos):
    for caminho, conteudo in arquivos.items():
        alvo = raiz / caminho
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_bytes(conteudo if isinstance(conteudo, bytes) else conteudo.encode("utf-8"))


class LinuxExato(unittest.TestCase):
    def setUp(self):
        self.raiz = Path(tempfile.mkdtemp(prefix="nest-linux-"))
        self.addCleanup(shutil.rmtree, self.raiz, True)

    def test_padroes_sem_e_com_sysconf(self):
        with unittest.mock.patch.object(linux.os, "sysconf", None, create=True):
            l = linux.LeitorLinux()
        self.assertEqual((l.raiz, l.hz, l.pagina), (Path("/"), 100, 4096))
        valores = {"SC_CLK_TCK": 250, "SC_PAGE_SIZE": 8192}
        with unittest.mock.patch.object(linux.os, "sysconf", lambda nome: valores[nome], create=True):
            l = linux.LeitorLinux()
        self.assertEqual((l.hz, l.pagina), (250, 8192))
        self.assertEqual((linux.LeitorLinux(hz=7, pagina=3).hz, linux.LeitorLinux(hz=7, pagina=3).pagina), (7, 3))

    def stat(self, pid, nome, u, s, threads, rss, bruto=None):
        campos = ["S"] + ["0"] * 10 + [str(u), str(s)] + ["0"] * 4 + [str(threads), "0", "0", "0", str(rss)] + ["0"] * 5
        return (bruto or ("%d (%s) " % (pid, nome)).encode("utf-8")) + " ".join(campos).encode("utf-8")

    def test_processos_pula_o_que_sumiu_sem_parar_e_le_nome_estragado(self):
        monta(self.raiz, {"proc/200/stat": self.stat(200, "bom", 3, 0, 2, 5)})
        (self.raiz / "proc" / "!lixo").mkdir()          # não é número
        (self.raiz / "proc" / "100").mkdir()            # terminou no meio: sem o arquivo
        monta(self.raiz, {"proc/300/stat": self.stat(300, "x", 1, 0, 1, 1, bruto=b"300 (nome \xff estragado) ")})
        lista = sorted(linux.LeitorLinux(self.raiz, hz=7, pagina=1).processos(), key=lambda p: p["pid"])
        self.assertEqual([p["pid"] for p in lista], [200, 300])
        self.assertEqual(lista[0]["cpu"], 3 * 10_000_000 // 7)
        self.assertIsInstance(lista[0]["cpu"], int)
        self.assertEqual(lista[1]["nome"], "nome � estragado")

    def test_velocidade_zero_e_um(self):
        for texto, esperado in (("0\n", None), ("1\n", 1), ("-1\n", None), ("x\n", None)):
            monta(self.raiz, {"sys/class/net/eth0/speed": texto})
            self.assertEqual(linux.LeitorLinux(self.raiz)._velocidade(self.raiz / "sys/class/net/eth0"), esperado, texto)

    def test_primeira_placa_da_tabela_conta(self):
        cabecalho = "Inter-|   Receive\n face |bytes\n"
        monta(self.raiz, {"proc/net/dev": cabecalho + "  eth0: 100 0 0 0 0 0 0 0 200 0 0 0 0 0 0 0\n",
                          "sys/class/net/eth0/device/vendor": "x", "sys/class/net/eth0/operstate": "up\n"})
        r = linux.LeitorLinux(self.raiz).rede()
        self.assertEqual(r["contadores"], {"eth0": (100, 200)})
        self.assertEqual(r["placas"], [{"tipo": "cabo", "mbps": None}])


if __name__ == "__main__":
    unittest.main()

"""O coletor nos detalhes que a mutação mostrou soltos: textos de cada "indisponível", nomes nos registros de falha,
o que sobra da leitura do histórico, os limites de tempo e os números do minuto gravado.
"""

import os
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import engine  # noqa: E402
import monitoramento_calc as calc  # noqa: E402
import monitoramento_coletor as mc  # noqa: E402
import monitoramento_dados as md  # noqa: E402
from monitoramento_gancho import Medidor  # noqa: E402
from test_monitoramento_coletor import GB, LeitorFalso, nucleo, tarefa  # noqa: E402
from test_monitoramento_persistencia import HORA, MIN, Base, LeitorCheio, em  # noqa: E402


class Constantes(unittest.TestCase):
    def test_numeros_e_textos(self):
        self.assertEqual((mc.CAPACIDADE, mc.INTERVALO, mc.INTERVALO_LENTO, mc.INTERVALO_MOTOR, mc.INTERVALO_RARO,
                          mc.INTERVALO_MINUTO, mc.DURACOES), (900, 1.0, 30.0, 600.0, 600.0, 60.0, 50))
        self.assertEqual(mc.SEM_GRAVACAO, "O histórico não está sendo gravado.")
        self.assertEqual(mc.SEM_MEDIDOR, "Os pedidos não estão sendo medidos.")
        self.assertEqual(mc.MOTIVOS, {"processos": "Sem leitura dos processos nesta máquina agora.",
                                      "hardware": "O sistema não informou discos nem energia.",
                                      "integridade": "Aguardando a primeira conferência."})
        self.assertEqual(mc.FIXOS, {
            "temperatura_cpu": "O Windows não informa a temperatura da CPU sem um driver.",
            "versao": "O servidor não tem número de versão.",
            "latencia": "A latência de cada aparelho só poderia ser medida pelo navegador dele.",
            "rede_local": "O servidor não tem como saber a latência da rede, nem se o aparelho está no cabo ou no Wi-Fi.",
            "disco_detalhe": "Desgaste, horas e temperatura só aparecem com o Piu Core rodando como administrador.",
            "restauracao": "Nenhum teste de restauração foi registrado."})
        self.assertEqual(mc.FALTA, {
            "cpu": "Sem leitura do processador nesta máquina agora.",
            "memoria": "Sem leitura da memória nesta máquina agora.",
            "swap": "Sem leitura do arquivo de paginação nesta máquina agora.",
            "rede": "Sem leitura das placas de rede nesta máquina agora.",
            "disco": "Sem leitura de gravação e leitura dos discos nesta máquina agora."})
        self.assertEqual(mc.DA_GRAVACAO, ("gargalos", "alertas", "capacidade", "disponibilidade"))
        self.assertEqual(mc.DOS_PEDIDOS, ("sessoes", "rotas", "caminho", "erros", "seguranca", "eventos", "eventos_hoje", "calor"))


class SemNada(unittest.TestCase):
    """Um coletor sem medidor nem gravação, com o leitor sem nenhuma leitura."""

    def setUp(self):
        self.motor = unittest.mock.patch.object(engine, "find_motor", lambda: "motor")
        self.motor.start()
        self.addCleanup(self.motor.stop)

    def test_antes_da_primeira_leitura_ja_ha_um_estado(self):
        coletor = mc.Coletor(leitor=LeitorFalso(), nucleo=nucleo())
        self.assertEqual(coletor.ao_vivo(0)["estado"]["saude"]["titulo"], "Coletando dados.")
        self.assertEqual((coletor._rev, coletor._gravado_ate, coletor._aviso_regras, coletor._backup_visto), (0, 0, "", False))
        self.assertEqual((coletor._encaixes, coletor._disponibilidade, coletor._duracoes.maxlen), (None, None, 50))
        self.assertEqual(coletor._historia, {"memoria_servidor": [], "disco": [], "disco_total": None, "memoria_pico": [],
                                             "carga": [], "antivirus": (0, 0)})

    def test_todo_motivo_de_indisponivel(self):
        leitor = LeitorFalso()
        leitor.quebrados = {"cpu", "memoria", "swap", "rede", "disco"}
        coletor = mc.Coletor(leitor=leitor, nucleo=nucleo())
        coletor.passo()
        coletor.passo()
        semmedidor = "Os pedidos não estão sendo medidos."
        gravacao = "O histórico não está sendo gravado."
        esperado = {
            "temperatura_cpu": "O Windows não informa a temperatura da CPU sem um driver.",
            "versao": "O servidor não tem número de versão.",
            "latencia": "A latência de cada aparelho só poderia ser medida pelo navegador dele.",
            "rede_local": "O servidor não tem como saber a latência da rede, nem se o aparelho está no cabo ou no Wi-Fi.",
            "disco_detalhe": "Desgaste, horas e temperatura só aparecem com o Piu Core rodando como administrador.",
            "restauracao": "Nenhum teste de restauração foi registrado.",
            "cpu": "Sem leitura do processador nesta máquina agora.",
            "memoria": "Sem leitura da memória nesta máquina agora.",
            "swap": "Sem leitura do arquivo de paginação nesta máquina agora.",
            "rede": "Sem leitura das placas de rede nesta máquina agora.",
            "disco": "Sem leitura de gravação e leitura dos discos nesta máquina agora.",
            "processos": "Sem leitura dos processos nesta máquina agora.",
            "hardware": "O sistema não informou discos nem energia.",
            "integridade": "Aguardando a primeira conferência.",
            "gargalos": gravacao, "alertas": gravacao, "capacidade": gravacao, "disponibilidade": gravacao,
            "req": semmedidor, "telas": semmedidor, "sessoes": semmedidor, "rotas": semmedidor, "caminho": semmedidor,
            "erros": semmedidor, "seguranca": semmedidor, "eventos": semmedidor, "eventos_hoje": semmedidor,
            "calor": semmedidor}
        self.assertEqual(coletor.ao_vivo(0)["estado"]["indisponivel"], esperado)

    def test_fila_do_motor_ocupada_vira_motivo(self):
        coletor = mc.Coletor(leitor=LeitorFalso(), nucleo=nucleo())
        with unittest.mock.patch.object(mc, "ler_motor", lambda disponivel: None):
            coletor.passo()
            coletor.passo()
        self.assertEqual(coletor.ao_vivo(0)["estado"]["indisponivel"]["motor"], "A fila do motor estava ocupada nesta leitura.")
        self.assertIsNone(coletor.ao_vivo(0)["estado"]["motor"])

    def test_confianca_do_intervalo_e_uma_casa_decimal(self):
        coletor = mc.Coletor(leitor=LeitorFalso(), nucleo=nucleo())
        leitor = LeitorFalso()
        a, b = leitor.ler_rapido(), leitor.ler_rapido()
        for dt, certo in ((0.19, False), (0.2, True), (10.0, True), (10.01, False)):
            self.assertEqual(coletor._amostra(a, b, dt)["cpu"] is not None, certo, dt)
        a["rede"] = {"contadores": {1: (0, 0)}}
        b["rede"] = {"contadores": {1: (1000, 1000)}}
        self.assertEqual(coletor._amostra(a, b, 3.0)["rede"], {"in": 333.3, "out": 333.3})
        self.assertEqual(coletor._amostra(a, b, 3.0)["dt"], 3000)

    def test_ligado_em_segundos_inteiros_e_espaco_do_disco_mais_cheio(self):
        coletor = mc.Coletor(leitor=LeitorFalso(), nucleo=nucleo())
        coletor.passo()
        coletor.passo()
        ligado = coletor.ao_vivo(0)["estado"]["maquina"]["ligado_pc_s"]
        self.assertEqual(ligado, 90000)
        self.assertIsInstance(ligado, int)
        cheio = coletor._disco_cheio([{"total": 100, "livre": 40}, {"total": 200, "livre": 20}, {"total": 0, "livre": 0}])
        self.assertEqual(cheio, {"total": 200, "livre": 20})
        self.assertIsNone(coletor._disco_cheio([]))

    def test_trecho_perdido_do_buffer_e_a_espera_do_proximo_pedido(self):
        coletor = mc.Coletor(leitor=LeitorFalso(), nucleo=nucleo())
        for _ in range(6):
            coletor.passo()
        coletor._amostras.popleft()
        coletor._amostras.popleft()
        coletor._amostras.popleft()   # sobraram as de número 4 e 5
        self.assertTrue(coletor.ao_vivo(1)["parcial"])
        self.assertFalse(coletor.ao_vivo(3)["parcial"])
        self.assertFalse(coletor.ao_vivo(0)["parcial"])
        coletor._proxima = coletor.relogio() + 1.0
        self.assertIn(coletor.ao_vivo(0)["prox_ms"], (1050, 1049, 1048, 1047, 1046, 1045))
        coletor._proxima = coletor.relogio() - 5
        self.assertEqual(coletor.ao_vivo(0)["prox_ms"], 250)
        coletor._proxima = None
        self.assertEqual(coletor.ao_vivo(0)["prox_ms"], 1000)


class Motor(unittest.TestCase):
    def setUp(self):
        with engine.JOBS_LOCK:
            self.antes = dict(engine.JOBS), list(engine.QUEUE)
            engine.JOBS.clear()
            engine.QUEUE.clear()
        self.addCleanup(self.volta)

    def volta(self):
        with engine.JOBS_LOCK:
            engine.JOBS.clear()
            engine.JOBS.update(self.antes[0])
            engine.QUEUE[:] = self.antes[1]

    def test_tempo_com_uma_casa_e_nome_de_grupo_cortado(self):
        grupo = {"x" * 85: {"items": [{}] * 2, "w": 1, "h": 2}}
        engine.JOBS["a"] = tarefa(started=1000.0 - 1.234, args=({"groups": grupo}, 1), best={})
        with unittest.mock.patch.object(mc.time, "time", return_value=1000.0):
            (rodando,) = mc.ler_motor(True)["rodando"]
        self.assertEqual(rodando["segundos"], 1.2)
        self.assertEqual(len(rodando["grupos"][0]["nome"]), 80)

    def test_motor_rodando_chega_ao_medidor_e_a_duracao_ao_log(self):
        coletor = mc.Coletor(leitor=LeitorFalso(), nucleo=nucleo(), medidor=Medidor())
        engine.JOBS["a"] = tarefa()
        with unittest.mock.patch.object(engine, "find_motor", lambda: "motor"):
            coletor.passo()
        self.assertIs(coletor.medidor.motor_rodando, True)
        engine.JOBS.clear()
        with unittest.mock.patch.object(engine, "find_motor", lambda: "motor"):
            coletor.passo()
        self.assertIs(coletor.medidor.motor_rodando, False)


class Completo(Base):
    def setUp(self):
        super().setUp()
        self.l = LeitorCheio()
        (self.pasta / "store.json").write_text('{"rev": 1}', encoding="utf-8")

    def novo(self, **mudar):
        args = dict(leitor=self.l, nucleo=nucleo(), relogio=lambda: self.r.mono, hora=lambda: self.r.parede,
                    pasta=lambda: self.pasta, medidor=self.medidor, dados=self.dados, vida="v1")
        args.update(mudar)
        coletor = mc.Coletor(**args)
        coletor.abrir_registros()
        return coletor

    def eventos(self):
        return [(e["tipo"], e["texto"]) for e in self.medidor.resumo(None, None)["eventos"]]

    # ---------- o que a leitura do histórico guarda ----------

    def test_series_que_as_previsoes_usam(self):
        h1 = em("2026-11-29 10:00:00") * 1000
        h3 = em("2026-11-30 09:00:00") * 1000
        api = {"GET /api/store": [{"5": 25}, 25, 0]}
        pouco = {"GET /api/store": [{"5": 19}, 19, 0]}
        horas = [
            {"t": int(h1), "n": 3600, "mem": [40.0, 70.0], "srv": 100, "vida": "v1", "disco": [10, 100], "telas": 3, "rotas": api},
            {"t": int(h1 + HORA), "n": 3600, "mem": [41.0, 70.0], "srv": 200, "vida": "v1", "disco": [20, 100], "telas": 4,
             "rotas": pouco},
            {"t": int(h3), "n": 3600, "mem": [50.0, 80.0], "srv": 0, "vida": "v1", "disco": [30, 100], "telas": 5,
             "rotas": {"GET /api/store": [{"7": 25}, 25, 0]}},
            {"t": int(h3 + HORA), "n": 3600, "mem": [50.0, 60.0], "srv": 400, "vida": "outra", "disco": [40, 200], "telas": 0,
             "rotas": api}]
        self.dados.registro("horas").acrescentar(*horas)
        agora = int(self.r.parede * 1000)
        av = [50.0, 50.0, 10.0, 9.9, 12.0, None, 11.0, 15.0, 0.0, 5.0, 10.0, 20.0]
        lento = [True, True, True, True, False, True, True, True, True, True, False, True]
        self.dados.registro("minutos").acrescentar(*[
            {"t": agora - (12 - i) * MIN, "n": 60, "av": av[i], "store_lento": lento[i]} for i in range(12)])
        self.dados.registro("batimentos").acrescentar({"t": 1, "tipo": "inicio", "vida": "x"},
                                                      {"t": "lixo", "tipo": "batimento", "vida": "x"},
                                                      {"t": 2, "tipo": 5, "vida": "x"}, {"t": 3, "tipo": "batimento", "vida": 7})
        coletor = self.novo()
        self.assertEqual(coletor._historia, {
            "memoria_servidor": [(h1 / 1000, 100), ((h1 + HORA) / 1000, 200)],
            "disco": [(h1 / 1000, 10), ((h1 + HORA) / 1000, 20), (h3 / 1000, 30), ((h3 + HORA) / 1000, 40)],
            "disco_total": 200,
            "memoria_pico": [(h1 / 1000, 70.0), (h3 / 1000, 80.0)],
            "carga": [(3, calc.FAIXAS[5]), (5, calc.FAIXAS[7])],
            "antivirus": (4, 9)})
        self.assertEqual(coletor._disponibilidade["quedas"], 1)

    def test_o_calor_dos_sete_dias_volta_ao_ligar(self):
        agora = int(self.r.parede * 1000)
        self.dados.registro("horas").acrescentar({"t": agora - 2 * HORA, "n": 3600, "api": [500.0, 10]},
                                                 {"t": agora - 3 * HORA, "n": 3600})
        recebido = []

        class Escuta(Medidor):
            def semear_calor(self, linhas):
                recebido.extend(linhas)
        self.novo(medidor=Escuta(relogio=lambda: self.r.mono, hora=lambda: self.r.parede))
        self.assertEqual(recebido, [(agora - 2 * HORA, 500.0, 10)])

    # ---------- o que o passo lento deixa ----------

    def test_pastas_integridade_e_a_conferencia_do_store_so_de_vez_em_quando(self):
        outra = Path(tempfile.mkdtemp(prefix="nest-mon-outra-"))
        (outra / "store.json").write_text('{"rev": 1}', encoding="utf-8")
        (outra / "a.json").write_bytes(b"123")
        (outra / "backups").mkdir()
        (outra / "backups" / "b.json").write_bytes(b"x" * 100)
        coletor = self.novo(pasta=lambda: outra)
        coletor.passo_lento()
        lento = coletor._lento
        self.assertEqual(lento["pastas"], {"dados_bytes": 13, "backups_bytes": 100})
        self.assertEqual((lento["integridade"]["dados"], lento["integridade"]["logs"]),
                         ({"arquivos": 2, "bytes": 13}, {"arquivos": 0, "bytes": 0, "limite": 4}))
        self.assertIs(lento["integridade"]["store"]["valido"], True)
        (outra / "store.json").write_text("{quebrado", encoding="utf-8")
        coletor.passo_lento()
        self.assertIs(coletor._lento["integridade"]["store"]["valido"], True)   # só confere de 10 em 10 minutos
        self.r.anda(600)
        coletor.passo_lento()
        self.assertIs(coletor._lento["integridade"]["store"]["valido"], False)
        self.assertIs(coletor._lento["integridade"]["store"]["bak"], False)

    @unittest.skipUnless(os.name == "nt", "no Windows o disco do sistema vem da variável SystemDrive")
    def test_disco_do_sistema_pelo_ambiente(self):
        for ambiente, esperado in (({"SystemDrive": "Z:"}, "Z:\\"), ({}, "C:\\")):
            with unittest.mock.patch.dict(os.environ, ambiente):
                if not ambiente:
                    os.environ.pop("SystemDrive", None)
                coletor = self.novo()
                coletor.passo_lento()
            self.assertEqual(self.l.pastas, {"sistema": esperado, "dados": self.pasta})

    @unittest.skipIf(os.name == "nt", "fora do Windows o disco do sistema é a raiz")
    def test_disco_do_sistema_fora_do_windows(self):
        coletor = self.novo()
        coletor.passo_lento()
        self.assertEqual(self.l.pastas, {"sistema": "/", "dados": self.pasta})

    # ---------- o nome de cada falha no registro ----------

    def falha(self, nome, preparo, chamada, quebrar=None):
        """`quebrar` = (objeto, atributo) que só falha durante a chamada: o aviso de cada falha sai uma vez por coletor."""
        coletor = self.novo()
        preparo(coletor)
        with self.assertLogs(mc.LOG, "ERROR") as captura:
            if quebrar:
                with unittest.mock.patch.object(quebrar[0], quebrar[1], self.quebra):
                    chamada(coletor)
            else:
                chamada(coletor)
        self.assertIn("monitoramento: falha em " + nome, "\n".join(captura.output))

    def quebra(self, *_a, **_k):
        raise OSError("quebrou")

    def test_falhas_do_passo_lento_dizem_quem_falhou(self):
        def nuc(nome):
            return lambda c: c.nucleo.__setitem__(nome, self.quebra)
        self.falha("espaço", lambda c: setattr(c.leitor, "ler_espaco", self.quebra), lambda c: c.passo_lento())
        self.falha("backup", nuc("backup"), lambda c: c.passo_lento())
        self.falha("endereço", nuc("rede"), lambda c: c.passo_lento())
        self.falha("dwgconv", nuc("dwgconv"), lambda c: c.passo_lento())
        self.falha("estado dos discos", lambda c: setattr(c.leitor, "discos", self.quebra), lambda c: c.passo_lento())
        self.falha("energia", lambda c: setattr(c.leitor, "energia", self.quebra), lambda c: c.passo_lento())
        self.falha("arquivos", lambda c: None, lambda c: c.passo_lento(), (mc.integridade, "contar"))
        self.falha("cópias diárias", lambda c: None, lambda c: c.passo_lento(), (mc.integridade, "contar"))
        self.falha("store.json", lambda c: None, lambda c: c.passo_lento(), (mc.integridade, "store_info"))
        self.falha("motor", lambda c: None, lambda c: c.passo_lento(), (engine, "find_motor"))

    def test_falha_do_aviso_de_backup(self):
        ruim = lambda: {"auto": True, "intervalo_h": 24, "manter": 1, "tem_destino": True, "copias": 0,   # noqa: E731
                        "recente": None, "ultimo": 5, "espaco": None}
        self.falha("aviso de backup", lambda c: c.nucleo.__setitem__("backup", ruim), lambda c: c.passo_lento())

    def test_falhas_do_passo_de_um_segundo(self):
        def prepara_backup(c):
            c.nucleo["backup"] = lambda: {"auto": True, "intervalo_h": 24, "manter": 1, "tem_destino": True, "copias": 1,
                                          "recente": {"data": "lixo", "bytes": 1, "sem_fiscal": False}, "ultimo": None,
                                          "espaco": None}
            c.passo_lento()
        self.falha("estado do backup", prepara_backup, lambda c: c.passo())
        self.falha("processos", lambda c: setattr(c.leitor, "processos", self.quebra), lambda c: c.passo_processos())
        self.falha("fila do motor", lambda c: None, lambda c: c.passo(), (mc, "ler_motor"))
        self.falha("gargalos", lambda c: None, lambda c: (c.passo(), c.passo()), (mc.calc, "detectar"))
        self.falha("alertas", lambda c: setattr(c.avisos, "passo", self.quebra), lambda c: (c.passo(), c.passo()))
        self.falha("capacidade", lambda c: None, lambda c: (c.passo(), c.passo()), (mc.calc, "capacidade"))
        self.falha("bloqueios", lambda c: c.nucleo.__setitem__("bloqueios", self.quebra), lambda c: c.passo())
        self.falha("pedidos", lambda c: setattr(c.medidor, "resumo", self.quebra), lambda c: c.passo())

    # ---------- o minuto gravado ----------

    def test_dois_minutos_gravados_com_o_que_cada_um_viu(self):
        self.l.espaco = [{"id": "sistema", "nome": "C:", "total": 100 * GB, "livre": 40 * GB},
                         {"id": "dados", "nome": "D:", "total": 200 * GB, "livre": 20 * GB}]
        coletor = self.novo(medidor=None)
        coletor.passo_lento()
        for _ in range(121):
            coletor.passo()
            coletor.passo_gravar()
            self.r.anda(1.0)
        a, b = self.dados.registro("minutos").ler()
        self.assertEqual((a["n"], b["n"]), (60, 60))
        self.assertEqual(b["t"] - a["t"], 60_000)
        for r in (a, b):
            self.assertEqual((r["disco"], r["api"], r["rotas"], r["store_lento"]), ([180 * GB, 200 * GB], [0.0, 0], {}, False))
        self.assertNotIn("lento", self.dados.registro("batimentos").ler()[-1])

    def test_minuto_so_fecha_com_sessenta_segundos_cheios(self):
        coletor = self.novo(medidor=None)
        coletor.passo_gravar()
        self.r.anda(59.9)
        coletor.passo_gravar()
        self.assertEqual(self.dados.registro("minutos").ler(), [])
        self.r.anda(0.1)
        coletor.passo_gravar()
        self.assertEqual(len(self.dados.registro("minutos").ler()), 1)

    def test_alerta_novo_vira_acontecimento_com_o_titulo(self):
        coletor = self.novo()
        coletor.avisos._pendentes.append({"evento": "abriu", "id": "v1-9", "regra": "cpu", "titulo": "Processador alto", "t": 1})
        coletor.passo_gravar()
        self.assertIn(("alerta", "Alerta: Processador alto"), self.eventos())
        self.assertEqual(len(self.dados.registro("alertas").ler()), 1)

    def test_processos_cpu_da_maquina_e_antivirus_sem_leitura(self):
        n = os.cpu_count() or 1

        class Leitor(LeitorCheio):
            def __init__(self):
                super().__init__()
                self.voltas = 0

            def processos(self):
                self.voltas += 1
                # 2 s depois, o processo gastou metade do tempo de todos os núcleos
                cpu = 0 if self.voltas == 1 else 10_000_000 * n
                return [{"pid": os.getpid(), "nome": "python.exe", "threads": 2, "cpu": cpu, "memoria": 5}]
        self.l = Leitor()
        coletor = self.novo()
        coletor.passo_processos()
        self.assertIsNone(coletor._antivirus)
        self.r.anda(2.0)
        coletor.passo_processos()
        servidor = next(p for p in coletor._processos if p["id"] == "servidor")
        self.assertEqual(servidor["cpu"], 50.0)
        self.assertEqual(coletor._antivirus, 0.0)

    # ---------- regras ----------

    def test_regra_trocada_limpa_o_aviso_e_leva_o_limite_ao_medidor(self):
        coletor = self.novo()
        coletor._aviso_regras = "velho"
        vista = coletor.regra({"rev": 0, "id": "api", "ligada": True, "limite": 450, "duracao_s": 60})
        self.assertEqual((vista["aviso"], vista["rev"], coletor._rev), ("", 1, 1))
        self.assertEqual(self.medidor.limite_api, 450)
        (self.pasta / "monitoramento.json").write_text("{quebrado", encoding="utf-8")
        (self.pasta / "monitoramento.json.bak").unlink(missing_ok=True)
        coletor.passo_lento()
        coletor.passo()
        self.assertEqual(coletor.ao_vivo(0)["estado"]["alertas"]["aviso"], "O arquivo das regras de aviso está ilegível.")
        self.assertEqual(self.medidor.limite_api, 450)   # valem as últimas lidas
        (self.pasta / "monitoramento.json").write_text(
            '{"rev": 2, "regras": {"api": {"ligada": true, "limite": 700, "duracao_s": 60, "_rv": 2}}}', encoding="utf-8")
        coletor.passo_lento()
        self.assertEqual(coletor._aviso_regras, "")
        self.assertEqual(self.medidor.limite_api, 700)

    def test_sem_gravar_a_regra_e_o_reconhecer_dizem_503(self):
        coletor = self.novo(dados=None)
        for chamada in (lambda: coletor.regra({}), lambda: coletor.reconhecer({}), lambda: coletor.historico("1h")):
            with self.assertRaises(md.ErroRegra) as erro:
                chamada()
            self.assertEqual((erro.exception.status, str(erro.exception)), (503, "O histórico não está sendo gravado."))

    # ---------- threads: quem já começa fazendo ----------

    def test_so_o_passo_lento_e_o_de_processos_comecam_na_hora(self):
        coletor = self.novo(intervalo=0.6, intervalo_lento=0.6)
        self.addCleanup(coletor.parar)
        coletor.iniciar()
        time.sleep(0.2)
        self.assertEqual(coletor.ao_vivo(0)["seq"], 0)       # o passo de 1 s espera a primeira volta
        self.assertIsNone(coletor._minuto_em)                # o gravador também
        self.assertIsNotNone(coletor._processos)             # o de processos já leu
        self.assertTrue(coletor._lento["espaco"])            # o lento já leu
        espera = coletor.ao_vivo(0)["prox_ms"]
        self.assertTrue(250 < espera <= 1100, espera)
        self.assertEqual(sorted(t.name for t in threading.enumerate() if t.name.startswith("monitoramento-")),
                         ["monitoramento-gravador", "monitoramento-lento", "monitoramento-processos", "monitoramento-rapido"])

    def test_parar_de_vez_fecha_alertas_e_desliga_o_aviso_de_fechamento(self):
        chamadas = []
        self.l.ouvir_fechamento = lambda ao_fechar: lambda: chamadas.append("desfeito")
        coletor = self.novo()
        coletor.avisos._pendentes.append({"evento": "abriu", "id": "v1-9", "regra": "cpu", "titulo": "Processador alto", "t": 1})
        coletor.parar(True)
        self.assertEqual(chamadas, ["desfeito"])
        self.assertEqual([x["evento"] for x in self.dados.registro("alertas").ler()], ["abriu"])
        self.assertEqual(self.dados.registro("batimentos").ler()[-1]["tipo"], "parada")

    def test_parar_sem_ser_o_fim_nao_marca_parada(self):
        coletor = self.novo()
        coletor.parar(False)
        self.assertEqual([x["tipo"] for x in self.dados.registro("batimentos").ler()], ["inicio"])

    def test_falhas_de_dentro_do_parar_dizem_quem_falhou(self):
        coletor = self.novo()
        coletor.gravador.parada = self.quebra
        coletor.avisos.colher = self.quebra
        coletor.gravador.fechar = self.quebra
        with self.assertLogs(mc.LOG, "ERROR") as captura:
            coletor.parar(True)
        texto = "\n".join(captura.output)
        for nome in ("marcar a parada", "fechar os alertas", "fechar os registros"):
            self.assertIn("monitoramento: falha em " + nome, texto)

    def test_falhas_do_inicio_dizem_quem_falhou(self):
        coletor = self.novo()
        self.addCleanup(coletor.parar)
        coletor.abrir_registros = self.quebra
        coletor.passo = self.quebra
        with self.assertLogs(mc.LOG, "ERROR") as captura:
            coletor.iniciar()
            coletor.parar()
        texto = "\n".join(captura.output)
        for nome in ("abrir registros", "primeira leitura"):
            self.assertIn("monitoramento: falha em " + nome, texto)


if __name__ == "__main__":
    unittest.main()

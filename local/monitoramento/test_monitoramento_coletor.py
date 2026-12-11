"""Coletor: taxas pelo intervalo medido, buffer de 900 amostras, entrega incremental, leitura do motor sem travar
e threads que começam e acabam. Leitor e relógio falsos; o `engine` é o real, com tarefas montadas aqui.
"""

import json
import sys
import tempfile
import threading
import time
import types
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
import engine  # noqa: E402
import monitoramento_coletor as mc  # noqa: E402
from monitoramento_gancho import Medidor  # noqa: E402

GB = 10 ** 9


class Relogio:
    def __init__(self):
        self.mono, self.parede = 500.0, 1_796_122_800.0

    def anda(self, s):
        self.mono += s
        self.parede += s


class LeitorFalso:
    """Contadores que andam um tanto fixo a cada leitura."""

    def __init__(self):
        self.n = 0
        self.quebrados = set()
        self.espaco = [{"id": "sistema", "nome": "C:", "total": 100 * GB, "livre": 40 * GB},
                       {"id": "dados", "nome": "D:", "total": 200 * GB, "livre": 20 * GB}]
        self.trava_espaco = None
        self.pastas = None

    def ler_rapido(self):
        self.n += 1
        n = self.n
        out = {"cpu": (700 * n, 1000 * n), "nucleos": [(900 * n, 1000 * n), (500 * n, 1000 * n)],
               "memoria": {"usada": 8 * GB, "total": 16 * GB}, "swap": {"usada": GB, "total": 4 * GB},
               "rede": {"contadores": {1: (3000 * n, 1500 * n)}, "placas": [{"tipo": "cabo", "mbps": 1000}]},
               "disco": {"le": 500 * n, "grava": 200 * n, "fila": 1}, "ligado_ms": 90_000_000}
        for q in self.quebrados:
            out[q] = None
        return out

    def processos(self):
        return []

    def discos(self):
        return []

    def energia(self):
        return None

    def ler_espaco(self, pastas):
        self.pastas = pastas
        if self.trava_espaco:
            self.trava_espaco.wait(5)
        return self.espaco


def nucleo(**mudar):
    base = {"rede": lambda: {"on": True, "porta": 8080, "enderecos": ["192.0.2.5"], "dominio": False},
            "dwgconv": lambda: True, "bloqueios": lambda: [],
            "backup": lambda: {"auto": False, "intervalo_h": 24, "manter": 14, "tem_destino": False, "copias": 0,
                               "recente": None, "ultimo": None, "espaco": None}}
    base.update(mudar)
    return base


class Base(unittest.TestCase):
    def setUp(self):
        self.dados = Path(tempfile.mkdtemp(prefix="nest-mon-col-"))
        self.r, self.l = Relogio(), LeitorFalso()
        self.motor_ok = unittest.mock.patch.object(engine, "find_motor", lambda: "motor")
        self.motor_ok.start()
        self.addCleanup(self.motor_ok.stop)
        self.c = self.novo()

    def novo(self, **mudar):
        args = dict(leitor=self.l, nucleo=nucleo(), relogio=lambda: self.r.mono, hora=lambda: self.r.parede,
                    pasta=lambda: self.dados)
        args.update(mudar)
        return mc.Coletor(**args)

    def passos(self, n, s=1.0):
        for _ in range(n):
            self.c.passo()
            self.r.anda(s)


class Amostras(Base):
    def test_primeira_leitura_so_serve_de_base(self):
        self.c.passo()
        v = self.c.ao_vivo(0)
        self.assertEqual((v["seq"], v["amostras"]), (0, []))
        self.assertEqual(v["estado"]["saude"]["titulo"], "Coletando dados.")

    def test_amostra_com_taxas_pelo_intervalo_real(self):
        self.c.passo()
        self.r.anda(2.0)
        self.c.passo()
        a = self.c.ao_vivo(0)["amostras"][0]
        self.assertEqual((a["s"], a["dt"], a["t"]), (1, 2000, 1_796_122_802_000))
        self.assertEqual((a["cpu"], a["nucleos"]), (30.0, [10.0, 50.0]))
        self.assertEqual(a["rede"], {"in": 1500.0, "out": 750.0})
        self.assertEqual(a["disco"], {"le": 250.0, "grava": 100.0, "fila": 1})
        self.assertEqual(a["mem"], {"usada": 8 * GB, "total": 16 * GB})
        self.assertEqual(a["swap"], {"usada": GB, "total": 4 * GB})
        self.assertEqual((a["req"], a["telas"]), (None, None))

    def test_intervalo_fora_da_faixa_descarta_as_taxas(self):
        self.c.passo()
        self.r.anda(11.0)
        self.c.passo()
        a = self.c.ao_vivo(0)["amostras"][0]
        self.assertEqual((a["cpu"], a["nucleos"], a["rede"], a["disco"]["le"]), (None, None, None, None))
        self.assertEqual(a["mem"]["usada"], 8 * GB)

    def test_metrica_quebrada_vira_indisponivel_sem_derrubar_as_outras(self):
        self.l.quebrados = {"cpu", "rede"}
        self.passos(3)
        v = self.c.ao_vivo(0)
        a = v["amostras"][-1]
        self.assertEqual((a["cpu"], a["rede"]), (None, None))
        self.assertEqual(a["disco"]["le"], 500.0)
        self.assertIn("cpu", v["estado"]["indisponivel"])
        self.assertIn("rede", v["estado"]["indisponivel"])
        self.assertNotIn("memoria", v["estado"]["indisponivel"])
        self.assertEqual(v["estado"]["placas"], [])

    def test_metrica_que_volta_precisa_de_nova_base(self):
        self.c.passo()
        self.r.anda(1)
        self.l.quebrados = {"cpu"}
        self.c.passo()
        self.r.anda(1)
        self.l.quebrados = set()
        self.c.passo()
        self.assertIsNone(self.c.ao_vivo(0)["amostras"][-1]["cpu"])

    def test_buffer_guarda_900(self):
        self.passos(901)
        v = self.c.ao_vivo(0)
        self.assertEqual((v["seq"], len(v["amostras"]), v["amostras"][0]["s"]), (900, 900, 1))
        self.passos(1)
        v = self.c.ao_vivo(0)
        self.assertEqual((v["seq"], len(v["amostras"]), v["amostras"][0]["s"], v["amostras"][-1]["s"]), (901, 900, 2, 901))


class Entrega(Base):
    def test_so_o_que_veio_depois(self):
        self.passos(6)
        v = self.c.ao_vivo(3)
        self.assertEqual(([a["s"] for a in v["amostras"]], v["seq"], v["parcial"]), ([4, 5], 5, False))
        self.assertEqual(self.c.ao_vivo(5)["amostras"], [])

    def test_pedido_adiante_do_atual_recomeca(self):
        self.passos(4)
        v = self.c.ao_vivo(999)
        self.assertEqual(([a["s"] for a in v["amostras"]], v["parcial"]), ([1, 2, 3], False))

    def test_parcial_quando_ha_buraco(self):
        self.passos(905)   # seq 904; o buffer vai de 5 a 904
        self.assertTrue(self.c.ao_vivo(3)["parcial"])
        self.assertFalse(self.c.ao_vivo(4)["parcial"])
        self.assertFalse(self.c.ao_vivo(0)["parcial"])

    def test_cabecalho(self):
        self.passos(2)
        v = self.c.ao_vivo(0)
        self.assertEqual((v["v"], v["agora"], v["prox_ms"]), (1, 1_796_122_802_000, 1000))
        self.assertRegex(v["vida"], r"^[0-9a-f]{12}$")
        self.assertNotEqual(v["vida"], self.novo().ao_vivo(0)["vida"])
        json.dumps(v, allow_nan=False)

    def test_prox_ms_segue_a_proxima_amostra_com_limites(self):
        self.passos(2)
        for falta, esperado in ((0.6, 650), (0.0, 250), (-5.0, 250), (9.0, 1100)):
            self.c._proxima = self.r.mono + falta
            self.assertEqual(self.c.ao_vivo(0)["prox_ms"], esperado, falta)

    def test_resposta_nao_muda_depois_de_entregue(self):
        self.passos(3)
        v = self.c.ao_vivo(0)
        antes = json.dumps(v)
        self.passos(5)
        self.assertEqual(json.dumps(v), antes)


class Estado(Base):
    def estado(self, n=8):
        self.c.passo_lento()
        self.passos(n)
        return self.c.ao_vivo(0)["estado"]

    def test_chaves_do_contrato(self):
        exemplo = json.loads((HERE / "contrato.json").read_text(encoding="utf-8"))["ao_vivo"]
        real = self.estado()
        self.assertEqual(sorted(real), sorted(exemplo["estado"]))
        self.assertEqual(sorted(self.c.ao_vivo(0)), sorted(exemplo))
        self.assertEqual(sorted(self.c.ao_vivo(0)["amostras"][0]), sorted(exemplo["amostras"][0]))
        for chave in ("saude", "maquina", "motor"):
            self.assertEqual(sorted(real[chave]), sorted(exemplo["estado"][chave]), chave)

    def test_saude_usa_media_memoria_e_o_disco_mais_cheio(self):
        e = self.estado()
        self.assertEqual(e["saude"]["avaliado"], 55)
        self.assertEqual([p["id"] for p in e["saude"]["perdas"]], ["disco"])
        self.assertIn("Disco D: 90% cheio", e["saude"]["texto"])

    def test_disco_do_backup_nao_conta_na_saude_mas_aparece(self):
        backup = {"auto": False, "intervalo_h": 24, "manter": 14, "tem_destino": True, "copias": 2,
                  "recente": {"data": "2026-12-01T03:00:00", "bytes": 48, "sem_fiscal": False}, "ultimo": None,
                  "espaco": {"unidade": "E:", "total": 100, "livre": 1}}
        self.l.espaco = self.l.espaco[:1]
        self.c = self.novo(nucleo=nucleo(backup=lambda: backup))
        e = self.estado()
        self.assertEqual(e["espaco"][-1], {"id": "backup", "nome": "E:", "total": 100, "livre": 1})
        self.assertEqual(e["saude"]["perdas"], [])
        self.assertEqual(e["maquina"]["backup"], {"estado": "desligado", "data": "2026-12-01T03:00:00", "bytes": 48, "copias": 2})

    def test_maquina(self):
        with unittest.mock.patch.object(mc, "INICIO", self.r.mono - 3600):
            m = self.estado(2)["maquina"]
        self.assertEqual((m["endereco"], m["so_local"]), ("192.0.2.5:8080", False))
        self.assertEqual((m["ligado_pc_s"], m["ligado_servidor_s"]), (90_000, 3601))
        self.assertEqual(m["python"], "%d.%d.%d" % sys.version_info[:3])
        self.assertTrue(m["nome"] and m["threads"] >= 1)

    def test_maquina_sem_rede_ligada_ou_sem_leitura(self):
        self.c = self.novo(nucleo=nucleo(rede=lambda: {"on": False, "porta": 8080, "enderecos": ["192.0.2.5"], "dominio": False}))
        m = self.estado(2)["maquina"]
        self.assertEqual((m["endereco"], m["so_local"]), ("127.0.0.1:8080", True))

        def falha():
            raise OSError("x")
        self.c = self.novo(nucleo=nucleo(rede=falha, backup=falha, dwgconv=falha))
        self.l.quebrados = {"ligado_ms"}
        with self.assertLogs(mc.LOG, "ERROR") as log:
            e = self.estado(2)
            self.c.passo_lento()
        self.assertEqual(len(log.records), 3)   # uma vez por falha, mesmo repetindo
        self.assertEqual((e["maquina"]["endereco"], e["maquina"]["backup"], e["maquina"]["ligado_pc_s"]), (None, None, None))
        self.assertEqual({p["id"]: p["valor"] for p in e["pecas"]}["backup"], "—")

    def test_pastas_separam_os_backups(self):
        (self.dados / "store.json").write_bytes(b"x" * 100)
        (self.dados / "logs").mkdir()
        (self.dados / "logs" / "server.log").write_bytes(b"x" * 20)
        (self.dados / "backups" / "2026-12-01").mkdir(parents=True)
        (self.dados / "backups" / "2026-12-01" / "store.json").write_bytes(b"x" * 7)
        e = self.estado(2)
        self.assertEqual(e["pastas"], {"dados_bytes": 120, "backups_bytes": 7})
        self.assertEqual(self.l.pastas["dados"], self.dados)
        self.assertIn("sistema", self.l.pastas)

    def test_motor_do_estado_e_motivos_fixos(self):
        e = self.estado(2)
        self.assertEqual(e["motor"], {"disponivel": True, "rodando": [], "fila": 0, "max_rodando": 2, "max_fila": 6})
        self.assertIn("temperatura_cpu", e["indisponivel"])
        self.assertIn("telas", e["indisponivel"])
        self.assertIsNone(e["processos"])

    def test_procura_o_motor_so_de_tempos_em_tempos(self):
        chamadas = []
        with unittest.mock.patch.object(engine, "find_motor", lambda: chamadas.append(1)):
            self.c.passo_lento()
            self.r.anda(599)
            self.c.passo_lento()
            self.assertEqual(len(chamadas), 1)
            self.r.anda(1)
            self.c.passo_lento()
        self.assertEqual(len(chamadas), 2)


def tarefa(**mudar):
    grupos = {"MDF · 18 mm": {"items": [{}] * 5, "w": 2750, "h": 1850}, "MDF · 6 mm": {"items": [{}] * 2, "w": 2000, "h": 1000}}
    base = dict(started=time.time() - 10, ended=None, stopping=False, seconds=60.0, args=({"groups": grupos}, 16),
                best={"MDF · 18 mm": {"sheets": [[], [], []]}}, lock=threading.Lock())
    base.update(mudar)
    return types.SimpleNamespace(**base)


class Motor(unittest.TestCase):
    def setUp(self):
        with engine.JOBS_LOCK:
            self.antes = dict(engine.JOBS), list(engine.QUEUE)
            engine.JOBS.clear()
            engine.QUEUE.clear()

    def tearDown(self):
        with engine.JOBS_LOCK:
            engine.JOBS.clear()
            engine.JOBS.update(self.antes[0])
            engine.QUEUE[:] = self.antes[1]

    def test_rodando_e_fila(self):
        velha, nova = tarefa(started=time.time() - 30, stopping=True), tarefa()
        engine.JOBS.update(a=nova, b=velha, c=tarefa(ended=time.time()), d=tarefa(started=None))
        engine.QUEUE.append(engine.JOBS["d"])
        m = mc.ler_motor(True)
        self.assertEqual((m["fila"], len(m["rodando"])), (1, 2))
        primeira, segunda = m["rodando"]
        self.assertEqual((primeira["parando"], segunda["parando"]), (True, False))
        self.assertAlmostEqual(segunda["segundos"], 10, delta=1)
        self.assertEqual(segunda["limite_s"], 60.0)
        self.assertEqual(segunda["grupos"], [
            {"nome": "MDF · 18 mm", "pecas": 5, "largura": 2750, "altura": 1850, "chapas": 3},
            {"nome": "MDF · 6 mm", "pecas": 2, "largura": 2000, "altura": 1000, "chapas": None}])

    def test_pedido_torto_nao_derruba(self):
        engine.JOBS["a"] = tarefa(args=({"groups": {"x": "ruim"}}, 1), best={})
        engine.JOBS["b"] = tarefa(args=({}, 1), started=time.time())
        self.assertEqual([len(j["grupos"]) for j in mc.ler_motor(True)["rodando"]], [0, 0])

    def test_trava_da_fila_ocupada_nao_espera(self):
        engine.JOBS_LOCK.acquire()
        try:
            antes = time.monotonic()
            self.assertIsNone(mc.ler_motor(True))
            self.assertLess(time.monotonic() - antes, 1.0)
        finally:
            engine.JOBS_LOCK.release()

    def test_trava_da_tarefa_ocupada_fica_sem_as_chapas(self):
        t = tarefa()
        engine.JOBS["a"] = t
        with t.lock:
            m = mc.ler_motor(True)
        self.assertEqual([g["chapas"] for g in m["rodando"][0]["grupos"]], [None, None])
        self.assertTrue(t.lock.acquire(blocking=False))

    def test_nunca_altera_o_motor(self):
        t = tarefa()
        engine.JOBS["a"] = t
        antes = (dict(t.best), t.args)
        mc.ler_motor(False)
        self.assertEqual((t.best, t.args, list(engine.JOBS)), (antes[0], antes[1], ["a"]))
        self.assertFalse(engine.JOBS_LOCK.locked())


class Threads(Base):
    def criar(self):
        c = mc.Coletor(leitor=self.l, nucleo=nucleo(), pasta=lambda: self.dados, intervalo=0.01, intervalo_lento=0.01)
        self.addCleanup(c.parar)
        return c

    def vivas(self):
        return [t for t in threading.enumerate() if t.name.startswith("monitoramento-")]

    def espera(self, condicao):
        fim = time.monotonic() + 5
        while not condicao():
            self.assertLess(time.monotonic(), fim, "passou do prazo")
            time.sleep(0.01)

    def test_iniciar_amostra_sozinho_e_parar_nao_deixa_thread(self):
        c = self.criar()
        c.iniciar()
        c.iniciar()
        self.assertEqual(len(self.vivas()), 3)   # sem gravação não há o gravador
        self.assertIsNotNone(c.ao_vivo(0)["estado"])
        self.espera(lambda: c.ao_vivo(0)["seq"] >= 5)
        c.parar()
        self.assertEqual(self.vivas(), [])
        parado = c.ao_vivo(0)["seq"]
        time.sleep(0.05)
        self.assertEqual(c.ao_vivo(0)["seq"], parado)

    def test_leitura_lenta_travada_nao_atrasa_as_amostras(self):
        self.l.trava_espaco = threading.Event()
        c = self.criar()
        self.addCleanup(self.l.trava_espaco.set)
        c.iniciar()
        self.espera(lambda: c.ao_vivo(0)["seq"] >= 20)
        self.assertEqual(c.ao_vivo(0)["estado"]["espaco"], [])
        self.l.trava_espaco.set()
        self.espera(lambda: c.ao_vivo(0)["estado"]["espaco"])

    def test_erro_num_passo_nao_mata_a_thread(self):
        c = self.criar()
        original = self.l.ler_rapido
        falhas = []

        def instavel():
            if len(falhas) < 3 and self.l.n >= 2:
                falhas.append(1)
                raise RuntimeError("leitura quebrada")
            return original()

        self.l.ler_rapido = instavel
        with unittest.mock.patch.object(mc.LOG, "exception") as log:
            c.iniciar()
            self.espera(lambda: c.ao_vivo(0)["seq"] >= 5)
            c.parar()
        self.assertEqual((len(falhas), log.call_count), (3, 1))


class ComMedidor(Base):
    """O coletor com o medidor de verdade, os dois no mesmo relógio falso."""

    def setUp(self):
        super().setUp()
        self.medidor = Medidor(relogio=lambda: self.r.mono, hora=lambda: self.r.parede)
        self.bloqueios = [{"ip": "192.0.2.9", "ate": 1_796_123_000.0}]
        self.c = self.novo(medidor=self.medidor, nucleo=nucleo(bloqueios=lambda: self.bloqueios))

    def pedido(self, caminho="/api/eu", metodo="GET", status=200, ms=5.0, aba=None):
        self.medidor.observar(metodo, caminho, status, ms, 1, "192.0.2.10", "completo", "Windows", aba)

    def test_amostra_leva_os_pedidos_do_segundo_e_as_telas(self):
        self.c.passo()
        self.pedido("/api/presence", "POST", aba="aaaaaaaa-1111")
        self.pedido(status=500)
        self.r.anda(1)
        self.c.passo()
        a = self.c.ao_vivo(0)["amostras"][-1]
        self.assertEqual((a["req"], a["telas"]), ({"n": 2, "erros": 1}, 1))
        self.r.anda(1)
        self.c.passo()
        self.assertEqual(self.c.ao_vivo(0)["amostras"][-1]["req"], {"n": 0, "erros": 0})

    def test_estado_traz_os_blocos_dos_pedidos(self):
        self.c.passo_lento()
        self.c.passo()
        for _ in range(20):
            self.pedido("/api/store", "POST", ms=400)
        self.pedido("/api/presence", "POST", aba="aaaaaaaa-1111")
        self.r.anda(1)
        self.c.passo()
        e = self.c.ao_vivo(0)["estado"]
        self.assertEqual(e["sessoes"]["agora"], 1)
        self.assertEqual(e["rotas"][0]["rota"], "/api/store")
        self.assertEqual(e["seguranca"]["bloqueados"], [{"ip": "192.0.2.9", "ate": 1_796_123_000_000}])
        self.assertEqual(e["seguranca"]["rede"], {"on": True, "porta": 8080, "dominio": False})
        self.assertEqual([x["id"] for x in e["caminho"]["etapas"]], ["store", "eps", "dwg", "motor"])
        self.assertIn("api", [p["id"] for p in e["saude"]["perdas"]])
        self.assertEqual({p["id"]: p["nivel"] for p in e["pecas"]}["store"], "atencao")
        self.assertNotIn("saude_pedidos", e)
        self.assertNotIn("req", e["indisponivel"])
        self.assertNotIn("rotas", e["indisponivel"])
        self.assertIn("latencia", e["indisponivel"])
        self.assertIsNone(e["processos"])

    def test_chaves_do_contrato_com_dados(self):
        exemplo = json.loads((HERE / "contrato.json").read_text(encoding="utf-8"))["ao_vivo"]["estado"]
        self.c.passo()
        for _ in range(20):
            self.pedido("/api/store", "POST")
        self.pedido("/api/store", "POST", status=500)
        self.pedido("/api/login", "POST", status=401)
        self.pedido("/api/presence", "POST", aba="aaaaaaaa-1111")
        self.r.anda(1)
        self.c.passo()
        e = self.c.ao_vivo(0)["estado"]
        self.assertEqual(sorted(e), sorted(exemplo))
        for bloco in ("sessoes", "caminho", "seguranca", "calor"):
            self.assertEqual(sorted(e[bloco]), sorted(exemplo[bloco]), bloco)
        for bloco, sub in (("sessoes", "lista"), ("seguranca", "eventos"), ("caminho", "etapas"), ("caminho", "grupos")):
            self.assertEqual(sorted(e[bloco][sub][0]), sorted(exemplo[bloco][sub][0]), (bloco, sub))
        for bloco in ("rotas", "erros", "eventos"):
            self.assertEqual(sorted(e[bloco][0]), sorted(exemplo[bloco][0]), bloco)
        json.dumps(e, allow_nan=False)

    def test_nucleo_sem_bloqueios_ou_rede(self):
        def falha():
            raise OSError("x")

        with self.assertLogs(mc.LOG, "ERROR"):
            self.c = self.novo(medidor=self.medidor, nucleo=nucleo(bloqueios=falha, rede=falha))
            self.c.passo_lento()
            self.c.passo()
        s = self.c.ao_vivo(0)["estado"]["seguranca"]
        self.assertEqual((s["bloqueados"], s["rede"]), (None, None))

    def eventos(self):
        return [(x["tipo"], x["texto"]) for x in self.c.ao_vivo(0)["estado"]["eventos"]]

    def passa(self):
        self.r.anda(1)
        self.c.passo()

    def test_eventos_do_motor_e_duracao(self):
        with engine.JOBS_LOCK:
            antes = dict(engine.JOBS)
            engine.JOBS.clear()
        try:
            engine.JOBS["velha"] = tarefa(started=time.time() - 50, ended=time.time() - 40, error="")
            engine.JOBS["andando"] = tarefa(error="")
            self.c.passo()
            self.passa()
            self.assertEqual(self.eventos(), [])   # o que já estava lá não vira acontecimento
            nova = engine.JOBS["nova"] = tarefa(started=time.time() - 3, error="")
            engine.JOBS["fila"] = tarefa(started=None, error="")
            self.passa()
            self.assertEqual(self.eventos(), [("motor", "Encaixe iniciado · 7 peças")])
            nova.ended = nova.started + 2.5
            self.passa()
            self.assertEqual(self.eventos()[0], ("motor", "Encaixe terminado em 2,5 s"))
            engine.JOBS["relampago"] = tarefa(started=time.time() - 1, ended=time.time(), error="")
            engine.JOBS["ruim"] = tarefa(started=time.time() - 9, ended=time.time(), error="motor falhou em C:/segredo")
            self.passa()
            textos = [t for _, t in self.eventos()[:4]]
            self.assertIn("Encaixe terminou com erro", textos)
            self.assertNotIn("segredo", " ".join(textos))
            self.passa()
            motor = next(x for x in self.c.ao_vivo(0)["estado"]["caminho"]["etapas"] if x["id"] == "motor")
            self.assertEqual((motor["n"], motor["p95"]), (2, None))   # só os que deram certo
            self.assertAlmostEqual(motor["ultimo_ms"], 1000, delta=100)
            for i in range(20):
                engine.JOBS["x%d" % i] = tarefa(started=time.time() - 4, ended=time.time(), error="")
            self.passa()
            motor = next(x for x in self.c.ao_vivo(0)["estado"]["caminho"]["etapas"] if x["id"] == "motor")
            self.assertEqual(motor["n"], 22)
            self.assertAlmostEqual(motor["p95"], 4000, delta=100)
        finally:
            with engine.JOBS_LOCK:
                engine.JOBS.clear()
                engine.JOBS.update(antes)

    def test_eventos_do_backup(self):
        resumo = {"auto": True, "intervalo_h": 24, "manter": 3, "tem_destino": True, "copias": 1, "recente": None,
                  "ultimo": {"quando": "2026-12-01T03:00:00", "ok": True}, "espaco": None}
        self.c = self.novo(medidor=self.medidor, nucleo=nucleo(backup=lambda: resumo))
        self.c.passo()
        self.c.passo_lento()
        self.passa()
        self.assertEqual(self.eventos(), [])
        resumo["ultimo"] = {"quando": "2026-12-02T03:00:00", "ok": False}
        self.c.passo_lento()
        self.c.passo_lento()
        self.passa()
        self.assertEqual(self.eventos(), [("backup", "Backup automático falhou")])
        resumo["ultimo"] = {"quando": "2026-12-02T03:05:00", "ok": True}
        self.c.passo_lento()
        self.passa()
        self.assertEqual(self.eventos()[0], ("backup", "Backup automático feito"))


if __name__ == "__main__":
    unittest.main()

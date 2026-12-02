"""Gancho do núcleo para módulos locais: ciclo de vida (iniciar/parar), funções de leitura entregues ao módulo, a
medição de cada pedido e o log das consultas ao vivo. Monta um módulo "vigia" numa pasta temporária; o registro das
chamadas fica no módulo falso `gancho_registro`, que sobrevive às recargas.
"""

import http.client
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import types
import unittest
import unittest.mock
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NEST_DATA", tempfile.mkdtemp(prefix="nest-gancho-"))
import server  # noqa: E402

STUB = """
import gancho_registro as r

def iniciar(nucleo):
    r.copias += 1
    eu = r.copias
    r.eventos.append(("iniciar", eu))
    r.nucleo = nucleo
    if r.falha_iniciar:
        raise RuntimeError("falha ao iniciar")
    if r.sem_observador:
        return None
    return lambda *a, eu=eu: r.eventos.append(("req", eu))

def parar(final):
    r.eventos.append(("parar", final))
    if r.falha_parar:
        raise RuntimeError("falha ao parar")

def handle(method, rest, body, ctx):
    return {}
"""
COMUM = "def handle(method, rest, body, ctx):\n    return {}\n"


class Base(unittest.TestCase):
    def setUp(self):
        self._env = {k: os.environ.get(k) for k in ("NEST_LOCAL", "NEST_LOCAL_DIR", "NEST_DATA", "NEST_MODULES")}
        self.data = Path(tempfile.mkdtemp(prefix="nest-gancho-data-"))
        self.mods = Path(tempfile.mkdtemp(prefix="nest-gancho-mods-"))
        os.environ.update(NEST_DATA=str(self.data), NEST_LOCAL_DIR=str(self.mods), NEST_LOCAL="1")
        os.environ.pop("NEST_MODULES", None)
        self.r = types.ModuleType("gancho_registro")
        self.r.eventos, self.r.copias, self.r.nucleo = [], 0, None
        self.r.falha_iniciar = self.r.falha_parar = self.r.sem_observador = False
        sys.modules["gancho_registro"] = self.r
        self.modulo("vigia", STUB)
        server._LOCAL_MODS.clear()
        server._desligar_ganchos()

    def tearDown(self):
        self.r.falha_parar = False
        server._desligar_ganchos()
        server._LOCAL_MODS.clear()
        sys.modules.pop("gancho_registro", None)
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self.mods, ignore_errors=True)

    def modulo(self, nome, codigo):
        (self.mods / nome).mkdir(exist_ok=True)
        (self.mods / nome / "api.py").write_text(codigo, encoding="utf-8")

    def ligar(self):
        server._GANCHO["on"] = True
        return server.local_modules()

    def nomes(self):
        return [n for n, _ in server.OBSERVADORES]

    def tipos(self):
        return [e[0] for e in self.r.eventos]


class CicloDeVida(Base):
    def test_desligado_nada_inicia(self):
        self.assertIn("vigia", server.local_modules())
        self.assertEqual((self.r.eventos, server.OBSERVADORES), ([], ()))

    def test_inicia_uma_vez_e_registra_o_observador(self):
        for _ in range(3):
            self.ligar()
        self.assertEqual(self.r.eventos, [("iniciar", 1)])
        self.assertEqual(self.nomes(), ["vigia"])
        server.OBSERVADORES[0][1]()
        self.assertEqual(self.r.eventos[-1], ("req", 1))

    def test_sem_observador_ainda_recebe_parar(self):
        self.r.sem_observador = True
        self.ligar()
        self.assertEqual(server.OBSERVADORES, ())
        os.environ.pop("NEST_LOCAL")
        server.local_modules()
        self.assertEqual(self.r.eventos, [("iniciar", 1), ("parar", False)])

    def test_modulo_sem_iniciar_fica_de_fora(self):
        self.modulo("comum", COMUM)
        mods = self.ligar()
        self.assertEqual(sorted(mods), ["comum", "vigia"])
        self.assertEqual(self.nomes(), ["vigia"])
        self.assertNotIn("comum", server._LIGADOS)

    def test_api_alterado_troca_o_observador(self):
        self.ligar()
        alvo = self.mods / "vigia" / "api.py"
        novo = alvo.stat().st_mtime_ns + 5_000_000_000
        os.utime(alvo, ns=(novo, novo))
        server.local_modules()
        self.assertEqual(self.r.eventos, [("iniciar", 1), ("parar", False), ("iniciar", 2)])
        self.assertEqual(len(server.OBSERVADORES), 1)
        server.OBSERVADORES[0][1]()
        self.assertEqual(self.r.eventos[-1], ("req", 2))

    def test_restaurar_backup_deixa_um_so(self):
        self.ligar()
        server.caches_limpar()
        server.local_modules()
        server.local_modules()
        self.assertEqual(self.tipos(), ["iniciar", "parar", "iniciar"])
        self.assertEqual(len(server.OBSERVADORES), 1)

    def test_modulo_removido_para(self):
        self.ligar()
        shutil.rmtree(self.mods / "vigia")
        server.local_modules()
        self.assertEqual(self.r.eventos, [("iniciar", 1), ("parar", False)])
        self.assertEqual((server.OBSERVADORES, server._LIGADOS), ((), {}))

    def test_nest_local_desligado_para(self):
        self.ligar()
        os.environ.pop("NEST_LOCAL")
        server.local_modules()
        self.assertEqual(self.tipos(), ["iniciar", "parar"])
        self.assertEqual(server.OBSERVADORES, ())

    def test_copia_velha_nao_volta(self):
        velhos = self.ligar()
        server.caches_limpar()
        server.local_modules()
        server._sincronizar_ganchos(velhos)   # outra thread chegando atrasada com a lista antiga
        self.assertEqual(self.tipos(), ["iniciar", "parar", "iniciar"])
        server.OBSERVADORES[0][1]()
        self.assertEqual(self.r.eventos[-1], ("req", 2))

    def test_falha_ao_iniciar_nao_derruba_nem_repete(self):
        self.r.falha_iniciar = True
        with unittest.mock.patch.object(server, "_file_log") as log:
            self.assertIn("vigia", self.ligar())
            server.local_modules()
        self.assertEqual(self.r.eventos, [("iniciar", 1)])
        self.assertEqual(server.OBSERVADORES, ())
        self.assertEqual(log.return_value.exception.call_count, 1)

    def test_falha_ao_parar_nao_derruba(self):
        self.ligar()
        self.r.falha_parar = True
        server.caches_limpar()
        with unittest.mock.patch.object(server, "_file_log") as log:
            server.local_modules()
        self.assertEqual(self.tipos(), ["iniciar", "parar", "iniciar"])
        self.assertEqual(log.return_value.exception.call_count, 1)
        self.assertEqual(len(server.OBSERVADORES), 1)

    def test_desligar_e_final_e_nao_religa(self):
        self.ligar()
        server._desligar_ganchos()
        server.local_modules()
        self.assertEqual(self.r.eventos, [("iniciar", 1), ("parar", True)])
        self.assertEqual((server.OBSERVADORES, server._LIGADOS, server._GANCHO["on"]), ((), {}, False))

    def test_pedidos_ao_mesmo_tempo_iniciam_uma_copia(self):
        server._GANCHO["on"] = True
        ts = [threading.Thread(target=server.local_modules) for _ in range(8)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(10)
        server.local_modules()
        self.assertEqual(len(server.OBSERVADORES), 1)
        self.assertEqual(self.tipos().count("iniciar") - self.tipos().count("parar"), 1)


class Medicao(unittest.TestCase):
    """Cada pedido terminado chama os observadores com (método, caminho, status, ms, bytes, ip, papel, ua, aba)."""

    protocolo = "HTTP/1.0"

    def setUp(self):
        self._env = {k: os.environ.get(k) for k in ("NEST_LOCAL", "NEST_DATA", "NEST_HOSTS")}
        os.environ["NEST_DATA"] = tempfile.mkdtemp(prefix="nest-gancho-med-")
        os.environ.pop("NEST_LOCAL", None)
        os.environ.pop("NEST_HOSTS", None)
        self.erros = erros = []
        protocolo = self.protocolo

        class Servidor(ThreadingHTTPServer):
            def handle_error(inner, request, client_address):
                erros.append(sys.exc_info()[0])

        class Pedidos(server.Handler):
            protocol_version = protocolo

        self.srv = Servidor(("127.0.0.1", 0), Pedidos)
        self.Pedidos = Pedidos
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.visto, self.chegou = [], threading.Event()
        server.NET_ON = False
        server.SESSIONS.clear()
        server.FAILS.clear()
        server._FALHAS_OBS.clear()
        mudo = unittest.mock.patch("builtins.print")
        mudo.start()
        self.addCleanup(mudo.stop)

    def tearDown(self):
        server.OBSERVADORES = ()
        server.NET_ON = False
        server.SESSIONS.clear()
        server.FAILS.clear()
        self.srv.shutdown()
        self.srv.server_close()
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def guarda(self, *dados):
        self.visto.append(dados)
        self.chegou.set()

    def observar(self):
        server.OBSERVADORES = (("teste", self.guarda),)

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            h = {"Host": "127.0.0.1:%d" % self.port, **(headers or {})}
            c.request(method, path, body=body, headers=h)
            r = c.getresponse()
            cabecalhos = {k.lower(): v for k, v in r.getheaders() if k.lower() not in ("date", "server")}
            return r.status, r.read(), cabecalhos
        finally:
            c.close()

    def espera(self, quantos):
        fim = time.monotonic() + 5
        while len(self.visto) < quantos:
            self.assertLess(time.monotonic(), fim, "o observador não foi chamado")
            time.sleep(0.01)

    def pedido(self, *args, **kw):
        antes = len(self.visto)
        resposta = self.req(*args, **kw)
        self.espera(antes + 1)
        return resposta, self.visto[antes]

    def casos(self):
        modificado = self.req("GET", "/app.js")[2]["last-modified"]
        return (("GET", "/api/eu", None, None), ("HEAD", "/app.js", None, None),
                ("POST", "/api/presence", b'{"tab": "aaaaaaaa-1111"}', None),
                ("GET", "/app.js", None, {"If-Modified-Since": modificado}), ("GET", "/nao-existe", None, None),
                ("POST", "/api/x", b"", {"Content-Length": str(server.MAX_BODY + 1)}))

    def test_sem_observador_nada_muda_e_nenhum_relogio_e_lido(self):
        casos = self.casos()
        with unittest.mock.patch.object(server.time, "perf_counter") as relogio:
            sem = [self.req(m, c, body=b, headers=h) for m, c, b, h in casos]
        self.assertEqual(relogio.call_count, 0)
        self.observar()
        com = [self.pedido(m, c, body=b, headers=h)[0] for m, c, b, h in casos]
        self.assertEqual(sem, com)
        self.assertEqual([r[0] for r in sem], [200, 200, 200, 304, 404, 413])

    def test_o_que_chega_ao_observador(self):
        casos = self.casos()
        self.observar()
        for metodo, caminho, corpo, cab in casos:
            (status, recebido, _), visto = self.pedido(metodo, caminho, body=corpo, headers=cab)
            m, c, st, ms, n, ip = visto[:6]
            self.assertEqual((m, c, st, ip), (metodo, caminho, status, "127.0.0.1"), caminho)
            self.assertEqual(n, 0 if metodo == "HEAD" or status == 304 else len(recebido), caminho)
            self.assertTrue(0 <= ms < 5000)

    def test_um_aviso_por_pedido(self):
        self.observar()
        self.pedido("GET", "/api/eu")
        self.pedido("GET", "/api/eu")
        time.sleep(0.1)
        self.assertEqual(len(self.visto), 2)

    def test_latencia_medida(self):
        self.observar()
        original = self.Pedidos._json

        def lento(h, *a, **kw):
            time.sleep(0.25)
            return original(h, *a, **kw)

        with unittest.mock.patch.object(self.Pedidos, "_json", lento):
            ms = self.pedido("GET", "/api/eu")[1][3]
        self.assertTrue(250 <= ms < 1500, ms)

    def test_papel_caminho_agente_e_aba(self):
        self.observar()
        visto = self.pedido("GET", "/api/eu?segredo=1", headers={"User-Agent": "A" * 400, "X-Tab": "aaaaaaaa-1111"})[1]
        self.assertEqual(visto[1], "/api/eu")
        self.assertEqual(visto[6:], ("maquina", "A" * 300, "aaaaaaaa-1111"))
        for ruim in ("curta", "aaaaaaaa 1111", "a" * 65):
            self.assertIsNone(self.pedido("GET", "/api/eu", headers={"X-Tab": ruim})[1][8], ruim)
        visto = self.pedido("GET", "/" + "b" * 400)[1]
        self.assertEqual((visto[1], visto[2], visto[7]), ("/" + "b" * 299, 404, ""))

    def test_ip_do_tunel_so_se_for_um_ip(self):
        self.observar()
        tunel = {"Host": "abc.trycloudflare.com", "Cf-Connecting-Ip": "200.1.2.3"}
        visto = self.pedido("GET", "/api/eu", headers=tunel)[1]
        self.assertEqual((visto[2], visto[5], visto[6]), (421, "200.1.2.3", None))
        tunel["Cf-Connecting-Ip"] = "<script>"
        self.assertEqual(self.pedido("GET", "/api/eu", headers=tunel)[1][5], "")

    def test_nunca_entrega_senha_nem_cookie(self):
        self.observar()
        server.NET_ON = True
        tunel = {"Host": "abc.trycloudflare.com", "Cf-Connecting-Ip": "200.1.2.3", "Cookie": "nest_s=cookie-secreto"}
        corpo = json.dumps({"usuario": "usuario-secreto", "senha": "senha-secreta"}).encode()
        visto = self.pedido("POST", "/api/login", body=corpo, headers=tunel)[1]
        self.assertEqual((visto[1], visto[2], visto[6]), ("/api/login", 401, None))
        for proibido in ("senha-secreta", "usuario-secreto", "cookie-secreto"):
            self.assertNotIn(proibido, repr(visto))

    def test_observador_com_erro_nao_afeta_a_resposta_nem_os_outros(self):
        def ruim(*a):
            raise RuntimeError("observador quebrado")

        sem_erro = self.req("GET", "/api/eu")
        server.OBSERVADORES = (("ruim", ruim), ("bom", self.guarda))
        with unittest.mock.patch.object(server, "_file_log") as log:
            primeiro = self.pedido("GET", "/api/eu")[0]
            segundo = self.pedido("GET", "/api/eu")[0]
        self.assertEqual((primeiro, segundo), (sem_erro, sem_erro))
        self.assertEqual(log.return_value.exception.call_count, 1)
        self.assertEqual(self.erros, [])

    def test_falha_ao_juntar_os_dados_tambem_nao_afeta(self):
        self.observar()
        with unittest.mock.patch.object(self.Pedidos, "_client_ip", side_effect=RuntimeError("x")), \
                unittest.mock.patch.object(server, "_file_log") as log:
            self.assertEqual(self.req("GET", "/api/eu")[0], 200)
            self.assertEqual(self.req("GET", "/api/eu")[0], 200)
            time.sleep(0.2)
        self.assertEqual((self.visto, self.erros), ([], []))
        self.assertEqual(log.return_value.exception.call_count, 1)

    def test_linha_de_pedido_malformada(self):
        self.observar()
        with socket.create_connection(("127.0.0.1", self.port), timeout=10) as s:
            s.sendall(b"isto nao e um pedido http valido\r\n\r\n")
            resposta = b""
            while True:
                parte = s.recv(65536)
                if not parte:
                    break
                resposta += parte
        self.assertIn(b"400", resposta)
        self.espera(1)
        m, caminho, status, _ms, _n, ip, papel, ua, aba = self.visto[0]
        self.assertEqual((m, caminho, status, ip, papel, ua, aba), ("", "", 400, "127.0.0.1", None, "", None))
        self.assertEqual(self.erros, [])

    def test_conexao_que_cai_no_meio_vira_status_zero(self):
        self.observar()

        def cai(h, *a, **kw):
            h.send_response(200)
            raise ConnectionResetError("cliente saiu")

        with unittest.mock.patch.object(self.Pedidos, "_json", cai):
            self.assertRaises((http.client.HTTPException, ConnectionError), self.req, "GET", "/api/eu")
            self.espera(1)
            time.sleep(0.1)
        self.assertEqual(self.visto[0][1:3], ("/api/eu", 0))
        self.assertEqual((len(self.visto), self.erros), (1, [ConnectionResetError]))   # o erro segue o caminho de sempre


    def test_log_diz_qual_observador_falhou(self):
        def ruim(*a):
            raise RuntimeError("observador quebrado")

        server.OBSERVADORES = (("ruim", ruim),)
        with unittest.mock.patch.object(server, "_file_log") as log:
            self.req("GET", "/api/eu")
            time.sleep(0.2)
        self.assertEqual(log.return_value.exception.call_args.args, ("observador de pedidos (%s) falhou", "ruim"))

    def test_log_da_falha_ao_juntar_os_dados_usa_o_nome_do_servidor(self):
        self.observar()
        with unittest.mock.patch.object(self.Pedidos, "_client_ip", side_effect=RuntimeError("x")), \
                unittest.mock.patch.object(server, "_file_log") as log:
            self.req("GET", "/api/eu")
            time.sleep(0.2)
        self.assertEqual(log.return_value.exception.call_args.args, ("observador de pedidos (%s) falhou", "servidor"))


class MedicaoKeepAlive(Medicao):
    protocolo = "HTTP/1.1"

    def test_espera_entre_pedidos_nao_conta_e_nada_passa_de_um_para_o_outro(self):
        self.observar()
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(c.close)
        host = {"Host": "127.0.0.1:%d" % self.port}
        c.request("GET", "/api/eu", headers=dict(host, **{"X-Tab": "aaaaaaaa-1111", "User-Agent": "um"}))
        c.getresponse().read()
        time.sleep(0.5)
        c.request("GET", "/outro", headers={"Host": "mau.exemplo.com"})
        c.getresponse().read()
        self.espera(2)
        segundo = self.visto[1]
        self.assertEqual((segundo[1], segundo[2], segundo[6], segundo[7], segundo[8]), ("/outro", 421, None, "", None))
        self.assertLess(segundo[3], 400)


class Partida(Base):
    def test_main_inicia_antes_de_atender_e_para_ao_sair(self):
        visto = []

        class Falso:
            def __init__(self, *a):
                pass

            def serve_forever(inner):
                visto.append((list(self.r.eventos), server._GANCHO["on"]))
                raise KeyboardInterrupt

        cwd = os.getcwd()
        self.addCleanup(os.chdir, cwd)
        net = server.NET_ON
        self.addCleanup(setattr, server, "NET_ON", net)
        with unittest.mock.patch.object(server, "Server", Falso), \
                unittest.mock.patch.object(server, "backup_loop", lambda: None), \
                unittest.mock.patch.object(server.store, "snapshot", lambda: None), \
                unittest.mock.patch("builtins.print"):
            self.assertRaises(KeyboardInterrupt, server.main)
        self.assertEqual(visto, [([("iniciar", 1)], True)])
        self.assertEqual(self.r.eventos, [("iniciar", 1), ("parar", True)])


class Nucleo(Base):
    def test_funcoes_entregues(self):
        self.ligar()
        self.assertEqual(sorted(self.r.nucleo), ["backup", "bloqueios", "dwgconv", "rede"])

    def test_bloqueios_so_os_ativos_e_sem_contagem(self):
        self.ligar()
        agora = time.time()
        server.FAILS.clear()
        self.addCleanup(server.FAILS.clear)
        server.FAILS.update({"10.0.0.1": [0, agora + 100], "10.0.0.2": [3, 0.0], "10.0.0.3": [0, agora - 1]})
        self.assertEqual(self.r.nucleo["bloqueios"](), [{"ip": "10.0.0.1", "ate": agora + 100}])

    def test_rede_sem_o_dominio(self):
        self.ligar()
        with unittest.mock.patch.dict(os.environ, {"NEST_HOSTS": "segredo.exemplo.com"}), \
                unittest.mock.patch.object(server, "lan_addresses", lambda: ["192.0.2.5"]):
            r = self.r.nucleo["rede"]()
        self.assertEqual(r, {"on": server.NET_ON, "porta": server.PORT, "enderecos": ["192.0.2.5"], "dominio": True})
        with unittest.mock.patch.dict(os.environ, {"NEST_HOSTS": ""}):
            self.assertIs(self.r.nucleo["rede"]()["dominio"], False)

    def test_dwgconv(self):
        self.ligar()
        with unittest.mock.patch.object(server, "find_dwgconv", lambda: "C:/x/dwgconv.exe"):
            self.assertIs(self.r.nucleo["dwgconv"](), True)
        with unittest.mock.patch.object(server, "find_dwgconv", lambda: None):
            self.assertIs(self.r.nucleo["dwgconv"](), False)

    def test_backup_sem_destino(self):
        self.ligar()
        r = self.r.nucleo["backup"]()
        self.assertEqual(r, {"auto": False, "intervalo_h": 24, "manter": 14, "tem_destino": False, "copias": 0,
                             "recente": None, "ultimo": None, "espaco": None})

    def test_backup_nao_entrega_caminho_erro_nem_senha(self):
        self.ligar()
        destino = Path(tempfile.mkdtemp(prefix="nest-gancho-bkp-"))
        self.addCleanup(shutil.rmtree, destino, True)
        (destino / "cutflow-2026-01-02-030405.cfbak").write_bytes(b"x" * 10)
        (destino / "cutflow-2026-01-01-030405-sem-fiscal.cfbak").write_bytes(b"x" * 20)
        server.backup.gravar_config({"auto": True, "intervalo_h": 12, "manter": 3, "destino": str(destino),
                                     "senha": server.backup.guardar_senha("frase-secreta")})
        with unittest.mock.patch.object(server, "BACKUP_LAST", {"quando": "2026-01-02T03:04:05", "ok": False,
                                                                 "erro": "sem acesso a %s" % destino}):
            r = self.r.nucleo["backup"]()
        self.assertEqual((r["auto"], r["intervalo_h"], r["manter"], r["tem_destino"], r["copias"]), (True, 12, 3, True, 2))
        self.assertEqual(r["recente"], {"data": "2026-01-02T03:04:05", "bytes": 10, "sem_fiscal": False})
        self.assertEqual(r["ultimo"], {"quando": "2026-01-02T03:04:05", "ok": False})
        self.assertGreater(r["espaco"]["total"], r["espaco"]["livre"])
        texto = json.dumps(r)
        for proibido in (destino.name, "frase-secreta", "dpapi:", "b64:", "sem acesso"):
            self.assertNotIn(proibido, texto)

    def test_espaco_so_de_pasta_local_existente(self):
        self.assertIsNone(server._espaco_local(""))
        self.assertIsNone(server._espaco_local(r"\\servidor\pasta"))
        self.assertIsNone(server._espaco_local("//servidor/pasta"))
        self.assertIsNone(server._espaco_local(str(self.data / "nao-existe")))
        r = server._espaco_local(str(self.data))
        self.assertEqual(sorted(r), ["livre", "total", "unidade"])
        self.assertNotIn(self.data.name, r["unidade"])

    @unittest.skipUnless(os.name == "nt", "unidade de rede mapeada só existe no Windows")
    def test_unidade_de_rede_mapeada_nao_e_consultada(self):
        import ctypes
        with unittest.mock.patch.object(ctypes.windll.kernel32, "GetDriveTypeW", lambda *a: 4):
            self.assertIsNone(server._espaco_local(str(self.data)))


class Registro(Base):
    def linhas(self, caminho):
        h = server.Handler.__new__(server.Handler)
        h.path = caminho
        with unittest.mock.patch.object(server, "_file_log") as log, unittest.mock.patch("builtins.print"), \
                unittest.mock.patch.object(server.Handler, "log_date_time_string", lambda s: "agora"):
            h.log_message('"%s" %s', "GET", "200")
        return log.return_value.info.call_count

    def test_consulta_ao_vivo_nao_enche_o_registro(self):
        self.assertEqual(self.linhas("/api/local/monitoramento/ao-vivo/0"), 0)
        self.assertEqual(self.linhas("/api/local/monitoramento/ao-vivo/123456"), 0)

    def test_o_resto_continua_registrado(self):
        for caminho in ("/api/local/monitoramento/historico/24h", "/api/local/monitoramento", "/api/local/demandas",
                        "/index.html", "/x?u=/api/local/monitoramento/ao-vivo/1"):
            self.assertEqual(self.linhas(caminho), 1, caminho)


class MensagensDoCiclo(Base):
    def test_o_log_diz_quem_nao_iniciou_e_quem_nao_parou(self):
        self.r.falha_iniciar = True
        with unittest.mock.patch.object(server, "_file_log") as log:
            self.ligar()
        self.assertEqual(log.return_value.exception.call_args.args, ("módulo local %s não iniciou", "vigia"))
        self.r.falha_iniciar = False
        server._desligar_ganchos()
        server._LOCAL_MODS.clear()
        self.ligar()
        self.r.falha_parar = True
        server.caches_limpar()
        with unittest.mock.patch.object(server, "_file_log") as log:
            server.local_modules()
        self.assertEqual(log.return_value.exception.call_args.args, ("módulo local %s não parou direito", "vigia"))


class LeiturasDoNucleo(unittest.TestCase):
    def test_bloqueio_que_acaba_agora_ja_nao_vale(self):
        agora = 1_800_000_000.0
        server.FAILS.clear()
        self.addCleanup(server.FAILS.clear)
        server.FAILS.update({"10.0.0.1": [0, agora], "10.0.0.2": [0, agora + 0.5]})
        with unittest.mock.patch.object(server.time, "time", return_value=agora):
            self.assertEqual(server.bloqueios_ativos(), [{"ip": "10.0.0.2", "ate": agora + 0.5}])

    def test_pasta_de_rede_nem_e_consultada(self):
        with unittest.mock.patch.object(server.shutil, "disk_usage") as uso:
            for pasta in ("\\\\servidor\\copias", "//servidor/copias", ""):
                self.assertIsNone(server._espaco_local(pasta), pasta)
        uso.assert_not_called()

    def test_unidade_e_so_a_unidade(self):
        pasta = tempfile.mkdtemp(prefix="nest-espaco-")
        self.addCleanup(shutil.rmtree, pasta, True)
        r = server._espaco_local(pasta)
        self.assertEqual((r["unidade"], sorted(r)), (Path(pasta).drive or "/", ["livre", "total", "unidade"]))
        self.assertIsNone(server._espaco_local(os.path.join(pasta, "nao-existe")))

    def test_falha_de_observador_sai_uma_vez_por_nome_e_tipo(self):
        server._FALHAS_OBS.clear()
        self.addCleanup(server._FALHAS_OBS.clear)
        with unittest.mock.patch.object(server, "_file_log") as log:
            server._falha_observador("x", ValueError("a"))
            server._falha_observador("x", ValueError("b"))
            server._falha_observador("x", KeyError("c"))
            server._falha_observador("y", ValueError("d"))
        self.assertEqual(log.return_value.exception.call_count, 3)


if __name__ == "__main__":
    unittest.main()

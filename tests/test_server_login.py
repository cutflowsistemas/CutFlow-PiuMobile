"""Servidor: sessão e login por usuário, porteiro (_auth_ok, _operador_ok), arquivos da tela de entrada e dos módulos.

Complementa test_usuarios.py com o que a mutação do server.py mostrou sem teste: limites exatos (5 erros, 200 sessões,
validade), formato do que é gravado, cabeçalhos e HEAD, e a regra de que toda recusa responde uma vez só.
"""
import json, os, socket, sys, tempfile, threading, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.environ.get("NEST_SRC") or str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ.setdefault("NEST_DATA", tempfile.mkdtemp(prefix="nest-srvlogin-"))
import _remoto
import server
import usuarios
from http.server import ThreadingHTTPServer

CONHECIDOS = usuarios.modulos_conhecidos()
DOM = "painel.exemplo.com.br"
CRLF2 = bytes([13, 10, 13, 10])   # fim do cabeçalho HTTP


class Dados(unittest.TestCase):
    """Cada teste com o próprio NEST_DATA e o estado do servidor limpo."""
    def setUp(self):
        self._old = os.environ.get("NEST_DATA")
        self.data = Path(tempfile.mkdtemp(prefix="nest-sl-")) / "dados" / "fundo"   # pasta que ainda não existe
        os.environ["NEST_DATA"] = str(self.data)
        server.SESSIONS.clear()
        server.FAILS.clear()
        usuarios._CACHE.clear()

    def tearDown(self):
        os.environ["NEST_DATA"] = self._old
        server.SESSIONS.clear()
        server.FAILS.clear()
        usuarios._CACHE.clear()

    def cria(self, login="ana", **kw):
        return _remoto.usuario(login, kw.pop("modulos", ["demandas"]), **kw)


class RedeETokens(Dados):
    def test_net_config_so_aceita_dict_com_on_verdadeiro(self):
        self.assertEqual(server.net_config(), {"on": False})   # sem arquivo
        self.data.mkdir(parents=True, exist_ok=True)
        arq = self.data / "rede.json"
        for conteudo, esperado in (('{"on": true}', True), ('{"on": false}', False), ('{"on": "sim"}', False), ('{"on": 1}', False),
                                   ('[1, 2]', False), ('"texto"', False), ('{}', False), ('lixo', False)):
            arq.write_text(conteudo, encoding="utf-8")
            self.assertEqual(server.net_config(), {"on": esperado}, conteudo)

    def test_net_save_grava_cria_a_pasta_e_so_muda_com_valor(self):
        self.assertFalse(self.data.exists())
        self.assertEqual(server.net_save(True), {"on": True})
        self.assertEqual(json.loads((self.data / "rede.json").read_text(encoding="utf-8")), {"on": True})   # criou as pastas que faltavam
        self.assertEqual(server.net_save(None), {"on": True})    # None não mexe
        self.assertEqual(server.net_save(False), {"on": False})
        self.assertEqual(json.loads((self.data / "rede.json").read_text(encoding="utf-8")), {"on": False})
        self.assertEqual(server.net_save(1), {"on": True})        # vira booleano de verdade
        self.assertIs(json.loads((self.data / "rede.json").read_text(encoding="utf-8"))["on"], True)

    def test_sessions_load_pula_o_invalido_e_segue_e_respeita_a_validade(self):
        self.data.mkdir(parents=True, exist_ok=True)
        agora = 1_000_000.0
        h = lambda c: c * 64
        bruto = {h("a"): "lixo",                                          # inválido antes dos bons: não pode parar a leitura
                 h("b"): {"exp": agora + 10, "usuario": "ana"},
                 h("c"): {"exp": agora, "usuario": "ana"},                # vence exatamente agora: já caiu
                 h("d"): {"exp": True, "usuario": "ana"},                 # booleano não é validade
                 h("e"): {"exp": agora + 10, "usuario": "../x"},
                 h("f"): {"exp": agora + 10.5, "usuario": "bia"},
                 "curto": {"exp": agora + 10, "usuario": "ana"}}
        (self.data / "sessoes.json").write_text(json.dumps(bruto), encoding="utf-8")
        with mock.patch.object(server.time, "time", return_value=agora):
            server.sessions_load()
        self.assertEqual(server.SESSIONS, {h("b"): {"exp": agora + 10, "usuario": "ana"}, h("f"): {"exp": agora + 10.5, "usuario": "bia"}})
        (self.data / "sessoes.json").write_text("[1]", encoding="utf-8")   # arquivo que não é dict: ignora
        server.SESSIONS.clear()
        server.sessions_load()
        self.assertEqual(server.SESSIONS, {})

    def test_contagem_de_erros_e_bloqueio_exatos(self):
        self.cria()
        ip = "10.1.1.1"
        self.assertEqual(server.login_usuario(ip, "ana", "errada-errada", now=0.5), (None, "errado"))   # IP novo não nasce bloqueado
        self.assertEqual(server.FAILS[ip], [1, 0.0])
        for n in (2, 3, 4):
            self.assertEqual(server.login_usuario(ip, "ana", "errada-errada", now=0.5), (None, "errado"))
            self.assertEqual(server.FAILS[ip], [n, 0.0])
        self.assertEqual(server.login_usuario(ip, "ana", "errada-errada", now=100.0), (None, "bloqueado"))
        self.assertEqual(server.FAILS[ip], [0, 400.0])              # bloqueia por exatos 300 s
        self.assertEqual(server.login_usuario(ip, "ana", _remoto.SENHA, now=399.9), (None, "bloqueado"))
        self.assertEqual(server.login_usuario(ip, "ana", _remoto.SENHA, now=400.0)[1], "ok")   # no instante final já libera
        self.assertNotIn(ip, server.FAILS)                          # acertar zera o histórico

    def test_token_validade_e_gravacao(self):
        self.cria()
        agora = 5000.0
        tok, st = server.login_usuario("10.1.1.2", "ana", _remoto.SENHA, now=agora)
        self.assertEqual(st, "ok")
        self.assertEqual(len(tok), 43)                              # 32 bytes em base64 sem preenchimento
        reg = server.SESSIONS[server._token_hash(tok)]
        self.assertEqual(reg, {"exp": agora + 30 * 86400, "usuario": "ana"})
        gravado = json.loads((self.data / "sessoes.json").read_text(encoding="utf-8"))
        self.assertEqual(gravado, {server._token_hash(tok): reg})
        tok2, _ = server.login_usuario("10.1.1.2", "ana", _remoto.SENHA, now=agora)
        self.assertNotEqual(tok, tok2)

    def test_login_limpa_so_as_expiradas(self):
        self.cria()
        agora = 9000.0
        server.SESSIONS["a" * 64] = {"exp": agora - 1, "usuario": "ana"}   # venceu
        server.SESSIONS["b" * 64] = {"exp": agora, "usuario": "ana"}       # vence agora: ainda não passou
        server.SESSIONS["c" * 64] = {"exp": agora + 1, "usuario": "ana"}
        server.login_usuario("10.1.1.3", "ana", _remoto.SENHA, now=agora)
        self.assertNotIn("a" * 64, server.SESSIONS)
        self.assertIn("b" * 64, server.SESSIONS)
        self.assertIn("c" * 64, server.SESSIONS)

    def test_teto_de_200_sessoes_descarta_a_mais_antiga(self):
        self.cria()
        agora = 100.0
        for i in range(199):   # 199 sessões: ainda cabe uma sem descartar
            server.SESSIONS["%064d" % i] = {"exp": agora + 1000 + i, "usuario": "ana"}
        server.login_usuario("10.1.1.4", "ana", _remoto.SENHA, now=agora)
        self.assertEqual(len(server.SESSIONS), 200)
        self.assertIn("%064d" % 0, server.SESSIONS)                  # nenhuma saiu
        server.login_usuario("10.1.1.4", "ana", _remoto.SENHA, now=agora)   # agora são 200: descarta a de menor validade
        self.assertEqual(len(server.SESSIONS), 200)
        self.assertNotIn("%064d" % 0, server.SESSIONS)
        self.assertIn("%064d" % 1, server.SESSIONS)
        # a que sai é a de menor validade, não a primeira inserida
        server.SESSIONS["f" * 64] = {"exp": agora + 1, "usuario": "ana"}
        server.SESSIONS.pop("%064d" % 150)
        server.login_usuario("10.1.1.4", "ana", _remoto.SENHA, now=agora)
        self.assertNotIn("f" * 64, server.SESSIONS)
        self.assertIn("%064d" % 1, server.SESSIONS)

    def test_session_info_limites_e_campos(self):
        self.cria("ana", modulos=["demandas"])
        tok, _ = server.login_usuario("10.1.1.5", "ana", _remoto.SENHA)
        ck = "%s=%s" % (server.COOKIE, tok)
        h = server._token_hash(tok)
        exp = server.SESSIONS[h]["exp"]
        with mock.patch.object(server.time, "time", return_value=exp - 0.5):
            self.assertTrue(server.session_info(ck))
        with mock.patch.object(server.time, "time", return_value=exp):
            self.assertIsNone(server.session_info(ck))               # no instante da validade já expirou
        info = server.session_info(ck)
        self.assertEqual(info, {"usuario": "ana", "nome": "ana", "admin": False, "papel": "completo", "modulos": ["demandas"], "pessoa": None})
        usuarios.editar("ana", {"nome": "Ana Souza", "admin": True, "chao": True}, CONHECIDOS)
        info = server.session_info(ck)
        self.assertEqual((info["nome"], info["admin"], info["papel"]), ("Ana Souza", True, "completo"))   # admin nunca é do chão

    def test_cadastro_sem_campo_ativo_vale_ativo(self):
        self.cria("ana")
        tok, _ = server.login_usuario("10.1.1.6", "ana", _remoto.SENHA)
        arq = self.data / "usuarios.json"
        d = json.loads(arq.read_text(encoding="utf-8"))
        d["usuarios"][0].pop("ativo")
        d["usuarios"][0].pop("nome")
        arq.write_text(json.dumps(d), encoding="utf-8")
        usuarios._CACHE.clear()
        info = server.session_info("%s=%s" % (server.COOKIE, tok))
        self.assertEqual((info["usuario"], info["nome"]), ("ana", "ana"))   # sem nome: o login aparece no lugar

    def test_sessao_encerrar_grava_so_quando_removeu(self):
        self.cria()
        tok, _ = server.login_usuario("10.1.1.7", "ana", _remoto.SENHA)
        outro, _ = server.login_usuario("10.1.1.7", "ana", _remoto.SENHA)
        ck = "%s=%s" % (server.COOKIE, tok)
        server.sessao_encerrar(ck)
        gravado = json.loads((self.data / "sessoes.json").read_text(encoding="utf-8"))
        self.assertNotIn(server._token_hash(tok), gravado)           # saiu do arquivo, não só da memória
        self.assertIn(server._token_hash(outro), gravado)
        antes = (self.data / "sessoes.json").stat().st_mtime_ns
        server.sessao_encerrar("%s=inventado" % server.COOKIE)       # token que não existe: nada a gravar
        server.sessao_encerrar(None)
        self.assertEqual((self.data / "sessoes.json").stat().st_mtime_ns, antes)


class Porteiro(unittest.TestCase):
    """_operador_ok chamado direto, sem socket: o que decide 403."""
    def handler(self, papel, modulos=None, admin=False):
        class Fake(server.Handler):
            def __init__(self):
                self.chamadas = []

            def _fail(self, status, message):
                self.chamadas.append((status, message))
        h = Fake()
        h.papel, h.modulos, h.admin = papel, modulos, admin
        return h

    def test_maquina_e_admin_passam_sem_resposta(self):
        for papel, adm in (("maquina", True), ("completo", True)):
            h = self.handler(papel, None, adm)
            self.assertTrue(h._operador_ok("GET", "/api/store"))
            self.assertEqual(h.chamadas, [])

    def test_perfil_desconhecido_fecha(self):
        for papel in (None, "", "admin", "visitante"):
            h = self.handler(papel, frozenset({"produtos"}))
            self.assertFalse(h._operador_ok("GET", "/api/store"), papel)
            self.assertEqual(h.chamadas, [(403, server.OPERADOR_MSG)], papel)

    def test_modulo_nao_liberado_e_403_com_mensagem(self):
        h = self.handler("completo", frozenset({"demandas"}))
        self.assertFalse(h._operador_ok("GET", "/api/local/custos"))
        self.assertEqual(h.chamadas, [(403, server.MODULO_SEM_ACESSO)])
        h = self.handler("completo", frozenset({"demandas"}))
        self.assertTrue(h._operador_ok("GET", "/api/local/demandas"))
        self.assertTrue(h._operador_ok("GET", "/local/demandas/demandas.js"))
        self.assertTrue(h._operador_ok("GET", "/api/eu"))
        self.assertEqual(h.chamadas, [])
        self.assertFalse(h._operador_ok("GET", "/api/store"))   # núcleo sem nenhuma tela do núcleo
        h = self.handler("completo", frozenset({"presets"}))
        self.assertTrue(h._operador_ok("GET", "/api/store"))
        self.assertFalse(h._operador_ok("GET", "/api/local/demandas"))

    def test_modulo_da_rota(self):
        f = server.Handler._modulo_da_rota
        self.assertEqual(f("/api/local/demandas/demanda/criar"), "demandas")
        self.assertEqual(f("/local/custos/custos.js"), "custos")
        self.assertEqual(f("/api/local/solto"), "solto")
        self.assertIsNone(f("/api/store"))
        self.assertIsNone(f("/"))

    def test_operador_so_as_rotas_dele_e_head_conta_como_get(self):
        h = self.handler("operador", frozenset({"producao", "demandas"}))
        self.assertTrue(h._operador_ok("HEAD", "/app.js"))
        self.assertTrue(h._operador_ok("GET", "/api/local/producao"))
        self.assertEqual(h.chamadas, [])
        self.assertFalse(h._operador_ok("GET", "/api/store"))
        self.assertEqual(h.chamadas, [(403, server.OPERADOR_MSG)])


def bruto(porta, requisicao, ler_ate_fechar=True):
    """Fala HTTP cru com o servidor e devolve tudo o que ele escreveu: serve para contar respostas."""
    s = socket.create_connection(("127.0.0.1", porta), timeout=10)
    try:
        s.sendall(requisicao)
        s.shutdown(socket.SHUT_WR)
        partes = []
        while True:
            parte = s.recv(65536)
            if not parte:
                break
            partes.append(parte)
        return b"".join(partes)
    finally:
        s.close()


class ArquivosEPorteiroHttp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("NEST_HOSTS", None)
        server.NET_ON = False
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        os.environ["NEST_HOSTS"] = DOM
        server.NET_ON = False
        server.SESSIONS.clear()
        server.FAILS.clear()

    def remoto(self, metodo, caminho, host=DOM, extra=""):
        req = ("%s %s HTTP/1.1\r\nHost: %s\r\nCf-Connecting-Ip: 200.1.2.3\r\nConnection: close\r\n%s\r\n" % (metodo, caminho, host, extra)).encode()
        return bruto(self.port, req)

    @staticmethod
    def corpo(resp):
        return resp.partition(b"\r\n\r\n")[2]

    @staticmethod
    def cab(resp):
        linhas = resp.partition(b"\r\n\r\n")[0].decode("latin-1").split("\r\n")
        return linhas[0], {l.partition(":")[0].lower(): l.partition(":")[2].strip() for l in linhas[1:]}

    def test_rede_desligada_recusa_uma_vez_com_a_mensagem(self):
        os.environ.pop("NEST_HOSTS")
        resp = self.remoto("GET", "/api/store", host="127.0.0.1:%d" % self.port)   # host local + túnel, rede desligada, sem domínio
        self.assertEqual(resp.count(b"HTTP/1."), 1)
        self.assertIn(b" 403 ", resp.split(b"\r\n")[0])
        self.assertEqual(self.corpo(resp), b"Acesso pela rede desligado.")

    def test_sem_sessao_responde_uma_vez_so(self):
        resp = self.remoto("GET", "/api/store")
        self.assertEqual(resp.count(b"HTTP/1."), 1)
        self.assertEqual(self.cab(resp)[0].split(" ")[1], "401")
        self.assertEqual(self.corpo(resp), "Entre com seu usuário e senha.".encode("utf-8"))
        resp = self.remoto("POST", "/api/presence", extra="Content-Length: 0\r\n")
        self.assertEqual((resp.count(b"HTTP/1."), self.cab(resp)[0].split(" ")[1]), (1, "401"))

    def test_pagina_de_entrada_em_get_head_e_index(self):
        for metodo in ("GET", "HEAD"):
            for caminho in ("/", "/index.html", "/?x=1"):
                resp = self.remoto(metodo, caminho)
                self.assertEqual(resp.count(b"HTTP/1."), 1, (metodo, caminho))
                self.assertEqual(self.cab(resp)[0].split(" ")[1], "200", (metodo, caminho))
        self.assertIn(b'id="user"', self.corpo(self.remoto("GET", "/index.html")))
        self.assertEqual(self.corpo(self.remoto("HEAD", "/")), b"")   # HEAD nunca leva corpo
        self.assertEqual(self.cab(self.remoto("POST", "/", extra="Content-Length: 0\r\n"))[0].split(" ")[1], "401")   # só GET/HEAD veem a página

    def test_arquivos_da_entrada_saem_sem_sessao_com_cabecalhos(self):
        resp = self.remoto("GET", "/login.js?v=2")
        st, h = self.cab(resp)
        self.assertEqual((resp.count(b"HTTP/1."), st.split(" ")[1]), (1, "200"))
        self.assertTrue(h["content-type"].startswith("text/javascript"))
        self.assertEqual(int(h["content-length"]), len(self.corpo(resp)))
        self.assertIn(b"/api/login", self.corpo(resp))
        resp = self.remoto("GET", "/login-fonte.woff2")
        st, h = self.cab(resp)
        self.assertEqual((resp.count(b"HTTP/1."), st.split(" ")[1]), (1, "200"))
        self.assertEqual(h["content-type"], "font/woff2")
        self.assertEqual(h["cache-control"], "private, no-cache")       # a fonte fica no navegador e revalida
        self.assertEqual(resp.partition(CRLF2)[0].lower().count(b"cache-control:"), 1)   # um cabeçalho só, sem contradição
        self.assertEqual(int(h["content-length"]), len(self.corpo(resp)))
        self.assertEqual(self.corpo(resp), (server.ROOT / "login-fonte.woff2").read_bytes())
        for caminho in ("/login.js", "/login-fonte.woff2"):
            resp = self.remoto("HEAD", caminho)
            self.assertEqual(self.cab(resp)[0].split(" ")[1], "200", caminho)
            self.assertEqual(self.corpo(resp), b"", caminho)
        self.assertEqual(int(self.cab(self.remoto("HEAD", "/login-fonte.woff2"))[1]["content-length"]), len(self.corpo(self.remoto("GET", "/login-fonte.woff2"))))
        # só GET/HEAD: outro verbo cai no 401 como qualquer rota
        self.assertEqual(self.cab(self.remoto("POST", "/login.js", extra="Content-Length: 0\r\n"))[0].split(" ")[1], "401")

    def test_montserrat_do_tema_piu_core_sai_sem_sessao(self):
        resp = self.remoto("GET", "/piu-montserrat.woff")
        st, h = self.cab(resp)
        self.assertEqual((resp.count(b"HTTP/1."), st.split(" ")[1]), (1, "200"))
        self.assertEqual(h["content-type"], "font/woff")
        self.assertEqual(self.corpo(resp), (server.ROOT / "piu-montserrat.woff").read_bytes())
        self.assertEqual(self.corpo(resp)[:4], b"wOFF")
        self.assertEqual(self.corpo(self.remoto("HEAD", "/piu-montserrat.woff")), b"")
        with tempfile.TemporaryDirectory() as vazio, mock.patch.object(server, "ROOT", Path(vazio)):
            self.assertEqual(self.cab(self.remoto("GET", "/piu-montserrat.woff"))[0].split(" ")[1], "404")

    def test_fonte_ausente_e_404_uma_vez_so(self):
        with tempfile.TemporaryDirectory() as vazio, mock.patch.object(server, "ROOT", Path(vazio)):
            resp = self.remoto("GET", "/login-fonte.woff2")
        self.assertEqual(resp.count(b"HTTP/1."), 1)
        self.assertEqual(self.cab(resp)[0].split(" ")[1], "404")

    def test_cabecalhos_de_seguranca_em_toda_resposta(self):
        h = self.cab(self.remoto("GET", "/"))[1]
        self.assertEqual(h["referrer-policy"], "same-origin")
        self.assertEqual(h["x-frame-options"], "DENY")
        self.assertEqual(h["x-content-type-options"], "nosniff")
        self.assertEqual(h["cache-control"], "no-store")     # a página de entrada é gerada: não fica guardada
        self.assertIn("frame-ancestors 'none'", h["content-security-policy"])


class ModuloLocalEstatico(unittest.TestCase):
    """Arquivos de local/<nome>/ servidos pela máquina: cabeçalhos, 304, HEAD e resposta única."""
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        tmp = Path(tempfile.mkdtemp(prefix="nest-sl-mod-"))
        mods = tmp / "local"
        (mods / "demo").mkdir(parents=True)
        (mods / "demo" / "api.py").write_text('STATIC = ("demo.js", "demo.css")\nPAGE = ("demo.js",)\ndef handle(m, r, b, c):\n    return {}\n', encoding="utf-8")
        self.js = "// demo\nconsole.log(1);\n"
        (mods / "demo" / "demo.js").write_bytes(self.js.encode())   # bytes: o write_text do Windows trocaria LF por CRLF
        (mods / "demo" / "demo.css").write_text("a{}\n", encoding="utf-8")
        (mods / "demo" / "segredo.py").write_text("x = 1\n", encoding="utf-8")
        self._env = mock.patch.dict(os.environ, {"NEST_DATA": str(tmp / "data"), "NEST_LOCAL_DIR": str(mods), "NEST_LOCAL": "1"})
        self._env.start()
        os.environ.pop("NEST_MODULES", None)
        server._LOCAL_MODS.clear()
        (tmp / "data").mkdir()

    def tearDown(self):
        server._LOCAL_MODS.clear()
        self._env.stop()

    def pedir(self, metodo, caminho, extra=""):
        req = ("%s %s HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nConnection: close\r\n%s\r\n" % (metodo, caminho, self.port, extra)).encode()
        resp = bruto(self.port, req)
        return resp, ArquivosEPorteiroHttp.cab(resp), ArquivosEPorteiroHttp.corpo(resp)

    def test_get_completo(self):
        resp, (st, h), corpo = self.pedir("GET", "/local/demo/demo.js")
        self.assertEqual((resp.count(b"HTTP/1."), st.split(" ")[1]), (1, "200"))   # uma resposta só
        self.assertEqual(corpo, self.js.encode())
        self.assertEqual(int(h["content-length"]), len(corpo))
        self.assertTrue(h["content-type"].startswith("text/javascript"))
        self.assertRegex(h["last-modified"], r"GMT$")
        self.assertEqual(h["cache-control"], "private, no-cache")     # estático do módulo: guarda e revalida
        self.assertEqual(self.pedir("GET", "/local/demo/demo.css")[1][1]["content-type"].split(";")[0], "text/css")

    def test_head_sem_corpo_mas_com_tamanho(self):
        resp, (st, h), corpo = self.pedir("HEAD", "/local/demo/demo.js")
        self.assertEqual((resp.count(b"HTTP/1."), st.split(" ")[1], corpo), (1, "200", b""))
        self.assertEqual(int(h["content-length"]), len(self.js.encode()))
        self.assertIn("last-modified", h)

    def test_304_quando_o_navegador_ja_tem(self):
        _, (_, h), _ = self.pedir("GET", "/local/demo/demo.js")
        resp, (st, h2), corpo = self.pedir("GET", "/local/demo/demo.js", "If-Modified-Since: %s\r\n" % h["last-modified"])
        self.assertEqual((resp.count(b"HTTP/1."), st.split(" ")[1], corpo), (1, "304", b""))
        self.assertEqual(h2["cache-control"], "private, no-cache")
        resp, (st, _), _ = self.pedir("GET", "/local/demo/demo.js", "If-Modified-Since: Mon, 01 Jan 2001 00:00:00 GMT\r\n")
        self.assertEqual(st.split(" ")[1], "200")

    def test_so_o_que_o_modulo_lista(self):
        for caminho in ("/local/demo/segredo.py", "/local/demo/api.py", "/local/demo/outro.js", "/local/nada/demo.js", "/local/demo/sub/demo.js"):
            resp, (st, _), _ = self.pedir("GET", caminho)
            self.assertEqual((resp.count(b"HTTP/1."), st.split(" ")[1]), (1, "404"), caminho)
        (Path(os.environ["NEST_LOCAL_DIR"]) / "demo" / "demo.css").unlink()   # listado, mas sumiu do disco
        resp, (st, _), _ = self.pedir("GET", "/local/demo/demo.css")
        self.assertEqual((resp.count(b"HTTP/1."), st.split(" ")[1]), (1, "404"))

    def test_estaticos_do_app_guardam_e_revalidam(self):
        for caminho in ("/", "/index.html", "/app.js"):
            resp, (st, h), _ = self.pedir("GET", caminho)
            self.assertEqual((resp.count(b"HTTP/1."), st.split(" ")[1]), (1, "200"), caminho)
            self.assertEqual(h["cache-control"], "private, no-cache", caminho)
        resp, (st, h), _ = self.pedir("GET", "/api/eu")
        self.assertEqual(h["cache-control"], "no-store")   # API nunca fica guardada


class CtxDoModulo(unittest.TestCase):
    """ctx que o handle() do módulo recebe: quem está logado vem só da sessão do servidor, nunca do pedido."""
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        tmp = Path(tempfile.mkdtemp(prefix="nest-sl-ctx-"))
        (tmp / "local" / "eco").mkdir(parents=True)
        (tmp / "local" / "eco" / "api.py").write_text(
            'def handle(m, r, b, c):\n    return {k: c[k] for k in ("usuario", "nome", "admin", "papel", "pessoa")}\n',
            encoding="utf-8")
        (tmp / "data").mkdir()
        self._env = mock.patch.dict(os.environ, {"NEST_DATA": str(tmp / "data"), "NEST_LOCAL_DIR": str(tmp / "local"),
                                                 "NEST_LOCAL": "1", "NEST_HOSTS": DOM})
        self._env.start()
        os.environ.pop("NEST_MODULES", None)
        self._net = server.NET_ON
        server.NET_ON = False
        server._LOCAL_MODS.clear()
        server._lm_zerar()
        server.SESSIONS.clear()
        server.FAILS.clear()
        usuarios._CACHE.clear()

    def tearDown(self):
        server.NET_ON = self._net
        server._LOCAL_MODS.clear()
        server._lm_zerar()
        server.SESSIONS.clear()
        usuarios._CACHE.clear()
        self._env.stop()

    def sessao(self, login, nome=None, admin=False):
        conhecidos = usuarios.modulos_conhecidos(["eco"])
        usuarios.criar({"login": login, "nome": nome, "senha": _remoto.SENHA, "modulos": ["eco"], "admin": admin}, conhecidos)
        token, st = server.login_usuario("200.1.2.3", login, _remoto.SENHA)
        self.assertEqual(st, "ok")
        return "Cookie: %s=%s\r\n" % (server.COOKIE, token)

    def pedir(self, metodo, remoto=True, extra="", corpo=b"", caminho="/api/local/eco"):
        host = DOM if remoto else "127.0.0.1:%d" % self.port
        if remoto:
            extra = "Cf-Connecting-Ip: 200.1.2.3\r\n" + extra
        if metodo == "POST":
            extra += "Content-Length: %d\r\n" % len(corpo)
        req = ("%s %s HTTP/1.1\r\nHost: %s\r\nConnection: close\r\n%s\r\n" % (metodo, caminho, host, extra)).encode() + corpo
        resp = bruto(self.port, req)
        self.assertEqual(resp.split(b" ")[1], b"200", resp)
        return json.loads(ArquivosEPorteiroHttp.corpo(resp))

    FALSO = "X-Usuario: root\r\nX-Nome: Root\r\nX-Admin: true\r\n"
    CORPO = json.dumps({"usuario": "root", "nome": "Root", "admin": True, "papel": "maquina", "ctx": {"admin": True}}).encode()

    def test_maquina_sem_sessao_nao_tem_usuario_nem_e_admin(self):
        vazio = {"usuario": None, "nome": None, "admin": False, "papel": "maquina", "pessoa": None}
        self.assertEqual(self.pedir("GET", remoto=False), vazio)
        cookie = self.sessao("chefe", "Chefe", admin=True)   # a máquina não lê o cookie
        self.assertEqual(self.pedir("POST", remoto=False, extra=self.FALSO + cookie, corpo=self.CORPO,
                                    caminho="/api/local/eco/x?usuario=root&admin=1"), vazio)

    def test_usuario_comum_vem_da_sessao_e_o_pedido_nao_muda(self):
        cookie = self.sessao("ana", "Ana Maria")
        esperado = {"usuario": "ana", "nome": "Ana Maria", "admin": False, "papel": "completo", "pessoa": None}
        self.assertEqual(self.pedir("GET", extra=cookie), esperado)
        self.assertEqual(self.pedir("POST", extra=cookie + self.FALSO, corpo=self.CORPO,
                                    caminho="/api/local/eco/x?usuario=root&admin=1"), esperado)

    def test_administrador_logado(self):
        cookie = self.sessao("chefe", admin=True)
        self.assertEqual(self.pedir("GET", extra=cookie),
                         {"usuario": "chefe", "nome": "chefe", "admin": True, "papel": "completo", "pessoa": None})


class LogEBackup(unittest.TestCase):
    def test_log_message_escreve_a_linha_e_cala_as_consultas_repetidas(self):
        class Fake(server.Handler):
            def __init__(self, caminho):
                self.path = caminho

            def log_date_time_string(self):
                return "25/Nov/2026 10:00:00"
        gravado = []
        with mock.patch.object(server, "print", lambda *a: gravado.append(" ".join(a)), create=True), \
                mock.patch.object(server, "_file_log") as lg:
            Fake("/api/store").log_message("%s %s", "GET", "/api/store")
            Fake("/api/presence").log_message("%s", "POST")
            Fake("/api/nest/poll/3").log_message("%s", "GET")
        self.assertEqual(gravado, ["[25/Nov/2026 10:00:00] GET /api/store"])
        lg.return_value.info.assert_called_once_with("GET /api/store")

    def test_backup_loop_avisa_com_o_motivo_e_nao_cai(self):
        avisos = []
        with mock.patch.object(server.store, "snapshot", side_effect=OSError("disco cheio")), \
                mock.patch.object(server, "_aviso", side_effect=avisos.append), \
                mock.patch.object(server, "backup_tick", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):   # o tick encerra o laço do teste; o erro do snapshot não derrubou antes
                server.backup_loop()
        self.assertEqual(avisos, ["backup diário dos dados falhou: disco cheio"])


if __name__ == "__main__":
    unittest.main()

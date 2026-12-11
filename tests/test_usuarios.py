"""Login por usuário e senha (domínio hospedado): cadastro, senha, sessão, módulos liberados e o módulo Usuários."""
import http.client, json, os, sys, tempfile, threading, unittest
from pathlib import Path
sys.path.insert(0, os.environ.get("NEST_SRC") or str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["NEST_DATA"] = tempfile.mkdtemp(prefix="nest-usuarios-")
import server
import usuarios
import _remoto
from http.server import ThreadingHTTPServer

DOM = "cutflow.exemplo.com.br"
CONHECIDOS = usuarios.modulos_conhecidos()


class CadastroTests(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.mkdtemp(prefix="nest-usr-")
        self._old = os.environ.get("NEST_DATA")
        os.environ["NEST_DATA"] = self._dir
        usuarios._CACHE.clear()

    def tearDown(self):
        os.environ["NEST_DATA"] = self._old
        usuarios._CACHE.clear()

    def test_senha_nunca_fica_em_texto_e_confere(self):
        usuarios.criar({"login": "gustavo", "senha": "Gu5tavo!2026", "modulos": ["demandas"]}, CONHECIDOS)
        raw = (Path(self._dir) / "usuarios.json").read_text(encoding="utf-8")
        self.assertNotIn("Gu5tavo", raw)
        self.assertIn("scrypt$", raw)
        self.assertTrue(usuarios.entrar("gustavo", "Gu5tavo!2026"))
        self.assertTrue(usuarios.entrar("  GUSTAVO ", "Gu5tavo!2026"))   # login sem caixa nem espaço
        self.assertIsNone(usuarios.entrar("gustavo", "gu5tavo!2026"))
        self.assertIsNone(usuarios.entrar("gustavo", ""))
        self.assertIsNone(usuarios.entrar("ninguem", "Gu5tavo!2026"))
        self.assertIsNone(usuarios.entrar(None, None))

    def test_fiscal_e_modulo_de_fabrica_liberavel_antes_de_instalado(self):
        self.assertIn("fiscal", usuarios.LOCAIS)
        u = usuarios.criar({"login": "nota", "senha": "senha-boa-1", "modulos": ["fiscal"]}, usuarios.modulos_conhecidos())
        self.assertEqual(u["modulos"], ["fiscal"])

    def test_sal_proprio_por_usuario(self):
        self.assertNotEqual(usuarios.hash_senha("mesma-senha"), usuarios.hash_senha("mesma-senha"))

    def test_validacoes(self):
        ok = {"login": "ana", "senha": "senha-boa-1", "modulos": []}
        for ruim in ({"login": "A"}, {"login": "com espaço"}, {"login": "../x"}, {"login": "x" * 31}, {"login": 5},
                     {"senha": "curta"}, {"senha": "x" * 129}, {"senha": None}, {"modulos": ["inexistente"]},
                     {"modulos": "demandas"}, {"modulos": [1]}, {"modulos": ["../etc"]}, {"nome": "x" * 61}, {"nome": "a\nb"}):
            with self.assertRaises(usuarios.UsuarioErro, msg=str(ruim)):
                usuarios.criar({**ok, **ruim}, CONHECIDOS)
        usuarios.criar(ok, CONHECIDOS)
        with self.assertRaises(usuarios.UsuarioErro):
            usuarios.criar(ok, CONHECIDOS)   # login repetido
        self.assertEqual(len(usuarios.listar()), 1)

    def test_modulos_sem_repeticao_e_publico_sem_hash(self):
        u = usuarios.criar({"login": "ana", "senha": "senha-boa-1", "modulos": ["demandas", "demandas", "producao"]}, CONHECIDOS)
        self.assertEqual(u["modulos"], ["demandas", "producao"])
        self.assertNotIn("hash", u)
        self.assertNotIn("hash", usuarios.listar()[0])

    def test_editar_mantem_senha_quando_vazia_e_troca_quando_vem(self):
        usuarios.criar({"login": "ana", "senha": "senha-boa-1", "modulos": ["demandas"]}, CONHECIDOS)
        usuarios.editar("ana", {"senha": "", "modulos": ["custos"], "nome": "Ana"}, CONHECIDOS)
        self.assertTrue(usuarios.entrar("ana", "senha-boa-1"))
        self.assertEqual(usuarios.obter("ana")["modulos"], ["custos"])
        usuarios.editar("ana", {"senha": "outra-senha-2"}, CONHECIDOS)
        self.assertIsNone(usuarios.entrar("ana", "senha-boa-1"))
        self.assertTrue(usuarios.entrar("ana", "outra-senha-2"))
        with self.assertRaises(usuarios.UsuarioErro):
            usuarios.editar("ninguem", {}, CONHECIDOS)
        with self.assertRaises(usuarios.UsuarioErro):
            usuarios.editar("ana", {"modulos": ["nada"]}, CONHECIDOS)

    def test_desativado_nao_entra_e_excluir(self):
        usuarios.criar({"login": "ana", "senha": "senha-boa-1", "modulos": []}, CONHECIDOS)
        usuarios.editar("ana", {"ativo": False}, CONHECIDOS)
        self.assertIsNone(usuarios.entrar("ana", "senha-boa-1"))
        self.assertTrue(usuarios.excluir("ana"))
        self.assertFalse(usuarios.excluir("ana"))
        self.assertIsNone(usuarios.obter("ana"))

    def test_arquivo_adulterado(self):
        p = Path(self._dir) / "usuarios.json"
        p.write_text("{nao é json", encoding="utf-8")
        self.assertEqual(usuarios.listar(), [])
        usuarios._CACHE.clear()
        p.write_text(json.dumps({"usuarios": [{"login": "ok-x", "hash": "scrypt$99999999$8$1$00$00", "modulos": []},
                                              {"login": "../x", "hash": "a", "modulos": []}, "lixo", {"login": 3}]}), encoding="utf-8")
        self.assertEqual([u["login"] for u in usuarios.listar()], ["ok-x"])   # inválidos somem
        self.assertIsNone(usuarios.entrar("ok-x", "qualquer"))                # n absurdo: recusa sem estourar a memória
        self.assertFalse(usuarios.confere_senha("x", "lixo"))
        self.assertFalse(usuarios.confere_senha("x", "md5$1$1$1$00$00"))

    def test_ultimo_acesso_gravado(self):
        usuarios.criar({"login": "ana", "senha": "senha-boa-1", "modulos": []}, CONHECIDOS)
        self.assertIsNone(usuarios.obter("ana")["ultimo"])
        usuarios.entrar("ana", "senha-boa-1")
        self.assertTrue(usuarios.obter("ana")["ultimo"])


class RegrasTests(unittest.TestCase):
    """Limites, mensagens e formato gravado: o que o cadastro promete à tela e ao arquivo."""
    def setUp(self):
        self._dir = tempfile.mkdtemp(prefix="nest-usr-")
        self._old = os.environ.get("NEST_DATA")
        os.environ["NEST_DATA"] = os.path.join(self._dir, "ainda", "nao", "existe")   # a pasta é criada na primeira gravação
        usuarios._CACHE.clear()

    def tearDown(self):
        os.environ["NEST_DATA"] = self._old
        usuarios._CACHE.clear()

    def erro(self, fn, *a):
        with self.assertRaises(usuarios.UsuarioErro) as c:
            fn(*a)
        return str(c.exception)

    def novo(self, login="ana", **kw):
        return usuarios.criar({"login": login, "senha": "senha-boa-1", "modulos": [], **kw}, CONHECIDOS)

    def test_limites_da_senha(self):
        self.assertIn("8 a 128", self.erro(usuarios._limpa_senha, "1234567"))
        self.assertEqual(usuarios._limpa_senha("12345678"), "12345678")
        self.assertEqual(len(usuarios._limpa_senha("x" * 128)), 128)
        self.assertIn("8 a 128", self.erro(usuarios._limpa_senha, "x" * 129))

    def test_limites_do_nome(self):
        self.assertEqual(usuarios._limpa_nome("x" * 60, "ana"), "x" * 60)
        self.assertIn("até 60", self.erro(usuarios._limpa_nome, "x" * 61, "ana"))
        self.assertEqual(usuarios._limpa_nome("  Ana  ", "ana"), "Ana")
        self.assertEqual(usuarios._limpa_nome("   ", "ana"), "ana")
        self.assertEqual(usuarios._limpa_nome(None, "ana"), "ana")

    def test_mensagens_de_erro(self):
        self.assertIn("2 a 30", self.erro(usuarios._limpa_login, "A"))
        self.assertIn("2 a 30", self.erro(usuarios._limpa_login, None))
        self.assertEqual(usuarios._limpa_login(" Ana "), "ana")
        self.assertEqual(usuarios._limpa_login("a" * 30), "a" * 30)
        self.assertEqual(self.erro(usuarios._limpa_modulos, "demandas", CONHECIDOS), "Módulos inválidos.")
        self.assertEqual(self.erro(usuarios._limpa_modulos, [1], CONHECIDOS), "Módulos inválidos.")
        self.assertEqual(self.erro(usuarios._limpa_modulos, ["nada"], CONHECIDOS), "Módulo desconhecido: nada.")
        self.assertEqual(usuarios._limpa_modulos([], CONHECIDOS), [])
        self.novo()
        self.assertIn("Já existe", self.erro(self.novo))
        self.assertEqual(self.erro(usuarios.editar, "fantasma", {}, CONHECIDOS), "Usuário não encontrado.")

    def test_limite_de_usuarios(self):
        lista = [{"login": "u%03d" % i, "hash": "x", "modulos": []} for i in range(usuarios.MAX_USUARIOS)]
        usuarios._gravar(lista)
        self.assertIn("Limite", self.erro(self.novo, "um-a-mais"))
        usuarios._gravar(lista[:-1])
        self.assertEqual(self.novo("cabe")["login"], "cabe")   # com 199 ainda cabe o 200º

    def test_admin_no_cadastro(self):
        self.assertFalse(self.novo("ana")["admin"])
        self.assertTrue(self.novo("chefe", admin=True)["admin"])
        usuarios.editar("ana", {"admin": True}, CONHECIDOS)
        self.assertTrue(usuarios.obter("ana")["admin"])
        usuarios.editar("ana", {"admin": False}, CONHECIDOS)
        self.assertFalse(usuarios.obter("ana")["admin"])
        usuarios.editar("ana", {"nome": "Ana"}, CONHECIDOS)
        usuarios.editar("chefe", {"nome": "Chefe"}, CONHECIDOS)
        self.assertTrue(usuarios.obter("chefe")["admin"])   # quem não veio não muda
        self.assertFalse(usuarios.publico({"login": "x", "hash": "h", "modulos": []})["admin"])
        self.assertTrue(usuarios.publico({"login": "x", "hash": "h", "modulos": [], "admin": True})["admin"])
        self.assertFalse(usuarios.publico({"login": "x", "hash": "h", "modulos": [], "admin": "sim"})["admin"])

    def test_ligar_a_pessoa_das_demandas(self):
        pessoas = {"p0", "p1"}
        u = usuarios.criar({"login": "ana", "senha": "senha-boa-1", "modulos": [], "pessoa": "p0"}, CONHECIDOS, pessoas)
        self.assertEqual((u["pessoa"], u["modulos"]), ("p0", ["demandas"]))     # ligar libera Demandas
        self.assertIsNone(self.novo("bia")["pessoa"])                           # sem pedir: sem ligação
        self.assertIsNone(self.novo("cida", pessoa="")["pessoa"])
        self.assertIn("já está ligada ao usuário @ana", self.erro(usuarios.criar, {"login": "dani", "senha": "senha-boa-1", "pessoa": "p0"}, CONHECIDOS, pessoas))
        self.assertEqual(self.erro(usuarios.criar, {"login": "dani", "senha": "senha-boa-1", "pessoa": "p9"}, CONHECIDOS, pessoas), "Pessoa não encontrada nas Demandas.")
        self.assertEqual(self.erro(usuarios.criar, {"login": "dani", "senha": "senha-boa-1", "pessoa": "p1"}, CONHECIDOS, None), "O módulo Demandas não está instalado.")
        self.assertEqual(self.erro(usuarios.criar, {"login": "dani", "senha": "senha-boa-1", "pessoa": "a b"}, CONHECIDOS, pessoas), "Pessoa inválida.")
        self.assertEqual(self.erro(usuarios.criar, {"login": "dani", "senha": "senha-boa-1", "pessoa": 5}, CONHECIDOS, pessoas), "Pessoa inválida.")
        self.assertEqual(self.erro(usuarios.criar, {"login": "dani", "senha": "senha-boa-1", "pessoa": "x" * 41}, CONHECIDOS, pessoas), "Pessoa inválida.")
        self.assertIsNone(usuarios.obter("dani"))
        # editar: ligar, mudar, soltar; a mesma pessoa de novo não confere nada (pode ter sido desativada)
        usuarios.editar("bia", {"pessoa": "p1"}, CONHECIDOS, pessoas)
        self.assertEqual(usuarios.obter("bia")["pessoa"], "p1")
        self.assertIn("demandas", usuarios.obter("bia")["modulos"])
        usuarios.editar("bia", {"pessoa": "p1", "nome": "Bia"}, CONHECIDOS, set())    # p1 sumiu da lista: segue ligada
        self.assertEqual(usuarios.obter("bia")["pessoa"], "p1")
        usuarios.editar("bia", {"nome": "Bia 2"}, CONHECIDOS)                          # editar outra coisa não mexe
        self.assertEqual(usuarios.obter("bia")["pessoa"], "p1")
        self.assertIn("já está ligada", self.erro(usuarios.editar, "bia", {"pessoa": "p0"}, CONHECIDOS, pessoas))
        usuarios.editar("bia", {"pessoa": None}, CONHECIDOS, pessoas)
        self.assertIsNone(usuarios.obter("bia")["pessoa"])
        usuarios.editar("bia", {"pessoa": "p1", "modulos": ["custos"]}, CONHECIDOS, pessoas)   # Demandas volta junto da ligação
        self.assertEqual(usuarios.obter("bia")["modulos"], ["custos", "demandas"])
        self.assertEqual(usuarios.publico({"login": "x", "hash": "h", "modulos": [], "pessoa": "p0"})["pessoa"], "p0")
        self.assertIsNone(usuarios.publico({"login": "x", "hash": "h", "modulos": [], "pessoa": ""})["pessoa"])
        self.assertIsNone(usuarios.publico({"login": "x", "hash": "h", "modulos": [], "pessoa": 3})["pessoa"])

    def test_cada_criacao_ganha_um_id_aleatorio_que_nao_muda(self):
        ana = self.novo("ana", id="escolhido-pelo-pedido")
        bia = self.novo("bia")
        self.assertRegex(ana["id"], r"^[0-9a-f]{32}$")
        self.assertNotEqual(ana["id"], bia["id"])
        self.assertEqual(usuarios.obter("ana")["id"], ana["id"])
        usuarios.editar("ana", {"senha": "outra-senha-9", "nome": "Ana", "id": "outro"}, usuarios.modulos_conhecidos())
        self.assertTrue(usuarios.entrar("ana", "outra-senha-9"))
        self.assertEqual((usuarios.obter("ana")["id"], usuarios.listar()[0]["id"]), (ana["id"], ana["id"]))
        usuarios.excluir("ana")
        self.assertNotEqual(self.novo("ana")["id"], ana["id"])

    def test_lista_mostra_o_ultimo_acesso_e_nao_repete_as_demandas(self):
        u = usuarios.criar({"login": "ana", "senha": "senha-boa-1", "modulos": ["demandas"], "pessoa": "p1"},
                           usuarios.modulos_conhecidos(), {"p1"})
        self.assertEqual(u["modulos"], ["demandas"])
        usuarios.entrar("ana", "senha-boa-1")
        self.assertEqual(usuarios.listar()[0]["ultimo"], usuarios.obter("ana")["ultimo"])
        self.assertTrue(usuarios.listar()[0]["ultimo"])

    def test_cadastro_antigo_sem_id_continua_sem_id(self):
        for ruim in ({}, {"id": 5}, {"id": ""}):
            self.assertIsNone(usuarios.publico({"login": "x", "hash": "h", "modulos": [], **ruim})["id"], ruim)
        self.novo("ana")
        lista = [dict(u) for u in usuarios._ler()]
        del lista[0]["id"]
        usuarios._gravar(lista)
        usuarios.editar("ana", {"senha": "outra-senha-9"}, usuarios.modulos_conhecidos())
        self.assertTrue(usuarios.entrar("ana", "outra-senha-9"))
        self.assertNotIn("id", usuarios.obter("ana"))

    def test_registro_criado_tem_todos_os_campos(self):
        u = self.novo(nome="Ana Souza", modulos=["demandas"], chao=True)
        self.assertEqual(sorted(u), ["admin", "ativo", "chao", "criado", "id", "login", "modulos", "nome", "pessoa",
                                     "ultimo"])
        self.assertEqual((u["login"], u["nome"], u["modulos"], u["ativo"], u["chao"], u["ultimo"]), ("ana", "Ana Souza", ["demandas"], True, True, None))
        self.assertRegex(u["criado"], r"^\d{4}-\d\d-\d\d \d\d:\d\d$")
        padrao = self.novo("bia")
        self.assertEqual((padrao["nome"], padrao["ativo"], padrao["chao"]), ("bia", True, False))
        self.assertFalse(self.novo("cida", ativo=False)["ativo"])
        reg = usuarios.obter("ana")
        self.assertEqual((reg["nome"], reg["ativo"], reg["chao"], reg["criado"]), ("Ana Souza", True, True, u["criado"]))

    def test_arquivo_gravado(self):
        self.novo(nome="José Çá")
        p = Path(os.environ["NEST_DATA"]) / "usuarios.json"   # criou as pastas que faltavam
        bruto = p.read_text(encoding="utf-8")
        self.assertIn("José Çá", bruto)                      # UTF-8 de verdade, não \u00e9
        d = json.loads(bruto)
        self.assertEqual(d["v"], 1)
        self.assertEqual(len(d["usuarios"]), 1)

    def test_editar_campo_a_campo(self):
        self.novo(nome="Ana", modulos=["demandas"])
        usuarios.editar("ana", {"nome": "Ana Maria"}, CONHECIDOS)
        self.assertEqual(usuarios.obter("ana")["nome"], "Ana Maria")
        self.assertEqual(usuarios.obter("ana")["modulos"], ["demandas"])
        usuarios.editar("ana", {"modulos": []}, CONHECIDOS)
        self.assertEqual(usuarios.obter("ana")["modulos"], [])
        self.assertEqual(usuarios.obter("ana")["nome"], "Ana Maria")
        usuarios.editar("ana", {"chao": True}, CONHECIDOS)
        self.assertTrue(usuarios.obter("ana")["chao"])
        usuarios.editar("ana", {"chao": False}, CONHECIDOS)
        self.assertFalse(usuarios.obter("ana")["chao"])
        self.assertTrue(usuarios.obter("ana")["ativo"])   # quem não veio não muda

    def test_excluir_so_tira_o_pedido(self):
        self.novo("ana")
        self.novo("bia")
        self.assertTrue(usuarios.excluir("ana"))
        self.assertEqual([u["login"] for u in usuarios.listar()], ["bia"])
        self.assertTrue(usuarios.obter("bia"))

    def test_entrar_exige_ativo_e_marca_so_o_proprio(self):
        self.novo("ana")
        self.novo("bia")
        usuarios.entrar("bia", "senha-boa-1")
        self.assertIsNone(usuarios.obter("ana")["ultimo"])
        self.assertRegex(usuarios.obter("bia")["ultimo"], r"^\d{4}-\d\d-\d\d \d\d:\d\d$")
        usuarios.entrar("ana", "senha-boa-1")
        self.assertTrue(usuarios.obter("ana")["ultimo"])
        self.assertEqual(usuarios.obter("bia")["nome"], "bia")
        self.assertIsNone(usuarios.entrar("ana", None))
        arq = Path(os.environ["NEST_DATA"]) / "usuarios.json"
        d = json.loads(arq.read_text(encoding="utf-8"))
        d["usuarios"][0].pop("ativo")                  # sem o campo vale ativo (cadastro de antes)
        arq.write_text(json.dumps(d), encoding="utf-8")
        usuarios._CACHE.clear()
        self.assertTrue(usuarios.entrar("ana", "senha-boa-1"))
        self.assertTrue(usuarios.publico(usuarios.obter("ana"))["ativo"])

    def test_hash_formato_e_limites_do_arquivo(self):
        alg, n, r, p, sal, dk = usuarios.hash_senha("qualquer-senha").split("$")
        self.assertEqual((alg, int(n), int(r), int(p)), ("scrypt", 2 ** 14, 8, 1))
        self.assertEqual((len(bytes.fromhex(sal)), len(bytes.fromhex(dk))), (16, 32))
        self.assertTrue(usuarios.confere_senha("sem-usuario", usuarios._FALSO))   # o hash de mentira é um hash de verdade
        self.assertFalse(usuarios.confere_senha("outra", usuarios._FALSO))
        base = "scrypt$%d$%d$%d$" + sal + "$" + dk
        for n_, r_, p_ in ((2 ** 20 + 1, 8, 1), (2 ** 21, 8, 1), (2 ** 14, 33, 1), (2 ** 14, 8, 17), (2 ** 14, 32, 16)):
            self.assertFalse(usuarios.confere_senha("qualquer-senha", base % (n_, r_, p_)), (n_, r_, p_))
        # nos limites ainda vale (parâmetros baratos que o scrypt aceita, hash gerado com eles)
        import hashlib
        for n_, r_, p_ in ((2 ** 4, 32, 1), (2 ** 4, 1, 16)):
            dk_ = hashlib.scrypt(b"abc", salt=b"\x01" * 16, n=n_, r=r_, p=p_, dklen=32)
            self.assertTrue(usuarios.confere_senha("abc", "scrypt$%d$%d$%d$%s$%s" % (n_, r_, p_, ("01" * 16), dk_.hex())), (n_, r_, p_))

    def test_cache_so_relê_quando_o_arquivo_muda(self):
        self.novo("ana")
        primeira = usuarios._ler()
        self.assertIs(usuarios._ler(), primeira)   # mesma lista: nada foi relido
        self.novo("bia")
        self.assertEqual(len(usuarios._ler()), 2)  # gravar invalida o cache
        arq = Path(os.environ["NEST_DATA"]) / "usuarios.json"
        d = json.loads(arq.read_text(encoding="utf-8"))
        d["usuarios"][0]["nome"] = "Mudou por fora"
        arq.write_text(json.dumps(d), encoding="utf-8")
        self.assertEqual(usuarios.obter("ana")["nome"], "Mudou por fora")   # arquivo editado por fora é relido


class SessaoTests(unittest.TestCase):
    def setUp(self):
        server.SESSIONS.clear()
        server.FAILS.clear()
        usuarios._CACHE.clear()
        self.ip = "10.0.0.5"
        _remoto.usuario("gustavo", ["demandas"])

    def test_login_erros_bloqueiam_o_ip(self):
        for i in range(4):
            self.assertEqual(server.login_usuario("10.0.0.9", "gustavo", "errada-%d" % i, now=1000), (None, "errado"))
        self.assertEqual(server.login_usuario("10.0.0.9", "gustavo", "errada", now=1000), (None, "bloqueado"))   # o 5º já bloqueia
        self.assertEqual(server.login_usuario("10.0.0.9", "gustavo", _remoto.SENHA, now=1100), (None, "bloqueado"))   # senha certa não passa
        self.assertEqual(server.login_usuario("10.0.0.8", "gustavo", _remoto.SENHA, now=1100)[1], "ok")             # outro IP segue
        self.assertEqual(server.login_usuario("10.0.0.9", "gustavo", _remoto.SENHA, now=1301)[1], "ok")             # passou o bloqueio

    def test_login_inexistente_conta_erro_como_senha_errada(self):
        for _ in range(5):
            server.login_usuario("10.0.0.7", "fantasma", "qualquer-coisa", now=1000)
        self.assertEqual(server.login_usuario("10.0.0.7", "gustavo", _remoto.SENHA, now=1010), (None, "bloqueado"))

    def test_sessao_reflete_o_cadastro_na_hora(self):
        tok, _ = server.login_usuario(self.ip, "gustavo", _remoto.SENHA)
        ck = "a=1; %s=%s" % (server.COOKIE, tok)
        info = server.session_info(ck)
        self.assertEqual((info["usuario"], info["papel"], info["modulos"]), ("gustavo", "completo", ["demandas"]))
        usuarios.editar("gustavo", {"modulos": ["demandas", "custos"], "chao": True}, CONHECIDOS)
        info = server.session_info(ck)
        self.assertEqual((info["papel"], info["modulos"]), ("operador", ["demandas", "custos"]))
        usuarios.editar("gustavo", {"ativo": False}, CONHECIDOS)
        self.assertIsNone(server.session_info(ck))   # desativado: a sessão aberta morre
        usuarios.editar("gustavo", {"ativo": True}, CONHECIDOS)
        self.assertTrue(server.session_info(ck))
        usuarios.excluir("gustavo")
        self.assertIsNone(server.session_info(ck))
        self.assertIsNone(server.session_info("%s=inventado" % server.COOKIE))
        self.assertIsNone(server.session_info(None))

    def test_revogar_derruba_so_o_usuario(self):
        _remoto.usuario("outro", ["custos"])
        t1, _ = server.login_usuario(self.ip, "gustavo", _remoto.SENHA)
        t2, _ = server.login_usuario(self.ip, "outro", _remoto.SENHA)
        server.sessoes_revogar("gustavo")
        self.assertIsNone(server.session_info("%s=%s" % (server.COOKIE, t1)))
        self.assertTrue(server.session_info("%s=%s" % (server.COOKIE, t2)))
        server.sessoes_revogar()
        self.assertIsNone(server.session_info("%s=%s" % (server.COOKIE, t2)))

    def test_sessoes_so_guardam_hash_e_sobrevivem_ao_reinicio(self):
        tok, _ = server.login_usuario(self.ip, "gustavo", _remoto.SENHA)
        raw = (Path(os.environ["NEST_DATA"]) / "sessoes.json").read_text(encoding="utf-8")
        self.assertNotIn(tok, raw)
        server.SESSIONS.clear()
        server.sessions_load()
        self.assertTrue(server.session_info("%s=%s" % (server.COOKIE, tok)))

    def test_sessoes_antigas_do_pin_sao_descartadas(self):
        h = "a" * 64
        (Path(os.environ["NEST_DATA"]) / "sessoes.json").write_text(json.dumps(
            {h: {"exp": 9e12, "papel": "completo"}, "b" * 64: 9e12, "c" * 64: {"exp": 9e12, "usuario": "../x"}}), encoding="utf-8")
        server.SESSIONS.clear()
        server.sessions_load()
        self.assertEqual(server.SESSIONS, {})   # PIN deixou de existir: todo mundo entra de novo com usuário e senha


class HostedUsuariosTests(unittest.TestCase):
    """Pelo domínio (túnel): login por usuário, módulos liberados e o que fica só na máquina."""
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        os.environ.pop("NEST_HOSTS", None)
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        os.environ["NEST_HOSTS"] = DOM
        server.NET_ON = False
        server.SESSIONS.clear()
        server.FAILS.clear()
        usuarios._CACHE.clear()
        _remoto.usuario("gustavo", ["demandas"])

    def req(self, method, path, headers=None, body=None, remoto=True):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            h = {"Host": DOM, "Cf-Connecting-Ip": "200.1.2.3"} if remoto else {"Host": "127.0.0.1:%d" % self.port}
            h.update(headers or {})
            h = {k: v for k, v in h.items() if v is not None}
            if isinstance(body, (dict, list)):
                body = json.dumps(body).encode()
                h.setdefault("Content-Type", "application/json")
            c.request(method, path, body=body, headers=h)
            r = c.getresponse()
            return r.status, r.headers, r.read()
        finally:
            c.close()

    def entrar(self, usuario="gustavo", senha=_remoto.SENHA, ip="200.1.2.3"):
        return self.req("POST", "/api/login", {"Origin": "https://" + DOM, "Cf-Connecting-Ip": ip}, {"usuario": usuario, "senha": senha})

    def cookie(self, usuario="gustavo"):
        return {"Cookie": self.entrar(usuario)[1]["Set-Cookie"].split(";")[0]}

    def post(self, path, body, ck):
        return self.req("POST", path, dict(ck, Origin="https://" + DOM), body)

    def test_pagina_de_entrada_e_a_do_mockup(self):
        st, h, body = self.req("GET", "/")
        self.assertEqual(st, 200)
        self.assertIn(b'id="user"', body)
        self.assertIn(b'id="pass"', body)
        self.assertNotIn(b"name=\"pin\"", body)
        self.assertNotIn("1234".encode(), body)                      # sem a demonstração admin/1234
        self.assertNotIn(b"fonts.googleapis", body)                  # o CSP só deixa fonte própria
        self.assertIn(b"/login.js", body)
        self.assertNotIn(b"<script>", body)                          # sem script inline: o CSP barra
        self.assertIn("script-src 'self'", h["Content-Security-Policy"])
        st, h, js = self.req("GET", "/login.js")
        self.assertEqual((st, h["Content-Type"].split(";")[0]), (200, "text/javascript"))
        self.assertIn(b"/api/login", js)
        self.assertEqual(self.req("GET", "/login-fonte.woff2")[0], 200)
        self.assertEqual(self.req("GET", "/app.js")[0], 401)         # o resto continua fechado
        self.assertEqual(self.req("GET", "/tema.js")[0], 401)

    def test_login_certo_e_errado(self):
        st, h, body = self.entrar()
        self.assertEqual((st, json.loads(body)["ok"]), (200, True))
        self.assertIn("Secure", h["Set-Cookie"])
        self.assertIn("HttpOnly", h["Set-Cookie"])
        st, _, body = self.entrar(senha="errada-errada")
        self.assertEqual(st, 401)
        self.assertIn("não conferem", json.loads(body)["motivo"])
        st, _, body = self.entrar(usuario="fantasma")
        self.assertEqual(st, 401)
        self.assertEqual(self.req("POST", "/api/login", {"Origin": "https://" + DOM}, b"nao-json")[0], 400)
        self.assertEqual(self.req("POST", "/api/login", {"Origin": "https://" + DOM}, {"usuario": 1, "senha": 2})[0], 400)
        self.assertEqual(self.req("POST", "/api/login", {"Origin": "https://evil.example"}, {"usuario": "gustavo", "senha": _remoto.SENHA})[0], 403)

    def test_bloqueio_por_ip_real_com_mensagem(self):
        for _ in range(4):
            self.assertEqual(self.entrar(senha="errada-errada", ip="9.9.9.9")[0], 401)
        st, _, body = self.entrar(senha="errada-errada", ip="9.9.9.9")
        self.assertEqual(st, 429)
        self.assertIn("5 minutos", json.loads(body)["motivo"])
        self.assertEqual(self.entrar(ip="9.9.9.9")[0], 429)   # nem a senha certa
        self.assertEqual(self.entrar(ip="8.8.8.8")[0], 200)

    def test_usuario_so_demandas_so_alcanca_demandas(self):
        ck = self.cookie()
        eu = json.loads(self.req("GET", "/api/eu", ck)[2])
        self.assertEqual((eu["papel"], eu["usuario"], eu["modulos"]), ("completo", "gustavo", ["demandas"]))
        self.assertEqual(self.req("GET", "/", ck)[0], 200)
        for estatico in ("/app.js", "/tema.js", "/geomopt.js", "/geomopt.worker.js", "/piu-montserrat.woff"):   # o que a página precisa (ROTAS_BASE)
            self.assertEqual(self.req("GET", estatico, ck)[0], 200, estatico)
        for path in ("/api/store", "/api/project/x", "/api/product/x", "/api/plan/x"):
            self.assertEqual(self.req("GET", path, ck)[0], 403, path)
        self.assertEqual(self.post("/api/nest/start", {}, ck)[0], 403)
        for path in ("/api/local/producao", "/api/local/custos/x", "/local/producao/producao.js", "/local/indicadores/indicadores.js"):
            self.assertEqual(self.req("GET", path, ck)[0], 403, path)
        self.assertEqual(self.post("/api/local/custos/algo", {}, ck)[0], 403)
        # o módulo liberado passa pelo porteiro (sem módulo instalado nesta pasta o resto é 404, nunca 403)
        self.assertEqual(self.req("GET", "/api/local/demandas", ck)[0], 404)
        mods = json.loads(self.req("GET", "/api/modules", ck)[2])
        self.assertFalse(mods["editor"])
        self.assertEqual([m["name"] for m in mods["local"]], [])   # nada instalado aqui

    def test_usuario_do_nucleo_nao_ve_modulos_nao_liberados(self):
        _remoto.usuario("renata", ["produtos", "encaixe"])
        ck = self.cookie("renata")
        self.assertEqual(self.req("GET", "/api/store", ck)[0], 200)
        self.assertEqual(self.req("GET", "/api/local/demandas", ck)[0], 403)
        self.assertEqual(self.req("GET", "/local/custos/custos.js", ck)[0], 403)

    def test_usuario_sem_modulo_nenhum_nao_alcanca_nada_alem_da_pagina(self):
        _remoto.usuario("vazio", [])
        ck = self.cookie("vazio")
        self.assertEqual(self.req("GET", "/api/eu", ck)[0], 200)
        self.assertEqual(self.req("GET", "/api/store", ck)[0], 403)
        self.assertEqual(self.req("GET", "/api/local/demandas", ck)[0], 403)

    def test_so_a_maquina_administra_usuarios(self):
        ck = self.cookie()
        self.assertEqual(self.req("GET", "/api/usuarios", ck)[0], 403)
        for rota in ("criar", "editar", "excluir"):
            self.assertEqual(self.post("/api/usuarios/" + rota, {"login": "zz", "senha": "senha-boa-1"}, ck)[0], 403, rota)
        _remoto.usuario("completao")   # todos os módulos, até os do núcleo: ainda assim não administra
        ck = self.cookie("completao")
        self.assertEqual(self.req("GET", "/api/usuarios", ck)[0], 403)
        self.assertEqual(self.post("/api/usuarios/excluir", {"login": "gustavo"}, ck)[0], 403)
        self.assertEqual(self.req("GET", "/api/usuarios")[0], 401)   # sem sessão
        self.assertTrue(usuarios.obter("gustavo"))

    def test_chao_de_fabrica_so_producao_e_demandas(self):
        _remoto.usuario("tablet", ["producao", "demandas", "custos"], chao=True)
        ck = self.cookie("tablet")
        eu = json.loads(self.req("GET", "/api/eu", ck)[2])
        self.assertEqual(eu["papel"], "operador")
        self.assertEqual(self.req("GET", "/api/store", ck)[0], 403)
        self.assertEqual(self.req("GET", "/api/local/custos", ck)[0], 403)   # liberado no cadastro, mas aparelho do chão não alcança
        self.assertEqual(self.req("GET", "/api/local/demandas", ck)[0], 404)

    def test_cadastro_editado_vale_na_hora_pelo_dominio(self):
        ck = self.cookie()
        self.assertEqual(self.req("GET", "/api/store", ck)[0], 403)
        usuarios.editar("gustavo", {"modulos": ["demandas", "produtos"]}, CONHECIDOS)
        self.assertEqual(self.req("GET", "/api/store", ck)[0], 200)
        usuarios.editar("gustavo", {"ativo": False}, CONHECIDOS)
        self.assertEqual(self.req("GET", "/api/store", ck)[0], 401)

    def test_logout_encerra_a_sessao(self):
        ck = self.cookie()
        st, h, _ = self.post("/api/logout", {}, ck)
        self.assertEqual(st, 200)
        self.assertIn("Max-Age=0", h["Set-Cookie"])
        self.assertEqual(self.req("GET", "/api/eu", ck)[0], 401)

    def test_administrador_acessa_tudo_e_administra_usuarios(self):
        _remoto.usuario("chefe", [], admin=True)   # sem nenhum módulo marcado: admin vale por todos
        ck = self.cookie("chefe")
        eu = json.loads(self.req("GET", "/api/eu", ck)[2])
        self.assertEqual((eu["papel"], eu["admin"], eu["modulos"]), ("completo", True, None))
        for path in ("/api/store", "/api/local/custos", "/api/local/producao", "/api/local/inventado"):
            self.assertNotEqual(self.req("GET", path, ck)[0], 403, path)
        self.assertEqual(self.req("GET", "/api/store", ck)[0], 200)
        mods = json.loads(self.req("GET", "/api/modules", ck)[2])
        self.assertIn("editor", mods)
        # administra usuários pelo domínio
        d = json.loads(self.req("GET", "/api/usuarios", ck)[2])
        self.assertIn("chefe", [u["login"] for u in d["usuarios"]])
        st, _, raw = self.post("/api/usuarios/criar", {"login": "novo", "senha": "senha-boa-1", "modulos": ["demandas"], "admin": True}, ck)
        self.assertEqual(st, 200)
        self.assertTrue([u for u in json.loads(raw)["usuarios"] if u["login"] == "novo"][0]["admin"])
        self.assertEqual(self.post("/api/usuarios/editar", {"login": "novo", "admin": False}, ck)[0], 200)
        self.assertFalse(usuarios.obter("novo")["admin"])
        self.assertEqual(self.post("/api/usuarios/excluir", {"login": "novo"}, ck)[0], 200)
        # o que mexe na máquina continua só nela, mesmo para o administrador
        for path in ("/api/rede", "/api/backup", "/api/modulos", "/api/licenca"):
            self.assertEqual(self.req("GET", path, ck)[0], 403, path)
        self.assertEqual(self.post("/api/backup/agora", {}, ck)[0], 403)
        self.assertEqual(self.post("/api/rede", {"on": True}, ck)[0], 403)

    def test_administrador_nunca_e_aparelho_do_chao(self):
        _remoto.usuario("chefe", [], chao=True, admin=True)
        eu = json.loads(self.req("GET", "/api/eu", self.cookie("chefe"))[2])
        self.assertEqual((eu["papel"], eu["admin"]), ("completo", True))

    def test_so_admin_administra_usuarios_pelo_dominio(self):
        _remoto.usuario("comum")   # todos os módulos, mas sem admin
        ck = self.cookie("comum")
        self.assertEqual(self.req("GET", "/api/usuarios", ck)[0], 403)
        self.assertEqual(self.post("/api/usuarios/criar", {"login": "zz", "senha": "senha-boa-1"}, ck)[0], 403)
        # tirar o admin vale na hora
        _remoto.usuario("chefe", [], admin=True)
        ck = self.cookie("chefe")
        self.assertEqual(self.req("GET", "/api/usuarios", ck)[0], 200)
        usuarios.editar("chefe", {"admin": False}, CONHECIDOS)
        self.assertEqual(self.req("GET", "/api/usuarios", ck)[0], 403)
        self.assertEqual(self.req("GET", "/api/store", ck)[0], 403)   # e sem módulos não alcança mais nada

    def test_tela_usuarios_da_maquina_guarda_admin(self):
        H = {"Origin": "http://127.0.0.1:%d" % self.port}
        st, _, raw = self.req("POST", "/api/usuarios/criar", H, {"login": "chefe2", "senha": "senha-boa-1", "admin": True}, remoto=False)
        self.assertEqual(st, 200)
        self.assertTrue([u for u in json.loads(raw)["usuarios"] if u["login"] == "chefe2"][0]["admin"])
        self.assertEqual(json.loads(self.req("GET", "/api/eu", remoto=False)[2])["admin"], True)   # a máquina é admin

    def test_rede_sem_pin(self):
        self.assertEqual(self.req("GET", "/api/rede", remoto=False)[0], 200)
        d = json.loads(self.req("GET", "/api/rede", remoto=False)[2])
        self.assertEqual(sorted(d), ["active", "on", "urls"])   # nunca mais o PIN na resposta
        st = self.req("POST", "/api/rede", {"Origin": "http://127.0.0.1:%d" % self.port}, {"on": False}, remoto=False)[0]
        self.assertEqual(st, 200)

    def test_tela_usuarios_pela_maquina_cria_edita_exclui(self):
        orig = "http://127.0.0.1:%d" % self.port
        H = {"Origin": orig}
        st, _, raw = self.req("POST", "/api/usuarios/criar", H, {"login": "marina", "senha": "senha-boa-1", "nome": "Marina Alves",
                                                                  "modulos": ["producao", "demandas"], "chao": True}, remoto=False)
        self.assertEqual(st, 200)
        d = json.loads(raw)
        self.assertIn("marina", [u["login"] for u in d["usuarios"]])
        self.assertNotIn("hash", raw.decode())
        self.assertEqual(d["modulos"], list(usuarios.CORE))   # só os módulos de fábrica instalados entram na lista (aqui nenhum)
        # erros voltam como 400 com a mensagem
        for ruim in ({"login": "marina", "senha": "senha-boa-1"}, {"login": "x y", "senha": "senha-boa-1"},
                     {"login": "bia", "senha": "curta"}, {"login": "bia", "senha": "senha-boa-1", "modulos": ["inexistente"]}):
            self.assertEqual(self.req("POST", "/api/usuarios/criar", H, ruim, remoto=False)[0], 400, str(ruim))
        self.assertEqual(self.req("POST", "/api/usuarios/criar", H, b"[1]", remoto=False)[0], 400)
        # troca de senha derruba as sessões do usuário
        tok = server.login_usuario("10.1.1.1", "marina", "senha-boa-1")[0]
        ck = "%s=%s" % (server.COOKIE, tok)
        self.assertTrue(server.session_info(ck))
        st, _, _ = self.req("POST", "/api/usuarios/editar", H, {"login": "marina", "senha": "nova-senha-22"}, remoto=False)
        self.assertEqual(st, 200)
        self.assertIsNone(server.session_info(ck))
        self.assertTrue(server.login_usuario("10.1.1.1", "marina", "nova-senha-22")[0])
        # a lista mostra a sessão aberta; excluir derruba e some
        d = json.loads(self.req("GET", "/api/usuarios", remoto=False)[2])
        self.assertEqual([u["sessoes"] for u in d["usuarios"] if u["login"] == "marina"], [1])
        self.assertEqual(self.req("POST", "/api/usuarios/excluir", H, {"login": "marina"}, remoto=False)[0], 200)
        self.assertEqual(self.req("POST", "/api/usuarios/excluir", H, {"login": "marina"}, remoto=False)[0], 400)
        self.assertIsNone(server.session_info(ck))
        # origem estranha não administra
        self.assertEqual(self.req("POST", "/api/usuarios/criar", {"Origin": "http://evil.example"}, {"login": "bia", "senha": "senha-boa-1"}, remoto=False)[0], 403)


if __name__ == "__main__":
    unittest.main()

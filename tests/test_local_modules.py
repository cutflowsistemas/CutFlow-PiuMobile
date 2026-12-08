"""Módulos locais (local/<nome>/): desligados por padrão, só servem o STATIC, rota e trava genéricas.

Os módulos de verdade ficam em local/ e não entram no Git. O teste monta um módulo "demo" num
diretório temporário (NEST_LOCAL_DIR) para não mexer na pasta real.
"""

import http.client
import json
import os
import re
import sys
import tempfile
import threading
import unittest
import unittest.mock
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NEST_DATA", tempfile.mkdtemp(prefix="nest-local-"))
import engine
import server
from http.server import ThreadingHTTPServer

STUB = """
STATIC = ("demo.js", "demo.css", "extra.js", "demo.woff2", "demo.ttf")
PAGE = ("demo.css", "demo.js", "fora.js")
KINDS = ("ticket", "project")
REV_FILE = "demo.json"

class Err(Exception):
    def __init__(self, status, msg):
        self.status = status
        super().__init__(msg)

def handle(method, rest, body, ctx):
    if rest == "boom":
        raise Err(418, "erro do modulo")
    if rest.startswith("lock/"):
        who = ctx["lease_owner"](("ticket", rest[5:]), ctx["tab"])
        if who:
            raise Err(409, "Em edicao: " + who)
    return {"method": method, "rest": rest, "body": body}
"""
TAB_A = "aaaaaaaa-1111"
TAB_B = "bbbbbbbb-2222"


class LocalModuleTests(unittest.TestCase):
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
        self._env = {k: os.environ.get(k) for k in ("NEST_LOCAL", "NEST_LOCAL_DIR", "NEST_DATA", "NEST_MODULES")}
        self.data = Path(tempfile.mkdtemp(prefix="nest-local-data-"))
        self.mods = Path(tempfile.mkdtemp(prefix="nest-local-mods-"))
        os.environ["NEST_DATA"] = str(self.data)
        os.environ["NEST_LOCAL_DIR"] = str(self.mods)
        os.environ.pop("NEST_LOCAL", None)
        os.environ.pop("NEST_MODULES", None)
        demo = self.mods / "demo"
        demo.mkdir()
        (demo / "api.py").write_text(STUB, encoding="utf-8")
        for name in ("demo.js", "demo.css", "seed.json", "segredo.js", "demo.woff2", "demo.ttf"):
            (demo / name).write_text("/* %s */" % name, encoding="utf-8")
        server._LOCAL_MODS.clear()
        server.LEASES.clear()

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        server._LOCAL_MODS.clear()
        server.LEASES.clear()

    def req(self, method, path, headers=None, body=None):
        # 30 s: no qa.py all este arquivo roda junto com os checks jsdom (cada um com servidor) e passava de 10 s
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            c.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            c.putheader("Host", "127.0.0.1:%d" % self.port)
            for k, v in (headers or {}).items():
                c.putheader(k, v)
            c.endheaders(body)
            r = c.getresponse()
            return r.status, r.headers, r.read()
        finally:
            c.close()

    def post(self, path, obj, headers=None):
        body = json.dumps(obj).encode()
        h = {"Content-Type": "application/json", "Content-Length": str(len(body)), **(headers or {})}
        return self.req("POST", path, h, body)

    def test_desligado_sem_env(self):
        mods = json.loads(self.req("GET", "/api/modules")[2])
        self.assertEqual(mods["local"], [])
        self.assertEqual(self.req("GET", "/local/demo/demo.js")[0], 404)
        self.assertEqual(self.post("/api/local/demo/x", {})[0], 404)
        self.assertEqual(self.post("/api/presence", {"tab": TAB_A, "hold": {"kind": "ticket", "id": "t1"}})[0], 400)

    def test_ligado_lista_so_page_dentro_do_static(self):
        os.environ["NEST_LOCAL"] = "1"
        mods = json.loads(self.req("GET", "/api/modules")[2])
        self.assertEqual(mods["local"], [{"name": "demo", "page": ["/local/demo/demo.css", "/local/demo/demo.js"]}])

    def test_pasta_do_instalado_vence(self):
        self.assertEqual(server.local_dir(), self.mods)
        os.environ["NEST_MODULES"] = str(self.data / "modulos")   # programa instalado (Electron)
        self.assertEqual(server.local_dir(), self.data / "modulos")
        os.environ["NEST_LOCAL"] = "1"
        self.assertEqual(server.local_modules(), {})

    def test_presenca_guarda_a_lista_por_2_s_e_rotas_nao(self):
        os.environ["NEST_LOCAL"] = "1"
        real, chamadas, agora = server.local_modules, [], [100.0]
        server._lm_zerar()
        try:
            server.local_modules = lambda: chamadas.append(1) or real()
            with unittest.mock.patch("server.time.monotonic", lambda: agora[0]):
                revs = server.local_revs()
                self.assertIn("demo", revs)
                server.local_kinds()
                agora[0] = 101.9
                server.local_revs()
                self.assertEqual(len(chamadas), 1)   # revs e tipos de trava dividem a mesma lista
                agora[0] = 102.0   # venceu
                server.local_kinds()
                self.assertEqual(len(chamadas), 2)
                os.environ["NEST_LOCAL"] = "0"   # mudou a chave: não usa a lista guardada
                self.assertEqual(server.local_revs(), {})
                os.environ["NEST_LOCAL"] = "1"
                server.local_revs()
                server._lm_zerar()   # instalar/remover/licença/restaurar
                server.local_revs()
                self.assertEqual(len(chamadas), 5)
        finally:
            server.local_modules = real
            server._lm_zerar()
        server.local_revs()   # lista guardada; a rota confere a pasta na hora
        (self.mods / "demo" / "api.py").unlink()
        self.assertEqual(server.local_modules(), {})
        self.assertEqual(self.post("/api/local/demo/x", {})[0], 404)

    def test_subpastas_reservadas_nao_sao_modulo(self):
        os.environ["NEST_LOCAL"] = "1"
        for n in ("pendentes", "removidos"):
            (self.mods / n).mkdir()
            (self.mods / n / "api.py").write_text(STUB, encoding="utf-8")
        self.assertEqual(list(server.local_modules()), ["demo"])

    def test_pasta_sem_api_ou_nome_ruim_nao_conta(self):
        os.environ["NEST_LOCAL"] = "1"
        (self.mods / "vazio").mkdir()
        (self.mods / "Mau Nome").mkdir()
        (self.mods / "Mau Nome" / "api.py").write_text(STUB, encoding="utf-8")
        self.assertEqual(list(server.local_modules()), ["demo"])

    def test_serve_so_o_static(self):
        os.environ["NEST_LOCAL"] = "1"
        st, h, raw = self.req("GET", "/local/demo/demo.js")
        self.assertEqual((st, raw), (200, b"/* demo.js */"))
        self.assertTrue(h["Content-Type"].startswith("text/javascript"))
        self.assertEqual(self.req("HEAD", "/local/demo/demo.css")[0], 200)
        st, h, raw = self.req("GET", "/local/demo/demo.woff2")   # fonte do módulo: tipo fixo
        self.assertEqual((st, h["Content-Type"], raw), (200, "font/woff2", b"/* demo.woff2 */"))
        self.assertEqual(self.req("GET", "/local/demo/demo.ttf")[0], 404)   # no STATIC, mas tipo fora da lista
        for path in ("/local/demo/api.py", "/local/demo/seed.json", "/local/demo/segredo.js", "/local/demo/extra.js",
                     "/local/demo/../demo/demo.js", "/local/demo/sub/demo.js", "/local/outro/demo.js", "/server.py"):
            self.assertEqual(self.req("GET", path)[0], 404, path)

    def test_rota_repassa_metodo_resto_e_corpo(self):
        os.environ["NEST_LOCAL"] = "1"
        st, _, raw = self.post("/api/local/demo/a/b", {"k": 1})
        self.assertEqual(st, 200)
        self.assertEqual(json.loads(raw), {"method": "POST", "rest": "a/b", "body": {"k": 1}})
        self.assertEqual(json.loads(self.req("GET", "/api/local/demo")[2])["rest"], "")
        self.assertEqual(self.req("POST", "/api/local/demo/x", {"Content-Length": "2"}, b"[]")[0], 400)
        self.assertEqual(self.req("POST", "/api/local/demo/x", {"Content-Length": "3"}, b"{x}")[0], 400)
        st, _, raw = self.post("/api/local/demo/boom", {})
        self.assertEqual((st, raw.decode()), (418, "erro do modulo"))

    def test_trava_do_tipo_local_e_rev_no_presence(self):
        os.environ["NEST_LOCAL"] = "1"
        (self.data / "demo.json").write_text('{"rev": 3}', encoding="utf-8")
        st, _, raw = self.post("/api/presence", {"tab": TAB_A, "hold": {"kind": "ticket", "id": "t1"}})
        self.assertEqual(st, 200, raw)
        out = json.loads(raw)
        self.assertEqual((out["hold"], out["local"]), ({"ok": True}, {"demo": 3}))
        self.assertEqual(self.post("/api/local/demo/lock/t1", {}, {"X-Tab": TAB_B})[0], 409)
        self.assertEqual(self.post("/api/local/demo/lock/t1", {}, {"X-Tab": TAB_A})[0], 200)
        self.assertEqual(server.local_kinds(), {"ticket": "demo"})   # "project" é do store: não é tomado
        self.assertEqual(self.post("/api/presence", {"tab": TAB_A, "hold": {"kind": "ticket", "id": "a b"}})[0], 400)
        out = json.loads(self.post("/api/presence", {"tab": TAB_A, "watch": {"kind": "ticket", "id": "t1"}})[2])
        self.assertIsNone(out["watchRev"])

    def test_429_nao_para_o_outro_encaixe(self):
        class Job:
            def __init__(self):
                self.id = "job-local"
                self.stopped = False

            def stop(self):
                self.stopped = True
        job = Job()
        real = engine.start
        n = {"n": 0}

        def start(payload, pool=None, workers=1):
            n["n"] += 1
            if n["n"] > 1:
                raise engine.Busy("ocupado")
            return job

        engine.start = start
        try:
            self.assertEqual(self.post("/api/nest/start", {"groups": {}})[0], 200)
            self.assertEqual(self.post("/api/nest/start", {"groups": {}})[0], 429)
            self.assertFalse(job.stopped)
        finally:
            engine.start = real

    def test_api_modules_leva_o_info_valido(self):
        os.environ["NEST_LOCAL"] = "1"
        info = {"nome": "Demonstração", "descricao": "Módulo de teste", "icone": "i-demo"}
        (self.mods / "demo" / "api.py").write_text(STUB + "\nINFO = %r\n" % info, encoding="utf-8")
        mods = json.loads(self.req("GET", "/api/modules")[2])["local"]
        self.assertEqual(mods, [{"name": "demo", "page": ["/local/demo/demo.css", "/local/demo/demo.js"], "info": info}])

    def test_api_modules_sem_campo_valido_nao_leva_info(self):
        os.environ["NEST_LOCAL"] = "1"
        (self.mods / "demo" / "api.py").write_text(STUB + "\nINFO = {'nome': 7, 'icone': 'x'}\n", encoding="utf-8")
        self.assertEqual(list(json.loads(self.req("GET", "/api/modules")[2])["local"][0]), ["name", "page"])

    def test_gitignore_e_instalador(self):
        gi = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertRegex(gi, r"(?m)^local/\*$")   # tudo fora; só os independentes entram por exceção
        self.assertEqual(sorted(re.findall(r"(?m)^!local/([a-z0-9_-]+)/$", gi)), ["custos", "demandas", "fiscal", "indicadores", "inventario", "monitoramento", "producao"])
        build = (ROOT / "installer" / "build.ps1").read_text(encoding="utf-8")
        listed = build.split("foreach ($f in ", 1)[1].split(")", 1)[0]
        self.assertNotIn("local", listed)
        self.assertIn('<main data-view="produtos">', (ROOT / "index.html").read_text(encoding="utf-8"))


class InfoDoModuloTests(unittest.TestCase):
    """INFO do api.py (docs/MODULOS.md): só texto curto e imprimível e o id de um símbolo chegam à tela."""

    def info(self, valor):
        return server.local_info(SimpleNamespace(INFO=valor))

    def test_os_tres_campos_e_nada_alem_deles(self):
        ok = {"nome": "Estoque", "descricao": "Entradas e saídas de material", "icone": "i-estoque-2"}
        self.assertEqual(self.info(dict(ok, html="<b>x</b>", name="custos")), ok)

    def test_sem_info_ou_info_que_nao_e_dict(self):
        self.assertEqual(server.local_info(SimpleNamespace()), {})
        for valor in (None, "Estoque", ["nome"], ("nome", "x"), 3):
            self.assertEqual(self.info(valor), {}, repr(valor))

    def test_campo_de_tipo_errado_nao_derruba_os_outros(self):
        for ruim in (None, 7, ["a"], {"a": 1}, b"abc", True):
            self.assertEqual(self.info({"nome": ruim, "descricao": "ok", "icone": ruim}), {"descricao": "ok"}, repr(ruim))
            self.assertEqual(self.info({"nome": "ok", "descricao": ruim}), {"nome": "ok"}, repr(ruim))

    def test_limites_de_tamanho_dos_textos(self):
        for campo, maximo in (("nome", 40), ("descricao", 80)):
            for n in (1, maximo):
                self.assertEqual(self.info({campo: "a" * n}), {campo: "a" * n}, (campo, n))
            for n in (0, maximo + 1):
                self.assertEqual(self.info({campo: "a" * n}), {}, (campo, n))

    def test_espacos_das_pontas_saem_antes_de_medir(self):
        self.assertEqual(self.info({"nome": "  " + "a" * 40 + " \n", "descricao": "\t b  c "}),
                         {"nome": "a" * 40, "descricao": "b  c"})
        self.assertEqual(self.info({"nome": "   ", "descricao": "\n\t"}), {})

    def test_caractere_de_controle_ou_invisivel_recusa_o_campo(self):
        for ruim in ("\x00", "\n", "\t", "\x1b", "\x7f", "\x85", " ", "‮", "\ud800"):
            self.assertEqual(self.info({"nome": "a%sb" % ruim, "descricao": "ok"}), {"descricao": "ok"}, repr(ruim))

    def test_html_fica_como_texto(self):
        nome = '<img src=x> & "aspas"'   # quem escapa é a tela
        self.assertEqual(self.info({"nome": nome}), {"nome": nome})

    def test_icone_so_id_de_simbolo(self):
        for bom in ("i-a", "i-box", "i-nota-fiscal-2", "i-" + "a" * 40):
            self.assertEqual(self.info({"icone": bom}), {"icone": bom}, bom)
        for ruim in ("i-", "i-" + "a" * 41, "box", "x-box", "I-box", "i-Box", "i-bo_x", "i-bóx", "i-box\n", " i-box",
                     "i-box ", "#i-box", 'i-a"><img', "ai-box", ""):
            self.assertEqual(self.info({"icone": ruim}), {}, repr(ruim))


if __name__ == "__main__":
    unittest.main()

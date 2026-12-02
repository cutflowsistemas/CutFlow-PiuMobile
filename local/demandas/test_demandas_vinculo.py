"""Login do Piu Core ligado a uma pessoa das Demandas: entra direto como ela, nunca como Escritório, sem código.

Usa o api.py real desta pasta pelo servidor real, com os dados num diretório temporário. A pessoa vem do cadastro do
usuário (servidor), nunca do pedido: um tk de outra pessoa no corpo é ignorado.
"""

import http.client
import json
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "tests"))
os.environ.setdefault("NEST_DATA", tempfile.mkdtemp(prefix="nest-vinc-"))
import _remoto  # noqa: E402
import api as demandas_api  # noqa: E402
import server  # noqa: E402
import usuarios  # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402

API = "/api/local/demandas"
NET = {"Host": "abc-def.trycloudflare.com", "Cf-Connecting-Ip": "200.1.2.3"}
SENHA = _remoto.SENHA


class VinculoTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        server.NET_ON = False
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        self._env = {k: os.environ.get(k) for k in ("NEST_LOCAL", "NEST_LOCAL_DIR", "NEST_DATA")}
        self.data = Path(tempfile.mkdtemp(prefix="nest-vinc-data-"))
        os.environ.update(NEST_DATA=str(self.data), NEST_LOCAL="1", NEST_LOCAL_DIR=str(HERE.parent))
        server._LOCAL_MODS.clear()
        server.NET_ON = True
        server.SESSIONS.clear()
        server.FAILS.clear()
        usuarios._CACHE.clear()
        demandas_api._FIXO.clear()
        # setor e duas pessoas, criados pela máquina (Escritório)
        self.maquina("setor/salvar", {"modo": "novo", "id": "CNC", "nome": "Corte CNC", "icone": "⚙️", "cor": "#3B82F6", "rev": 0})
        self.maquina("pessoa/salvar", {"modo": "novo", "nome": "Helena", "setor": "CNC", "codigo": "1111", "rev": 0})
        self.maquina("pessoa/salvar", {"modo": "novo", "nome": "Carlos", "setor": "CNC", "codigo": "2222", "rev": 0})

    def tearDown(self):
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        server._LOCAL_MODS.clear()
        server.NET_ON = False
        server.SESSIONS.clear()

    # ---------- helpers ----------
    def req(self, method, path, headers=None, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            h = {"Host": "127.0.0.1:%d" % self.port}
            h.update(headers or {})
            if isinstance(body, (dict, list)):
                body = json.dumps(body).encode()
                h["Content-Type"] = "application/json"
            if body is not None:
                h["Content-Length"] = str(len(body))
            c.request(method, path, body=body, headers=h)
            r = c.getresponse()
            return r.status, r.headers, r.read()
        finally:
            c.close()

    def maquina(self, rest, obj):
        st, _, raw = self.req("POST", API + "/" + rest, {"Origin": "http://127.0.0.1:%d" % self.port}, obj)
        self.assertEqual(st, 200, raw.decode("utf-8", "replace"))
        return json.loads(raw)

    def usuario(self, rota, obj, esperado=200):
        st, _, raw = self.req("POST", "/api/usuarios/" + rota, {"Origin": "http://127.0.0.1:%d" % self.port}, obj)
        self.assertEqual(st, esperado, raw.decode("utf-8", "replace"))
        return raw.decode("utf-8")

    def entrar(self, login):
        st, h, raw = self.req("POST", "/api/login", {**NET, "Origin": "https://abc-def.trycloudflare.com"}, {"usuario": login, "senha": SENHA})
        self.assertEqual(st, 200, raw)
        return {**NET, "Cookie": h["Set-Cookie"].split(";")[0]}

    def remoto(self, rest, obj, h, esperado=200):
        st, _, raw = self.req("POST", API + "/" + rest, {**h, "Origin": "https://abc-def.trycloudflare.com"}, obj)
        self.assertEqual(st, esperado, raw.decode("utf-8", "replace"))
        return json.loads(raw) if st == 200 else raw.decode("utf-8")

    def liga(self, login="fulano", pessoa="p0", **kw):
        self.usuario("criar", {"login": login, "senha": SENHA, "modulos": ["demandas"], "pessoa": pessoa, **kw})
        return self.entrar(login)

    # ---------- cadastro ----------
    def test_ligar_libera_demandas_e_aparece_na_lista(self):
        self.usuario("criar", {"login": "fulano", "senha": SENHA, "modulos": [], "pessoa": "p0"})
        u = usuarios.obter("fulano")
        self.assertEqual((u["pessoa"], u["modulos"]), ("p0", ["demandas"]))   # sem marcar Demandas, ela entra sozinha
        d = json.loads(self.req("GET", "/api/usuarios")[2])
        self.assertEqual([p["id"] for p in d["pessoas"]], ["p0", "p1"])
        self.assertEqual({p["id"]: p["usuario"] for p in d["pessoas"]}, {"p0": "fulano", "p1": None})
        self.assertEqual(d["pessoas"][0]["setor_nome"], "Corte CNC")
        self.assertEqual([u["pessoa"] for u in d["usuarios"]], ["p0"])
        self.assertNotIn('"sal"', json.dumps(d))   # só a lista pública, sem código nem sal

    def test_uma_pessoa_um_usuario_e_validacoes(self):
        self.usuario("criar", {"login": "fulano", "senha": SENHA, "pessoa": "p0"})
        self.assertIn("já está ligada ao usuário @fulano", self.usuario("criar", {"login": "outro", "senha": SENHA, "pessoa": "p0"}, 400))
        self.assertIn("não encontrada", self.usuario("criar", {"login": "outro", "senha": SENHA, "pessoa": "p99"}, 400))
        self.assertIn("Pessoa inválida", self.usuario("criar", {"login": "outro", "senha": SENHA, "pessoa": "../x"}, 400))
        self.assertIn("Pessoa inválida", self.usuario("criar", {"login": "outro", "senha": SENHA, "pessoa": 7}, 400))
        self.assertIsNone(usuarios.obter("outro"))
        self.usuario("criar", {"login": "outro", "senha": SENHA, "pessoa": "p1"})
        self.assertIn("já está ligada", self.usuario("editar", {"login": "outro", "pessoa": "p0"}, 400))
        self.usuario("editar", {"login": "fulano", "pessoa": ""})           # soltar
        self.usuario("editar", {"login": "outro", "pessoa": "p0"})          # agora pode
        self.assertEqual((usuarios.obter("fulano")["pessoa"], usuarios.obter("outro")["pessoa"]), (None, "p0"))
        self.usuario("editar", {"login": "outro", "nome": "Outro"})         # editar outra coisa mantém a ligação
        self.assertEqual(usuarios.obter("outro")["pessoa"], "p0")
        self.usuario("editar", {"login": "outro", "pessoa": "p0", "nome": "Outro 2"})   # mesma pessoa de novo: nada a conferir
        self.assertEqual(usuarios.obter("outro")["pessoa"], "p0")

    def test_sem_o_modulo_nao_liga(self):
        os.environ.pop("NEST_LOCAL")
        server._LOCAL_MODS.clear()
        self.assertIn("não está instalado", self.usuario("criar", {"login": "fulano", "senha": SENHA, "pessoa": "p0"}, 400))
        self.usuario("criar", {"login": "fulano", "senha": SENHA})   # sem ligação segue normal
        d = json.loads(self.req("GET", "/api/usuarios")[2])
        self.assertEqual(d["pessoas"], [])

    # ---------- entrada direta ----------
    def test_entra_direto_como_a_pessoa_sem_codigo(self):
        h = self.liga()
        eu = json.loads(self.req("GET", "/api/eu", h)[2])
        self.assertEqual((eu["pessoa"], eu["papel"], eu["modulos"]), ("p0", "completo", ["demandas"]))
        r = self.remoto("entrar_vinculado", {}, h)
        self.assertEqual(r["eu"]["nome"], "Helena")
        self.assertEqual(r["vista"]["papel"], "pessoa")
        self.assertTrue(r["tk"])
        self.assertEqual(self.remoto("entrar_vinculado", {}, h)["tk"], r["tk"])   # o mesmo token enquanto valer
        v = json.loads(self.req("GET", API, h)[2])
        self.assertEqual((v["papel"], v["eu"]["id"]), ("pessoa", "p0"))           # a vista é a da pessoa, nunca a do Escritório
        self.assertEqual(self.remoto("vista", {}, h)["papel"], "pessoa")

    def test_tk_de_outra_pessoa_no_corpo_e_ignorado(self):
        h = self.liga()
        tk_carlos = self.maquina("entrar", {"pessoa": "p1", "codigo": "2222"})["tk"]
        corpo = {"tk": tk_carlos, "titulo": "Afiar a fresa", "tipo": "man", "motivo": "Outro", "prio": "norm", "est": 30,
                 "para": {"s": "CNC", "p": None}, "desc": ""}
        v = self.remoto("demanda/criar", corpo, h)
        self.assertEqual(v["papel"], "pessoa")
        self.assertEqual(v["eu"]["id"], "p0")                    # agiu como Helena, não como Carlos
        self.assertEqual(v["demandas"][0]["de"]["p"], "p0")
        v = self.remoto("vista", {"tk": tk_carlos}, h)
        self.assertEqual(v["eu"]["id"], "p0")
        v = self.remoto("vista", {"tk": "inventado"}, h)         # tk lixo também não derruba nem muda quem é
        self.assertEqual(v["eu"]["id"], "p0")

    def test_codigo_e_troca_de_pessoa_recusados(self):
        h = self.liga()
        self.assertIn("já está ligado", self.remoto("entrar", {"pessoa": "p1", "codigo": "2222"}, h, 403))
        self.assertEqual(self.remoto("sair", {"tk": "x"}, h), {"ok": True})
        self.assertEqual(self.remoto("vista", {}, h)["eu"]["id"], "p0")   # "sair" não derruba a ligação
        for rota in ("setor/salvar", "pessoa/salvar", "crono"):             # e nunca vira Escritório
            self.assertEqual(self.req("POST", API + "/" + rota, {**h, "Origin": "https://abc-def.trycloudflare.com"},
                                      {"modo": "novo", "id": "X", "nome": "X", "rev": 0})[0] in (200,), False, rota)

    def test_sem_ligacao_continua_como_antes(self):
        self.usuario("criar", {"login": "chefe", "senha": SENHA, "modulos": ["demandas"]})
        h = self.entrar("chefe")
        self.assertIn("não está ligado", self.remoto("entrar_vinculado", {}, h, 403))
        v = json.loads(self.req("GET", API, h)[2])
        self.assertEqual(v["papel"], "adm")                                  # sem ligação: Escritório, como já era
        self.assertEqual(json.loads(self.req("GET", "/api/eu", h)[2])["pessoa"], None)
        st, _, _ = self.req("POST", API + "/entrar_vinculado", {"Origin": "http://127.0.0.1:%d" % self.port}, {})   # a máquina não tem pessoa
        self.assertEqual(st, 403)

    def test_pessoa_desativada_explica(self):
        h = self.liga()
        rv = [p["_rv"] for p in json.loads(self.req("GET", API)[2])["pessoas"] if p["id"] == "p0"][0]
        self.maquina("pessoa/ativar", {"id": "p0", "rev": rv})   # alterna: desativa a pessoa
        msg = self.remoto("entrar_vinculado", {}, h, 401)
        self.assertIn("desativada ou foi removida", msg)
        self.assertEqual(self.remoto("vista", {}, h, 401), "Identifique-se de novo.")

    def test_aparelho_do_chao_ligado_entra_direto(self):
        h = self.liga(login="tablet", chao=True)
        self.assertEqual(json.loads(self.req("GET", "/api/eu", h)[2])["papel"], "operador")
        self.assertEqual(self.remoto("entrar_vinculado", {}, h)["eu"]["id"], "p0")   # a lista do chão libera a rota
        v = json.loads(self.req("GET", API, h)[2])
        self.assertEqual((v["papel"], v["eu"]["id"]), ("pessoa", "p0"))             # e não mostra a lista "quem é você?"
        self.assertEqual(self.remoto("entrar", {"pessoa": "p1", "codigo": "2222"}, h, 403).count("ligado"), 1)

    def test_token_fixo_renova_quando_vence(self):
        pid = "p0"
        tk1 = demandas_api._tk_fixo(pid)
        self.assertEqual(demandas_api._tk_fixo(pid), tk1)
        self.assertEqual(demandas_api._tk_pessoa(tk1), pid)
        with mock.patch.object(demandas_api, "_parede", return_value=demandas_api._parede() + demandas_api.TK_VIDA_S + 5):
            tk2 = demandas_api._tk_fixo(pid)   # o de antes venceu: nasce outro
        self.assertNotEqual(tk2, tk1)


if __name__ == "__main__":
    unittest.main()

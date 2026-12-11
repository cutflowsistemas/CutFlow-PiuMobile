"""Monitoramento pelo servidor de verdade: liga só com NEST_LOCAL=1, entrega só o STATIC, só o administrador e o
computador principal entram, o coletor nasce com o gancho e nada sensível sai. Dados em pasta temporária.
"""

import http.client
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("NEST_DATA", tempfile.mkdtemp(prefix="nest-mon-"))
import server  # noqa: E402
from http.server import ThreadingHTTPServer  # noqa: E402

API = "/api/local/monitoramento"
VIVO = API + "/ao-vivo/"
ESTATICOS = ("monitoramento.js", "monitoramento.css", "monitoramento-bricolage.woff2")


THREADS = ["monitoramento-gravador", "monitoramento-lento", "monitoramento-processos", "monitoramento-rapido"]


def threads():
    return sorted(t.name for t in threading.enumerate() if t.name.startswith("monitoramento-") and t.is_alive())


class Base(unittest.TestCase):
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
        self.data = Path(tempfile.mkdtemp(prefix="nest-mon-data-"))
        os.environ.update(NEST_DATA=str(self.data), NEST_LOCAL="1", NEST_LOCAL_DIR=str(HERE.parent))
        server.NET_ON = False
        server.SESSIONS.clear()
        server._desligar_ganchos()
        server._LOCAL_MODS.clear()
        self.addCleanup(self.esquecer_vida)

    def esquecer_vida(self):
        gravador = sys.modules.get("monitoramento_gravador")
        if gravador:   # cada teste usa uma pasta nova: a partida é marcada de novo
            gravador._VIDAS.clear()

    def tearDown(self):
        server._desligar_ganchos()
        server._LOCAL_MODS.clear()
        for k, v in self._env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        server.NET_ON = False
        server.SESSIONS.clear()

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            h = {"Host": "127.0.0.1:%d" % self.port, **(headers or {})}
            c.request(method, path, body=None if body is None else json.dumps(body).encode("utf-8"), headers=h)
            r = c.getresponse()
            return r.status, r.read()
        finally:
            c.close()

    def ligar(self):
        server._GANCHO["on"] = True
        server.local_modules()

    def rede(self, login, modulos, admin=False, chao=False):
        server.NET_ON = True
        server.usuarios.criar({"login": login, "senha": "senha-teste-123", "modulos": modulos, "admin": admin, "chao": chao},
                              server.usuarios.modulos_conhecidos(["monitoramento"]))
        server.SESSIONS[server._token_hash("tok-" + login)] = {"exp": time.time() + 60, "usuario": login}
        return {"Host": "abc-def.trycloudflare.com", "Cf-Connecting-Ip": "200.1.2.3",
                "Cookie": server.COOKIE + "=tok-" + login}

    def vivo(self, seq=0, headers=None):
        st, raw = self.req("GET", VIVO + str(seq), headers=headers)
        self.assertEqual(st, 200, raw)
        return json.loads(raw)

    def amostras(self):
        fim = time.monotonic() + 8
        while True:
            v = self.vivo()
            if v["amostras"] and v["estado"]["espaco"]:
                return v
            self.assertLess(time.monotonic(), fim, "o coletor não amostrou")
            time.sleep(0.1)


class Portao(Base):
    def test_fechado_sem_env(self):
        os.environ.pop("NEST_LOCAL")
        self.ligar()
        self.assertNotIn("monitoramento", [m["name"] for m in json.loads(self.req("GET", "/api/modules")[1])["local"]])
        self.assertEqual(self.req("GET", "/local/monitoramento/monitoramento.js")[0], 404)
        self.assertEqual(self.req("GET", VIVO + "0")[0], 404)
        self.assertEqual(threads(), [])

    def test_pagina_info_e_so_o_static(self):
        meu = next(m for m in json.loads(self.req("GET", "/api/modules")[1])["local"] if m["name"] == "monitoramento")
        self.assertEqual(meu["page"], ["/local/monitoramento/monitoramento.css", "/local/monitoramento/monitoramento.js"])
        self.assertEqual(meu["info"], {"nome": "Monitoramento", "descricao": "Saúde da máquina e do Piu Core em tempo real",
                                       "icone": "i-monitoramento"})
        for nome in ESTATICOS:
            self.assertEqual(self.req("GET", "/local/monitoramento/" + nome)[0], 200, nome)
        for fora in ("api.py", "monitoramento_coletor.py", "monitoramento_coleta_win.py", "contrato.json", "CONTRATO.md",
                     "test_monitoramento_gate.py", "../monitoramento/api.py"):
            self.assertEqual(self.req("GET", "/local/monitoramento/" + fora)[0], 404, fora)

    def test_so_computador_principal_e_administrador(self):
        self.ligar()
        server.NET_ON = True
        anonimo = {"Host": "abc-def.trycloudflare.com", "Cf-Connecting-Ip": "200.1.2.3"}
        self.assertEqual(self.req("GET", VIVO + "0", headers=anonimo)[0], 401)
        casos = (("sem", [], False, False, 403), ("com", ["monitoramento"], False, False, 403),
                 ("chao", ["monitoramento", "producao"], False, True, 403), ("chefe", [], True, False, 200),
                 ("chefechao", [], True, True, 200))   # administrador nunca é aparelho do chão
        for login, mods, admin, chao, esperado in casos:
            self.assertEqual(self.req("GET", VIVO + "0", headers=self.rede(login, mods, admin, chao))[0], esperado, login)
        server.NET_ON = False
        self.assertEqual(self.req("GET", VIVO + "0")[0], 200)

    def test_sem_permissao_nem_o_caminho_desconhecido_responde(self):
        comum = self.rede("comum", ["monitoramento"])
        for caminho in (VIVO + "abc", API, API + "/outra"):
            self.assertEqual(self.req("GET", caminho, headers=comum)[0], 403, caminho)

    def test_numero_da_amostra(self):
        self.ligar()
        for ruim in ("", "abc", "-1", "1.5", "+1", "%31", "1234567890123", "1%20", "%D9%A1"):
            self.assertEqual(self.req("GET", VIVO + ruim)[0], 400, repr(ruim))
        for bom in ("0", "7", "999999999999"):
            self.assertEqual(self.req("GET", VIVO + bom)[0], 200, bom)

    def test_caminho_ou_metodo_desconhecido(self):
        self.ligar()
        for caminho in (API, API + "/ao-vivo", VIVO + "1/2", API + "/historico", API + "/historico/24h/x", API + "/outra/0",
                        API + "/regra", API + "/alerta/reconhecer"):
            self.assertEqual(self.req("GET", caminho)[0], 404, caminho)
        for caminho in (VIVO + "0", API + "/historico/24h", API + "/alerta", API + "/regra/cpu", API + "/restaurar"):
            self.assertEqual(self.req("POST", caminho, {})[0], 404, caminho)

    def test_sem_coletor_responde_503(self):
        st, raw = self.req("GET", VIVO + "0")
        self.assertEqual(st, 503, raw)
        self.assertEqual(threads(), [])


class AoVivo(Base):
    def test_dados_de_verdade_desta_maquina(self):
        self.ligar()
        v = self.amostras()
        a, e = v["amostras"][-1], v["estado"]
        self.assertTrue(0 <= a["cpu"] <= 100)
        self.assertEqual(len(a["nucleos"]), min(os.cpu_count(), 64))
        self.assertTrue(0 < a["mem"]["usada"] < a["mem"]["total"])
        self.assertTrue(800 <= a["dt"] <= 2000, a["dt"])
        self.assertLess(abs(v["agora"] - a["t"]), 3000)
        self.assertEqual({x["id"] for x in e["espaco"]}, {"sistema", "dados"})
        self.assertEqual(e["maquina"]["endereco"], "127.0.0.1:%d" % server.PORT)
        seguintes = self.vivo(v["seq"])
        self.assertTrue(all(x["s"] > v["seq"] for x in seguintes["amostras"]))

    def test_nada_sensivel_na_resposta(self):
        self.rede("chefe", [], admin=True)
        server.NET_ON = False
        (self.data / "store.json").write_text('{"projects": [{"name": "cliente-secreto"}]}', encoding="utf-8")
        self.ligar()
        texto = json.dumps(self.amostras(), ensure_ascii=False)
        usuario = server.usuarios.obter("chefe")
        for proibido in (str(self.data), self.data.name, str(ROOT), "tok-chefe", server._token_hash("tok-chefe"),
                         usuario["hash"], "senha-teste-123", "cliente-secreto"):
            self.assertNotIn(proibido, texto)
            self.assertNotIn(proibido.replace("\\", "\\\\"), texto)

    def test_so_grava_o_proprio_historico(self):
        self.ligar()
        self.amostras()
        gravados = sorted(p.relative_to(self.data).as_posix() for p in self.data.rglob("*")
                          if p.is_file() and p.parent.name != "logs")
        self.assertEqual(gravados, ["monitoramento/batimentos.jsonl"])

    def test_historico(self):
        self.ligar()
        for periodo in ("15min", "1h", "24h", "7d"):
            st, raw = self.req("GET", API + "/historico/" + periodo)
            self.assertEqual((st, json.loads(raw)["periodo"]), (200, periodo), raw)
        for ruim in ("", "1d", "30d", "1h%20", "..", "7D"):
            self.assertEqual(self.req("GET", API + "/historico/" + ruim)[0], 400, ruim)

    def test_regra_pela_rota_com_conflito(self):
        self.ligar()
        corpo = {"rev": 0, "id": "cpu", "ligada": False, "limite": 70}
        st, raw = self.req("POST", API + "/regra", corpo)
        vista = json.loads(raw)
        self.assertEqual((st, vista["rev"], vista["regras"][0]["ligada"], vista["regras"][0]["limite"]), (200, 1, False, 70))
        self.assertEqual(self.req("POST", API + "/regra", corpo)[0], 409)
        self.assertEqual(self.req("POST", API + "/regra", dict(corpo, rev=1, limite=7000))[0], 400)
        self.assertEqual(self.req("POST", API + "/alerta/reconhecer", {"rev": 1, "id": "nada-1"})[0], 404)
        self.assertEqual(json.loads((self.data / "monitoramento.json").read_text(encoding="utf-8"))["rev"], 1)
        (self.data / "monitoramento.json").write_text("{quebrado", encoding="utf-8")
        (self.data / "monitoramento.json.bak").unlink(missing_ok=True)
        self.assertEqual(self.req("POST", API + "/regra", dict(corpo, rev=9))[0], 503)

    def test_quem_nao_pode_ver_nao_muda_regra(self):
        self.ligar()
        for login, mods, chao in (("comum", ["monitoramento"], False), ("chao", ["monitoramento", "producao"], True)):
            cab = self.rede(login, mods, False, chao)
            for rota, corpo in (("/regra", {"rev": 0, "id": "cpu", "ligada": False}), ("/alerta/reconhecer", {"rev": 0, "id": "x"})):
                self.assertEqual(self.req("POST", API + rota, corpo, cab)[0], 403, (login, rota))
        self.assertFalse((self.data / "monitoramento.json").exists())
        self.assertEqual(self.req("POST", API + "/regra", {"rev": 0, "id": "cpu", "ligada": True},
                                  self.rede("chefe", [], admin=True))[0], 200)

    def test_desligar_marca_a_parada(self):
        self.ligar()
        server._desligar_ganchos()
        linhas = (self.data / "monitoramento" / "batimentos.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertIn(json.loads(linhas[-1])["tipo"], ("parada", "inicio"))

    def test_gancho_liga_recarrega_e_desliga_sem_sobrar_thread(self):
        self.ligar()
        self.assertEqual(threads(), THREADS)
        vida = self.vivo()["vida"]
        server.caches_limpar()   # o mesmo caminho da restauração de backup
        server.local_modules()
        self.assertEqual(threads(), THREADS)
        self.assertNotEqual(self.vivo()["vida"], vida)
        server._desligar_ganchos()
        self.assertEqual(threads(), [])
        self.assertEqual((server.OBSERVADORES, self.req("GET", VIVO + "0")[0]), ((), 503))

    def espera(self, condicao):
        fim = time.monotonic() + 8
        while True:
            estado = self.vivo()["estado"]
            if condicao(estado):
                return estado
            self.assertLess(time.monotonic(), fim, "o estado não chegou lá")
            time.sleep(0.2)

    def test_pedidos_de_verdade_aparecem_no_painel(self):
        self.ligar()
        self.assertEqual([n for n, _ in server.OBSERVADORES], ["monitoramento"])
        for _ in range(3):
            self.assertEqual(self.req("GET", "/api/eu")[0], 200)
        aba = {"X-Tab": "aaaaaaaa-1111", "User-Agent": "Mozilla/5.0 (Windows NT 10.0)"}
        self.assertEqual(self.req("POST", "/api/presence", {"tab": "aaaaaaaa-1111"}, aba)[0], 200)
        e = self.espera(lambda e: e["sessoes"]["agora"] == 1 and e["caminho"]["req_s"] > 0)
        tela = e["sessoes"]["lista"][0]
        self.assertEqual((tela["aparelho"], tela["papel"], tela["ip"]), ("computador Windows", "maquina", "127.0.0.1"))
        rotas = {x["rota"]: x["n"] for x in e["rotas"]}
        self.assertEqual((rotas["/api/eu"], rotas["/api/presence"]), (3, 1))
        self.assertFalse([r for r in rotas if "monitoramento" in r])   # olhar o painel não conta
        self.assertNotIn("aaaaaaaa-1111", json.dumps(self.vivo()))

    def test_entradas_erradas_e_bloqueio_pela_rede(self):
        self.rede("chefe", [], admin=True)
        self.ligar()
        server.FAILS.clear()
        self.addCleanup(server.FAILS.clear)
        tunel = {"Host": "abc-def.trycloudflare.com", "Cf-Connecting-Ip": "200.9.9.9"}
        status = [self.req("POST", "/api/login", {"usuario": "chefe", "senha": "senha-errada-xyz"}, tunel)[0] for _ in range(5)]
        self.assertEqual(status, [401, 401, 401, 401, 429])
        server.NET_ON = False
        e = self.espera(lambda e: e["seguranca"]["bloqueadas_hoje"] == 1 and e["seguranca"]["bloqueados"])
        s = e["seguranca"]
        self.assertEqual((s["entradas"], s["erradas"], [b["ip"] for b in s["bloqueados"]]), (0, 4, ["200.9.9.9"]))
        self.assertNotIn("senha-errada-xyz", json.dumps(e))


if __name__ == "__main__":
    unittest.main()

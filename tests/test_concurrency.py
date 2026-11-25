"""Vários aparelhos ao mesmo tempo: gravação por item, trava de edição, presença e sessões que sobrevivem."""
import http.client, json, os, shutil, sys, tempfile, threading, unittest
from pathlib import Path
sys.path.insert(0, os.environ.get("NEST_SRC") or str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("NEST_DATA", tempfile.mkdtemp(prefix="nest-conc-"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _remoto
import server
import store
from http.server import ThreadingHTTPServer

TAB_A, TAB_B = "aaaaaaaa-0000-0000-0000-000000000001", "bbbbbbbb-0000-0000-0000-000000000002"


class Base(unittest.TestCase):
    def setUp(self):
        # pasta própria por teste: nada vai para data/ real
        self._data = os.environ.get("NEST_DATA")
        self.data = Path(tempfile.mkdtemp(prefix="nest-conc-"))
        os.environ["NEST_DATA"] = str(self.data)
        server.LEASES.clear()
        server.DOC_REVS.clear()
        server.SESSIONS.clear()

    def tearDown(self):
        os.environ["NEST_DATA"] = self._data
        shutil.rmtree(self.data, ignore_errors=True)


class OpsTests(Base):
    def seed(self):
        store.save({"products": [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}]}, 0)
        return store.load()

    def test_itens_diferentes_os_dois_gravam(self):
        doc = self.seed()
        a, b = doc["products"]
        r1 = store.save_ops({"products": {"upsert": [{"item": {"id": "a", "name": "A1"}, "base": a}]}})
        r2 = store.save_ops({"products": {"upsert": [{"item": {"id": "b", "name": "B2"}, "base": b}]}})
        self.assertEqual(r1["conflicts"] + r2["conflicts"], [])
        self.assertEqual([p["name"] for p in store.load()["products"]], ["A1", "B2"])
        self.assertEqual(r2["rev"], doc["rev"] + 2)
        self.assertEqual(r2["store"]["products"], store.load()["products"])   # cliente absorve o dos outros

    def test_mesmo_item_conflito_fica_o_primeiro(self):
        a = self.seed()["products"][0]
        store.save_ops({"products": {"upsert": [{"item": {"id": "a", "name": "1º"}, "base": a}]}})
        r = store.save_ops({"products": {"upsert": [{"item": {"id": "a", "name": "2º"}, "base": a}]}})
        self.assertEqual(r["conflicts"], [{"key": "products", "id": "a"}])
        self.assertEqual(store.load()["products"][0]["name"], "1º")
        # remover com base velha também é conflito; base certa remove
        r = store.save_ops({"products": {"remove": [{"id": "a", "base": a}]}})
        self.assertEqual(r["conflicts"], [{"key": "products", "id": "a"}])
        cur = store.load()["products"][0]
        self.assertEqual(store.save_ops({"products": {"remove": [{"id": "a", "base": cur}]}})["conflicts"], [])
        self.assertEqual([p["id"] for p in store.load()["products"]], ["b"])

    def test_novo_repetido_settings_presets(self):
        self.seed()
        r = store.save_ops({"plans": {"upsert": [{"item": {"id": "p1", "n": 1}, "base": None}]}})
        self.assertEqual(r["conflicts"], [])
        same = store.save_ops({"plans": {"upsert": [{"item": {"id": "p1", "n": 1}, "base": None}]}})
        self.assertEqual((same["conflicts"], same["rev"]), ([], r["rev"]))   # já igual: nada muda, rev parada
        r = store.save_ops({"settings": {"set": {"mix": True}}, "presets": {"list": [{"x": 1}], "base": []}})
        self.assertEqual(r["conflicts"], [])
        doc = store.load()
        self.assertEqual((doc["settings"]["mix"], doc["presets"]), (True, [{"x": 1}]))
        self.assertIn("naming", doc["settings"])   # subchave não enviada fica
        r = store.save_ops({"presets": {"list": [{"x": 2}], "base": []}})
        self.assertEqual(r["conflicts"], [{"key": "presets", "id": None}])

    def test_settings_com_base(self):
        self.seed()
        store.save_ops({"settings": {"set": {"sheets": [{"w": 1}]}, "base": {"sheets": None}}})
        r = store.save_ops({"settings": {"set": {"sheets": [{"w": 2}], "mix": True}, "base": {"sheets": None}}})
        self.assertEqual(r["conflicts"], [{"key": "settings", "id": "sheets"}])
        doc = store.load()
        self.assertEqual((doc["settings"]["sheets"], doc["settings"]["mix"]), ([{"w": 1}], True))   # fica o 1º; sem base grava
        r = store.save_ops({"settings": {"set": {"sheets": [{"w": 3}]}, "base": {"sheets": [{"w": 1}]}}})
        self.assertEqual((r["conflicts"], store.load()["settings"]["sheets"]), ([], [{"w": 3}]))
        store.save_ops({"settings": {"set": {"sheets": []}}})   # aba antiga, sem base: a última vale
        self.assertEqual(store.load()["settings"]["sheets"], [])

    def test_validacao_comum(self):
        for bad in ({"library": {"upsert": [{"item": {"id": "../x", "name": "n"}, "base": None}]}},
                    {"products": {"upsert": [{"item": {"name": "sem id"}, "base": None}]}},
                    {"products": {"upsert": "x"}}, {"settings": {"set": []}}, []):
            with self.assertRaises(ValueError, msg=bad):
                store.save_ops(bad)

    def test_patch_antigo_rev_velha(self):
        self.seed()
        with self.assertRaises(store.Conflict):
            store.save({"products": []}, 0)


class LeaseTests(Base):
    def test_concede_nega_assume_expira(self):
        key = ("project", "p1")
        self.assertEqual(server.lease(TAB_A, key, False, "PC", now=100), {"ok": True})
        self.assertEqual(server.lease(TAB_B, key, False, "celular", now=101), {"ok": False, "who": "PC"})
        self.assertEqual(server.lease_owner(key, TAB_B, now=101), "PC")
        self.assertIsNone(server.lease_owner(key, TAB_A, now=101))
        self.assertIsNone(server.lease_owner(key, None, now=101))   # aba antiga, sem X-Tab: só a rev
        self.assertEqual(server.lease(TAB_B, key, True, "celular", now=102), {"ok": True})
        self.assertEqual(server.lease(TAB_A, key, False, "PC", now=103), {"ok": False, "who": "celular"})
        self.assertEqual(server.lease(TAB_A, key, False, "PC", now=102 + server.LEASE_TTL + 1), {"ok": True})

    def test_hold_null_e_troca_soltam(self):
        k1, k2 = ("product", "x"), ("product", "y")
        server.lease(TAB_A, k1, False, "PC", now=100)
        server.lease(TAB_A, k2, False, "PC", now=101)   # abriu outro: o primeiro fica livre
        self.assertEqual(server.lease(TAB_B, k1, False, "cel", now=102), {"ok": True})
        server.lease(TAB_A, None, False, "PC", now=103)
        self.assertEqual(server.lease(TAB_B, k2, False, "cel", now=104), {"ok": True})


class HandlerTests(Base):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def post(self, path, obj, headers=None):
        body = json.dumps(obj).encode()
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            c.request("POST", path, body, {"Content-Type": "application/json", **(headers or {})})
            r = c.getresponse()
            return r.status, r.read().decode("utf-8")
        finally:
            c.close()

    def test_save_de_quem_nao_tem_a_trava(self):
        server.lease(TAB_A, ("product", "p1"), False, "computador principal")
        st, text = self.post("/api/product/p1", {"parts": []}, {"X-Tab": TAB_B})
        self.assertEqual(st, 409)
        self.assertTrue(text.startswith("Em edição:"), text)
        self.assertEqual(self.post("/api/product/p1/delete", {}, {"X-Tab": TAB_B})[0], 409)
        self.assertFalse((self.data / "product_p1.json").exists())
        self.assertEqual(self.post("/api/product/p1", {"parts": []}, {"X-Tab": TAB_A})[0], 200)
        self.assertEqual(self.post("/api/product/p1", {"parts": []})[0], 200)   # aba antiga: rev de sempre

    def test_presenca(self):
        hold = {"kind": "project", "id": "p9"}
        st, text = self.post("/api/presence", {"tab": TAB_A, "hold": hold, "take": False, "watch": hold})
        self.assertEqual(st, 200, text)
        out = json.loads(text)
        self.assertEqual((out["hold"], out["watchRev"], out["local"]), ({"ok": True}, 0, {}))
        self.assertEqual(self.post("/api/project/p9", {"parts": []}, {"X-Tab": TAB_A})[0], 200)
        out = json.loads(self.post("/api/presence", {"tab": TAB_B, "hold": hold, "watch": hold})[1])
        self.assertEqual(out["hold"], {"ok": False, "who": "computador principal"})
        self.assertEqual(out["watchRev"], 1)
        self.post("/api/store", {"ops": {"models": {"upsert": [{"item": {"id": "c1"}, "base": None}]}}})
        self.assertEqual(json.loads(self.post("/api/presence", {"tab": TAB_B})[1])["rev"], 1)
        for bad in ({"tab": "x"}, {"tab": TAB_A, "hold": {"kind": "store", "id": "a"}},
                    {"tab": TAB_A, "watch": {"kind": "project", "id": "../a"}}, {"tab": TAB_A, "hold": {"kind": "ticket", "id": "t1"}}, []):
            self.assertEqual(self.post("/api/presence", bad)[0], 400, bad)
        self.assertEqual(self.post("/api/presence", {"tab": TAB_A}, {"Origin": "http://evil.example"})[0], 403)

    def test_store_ops_pela_rota(self):
        st, text = self.post("/api/store", {"ops": {"projects": {"upsert": [{"item": {"id": "p", "n": 1}, "base": None}]}}})
        self.assertEqual(st, 200, text)
        out = json.loads(text)
        self.assertEqual((out["rev"], out["conflicts"], out["store"]["projects"]), (1, [], [{"id": "p", "n": 1}]))
        self.assertEqual(self.post("/api/store", {"rev": 0, "patch": {"projects": []}})[0], 409)   # formato antigo igual


class SessionTests(Base):
    def test_sessao_persiste_so_com_hash(self):
        tok = _remoto.token("10.0.0.7")
        raw = (self.data / "sessoes.json").read_text(encoding="utf-8")
        self.assertNotIn(tok, raw)
        self.assertIn(server._token_hash(tok), json.loads(raw))
        server.SESSIONS.clear()   # servidor reiniciado
        server.sessions_load()
        self.assertTrue(server.session_info("%s=%s" % (server.COOKIE, tok)))

    def test_revogar_limpa_o_arquivo(self):
        tok = _remoto.token("10.0.0.7")
        server.sessoes_revogar()
        self.assertEqual(json.loads((self.data / "sessoes.json").read_text(encoding="utf-8")), {})
        server.sessions_load()
        self.assertIsNone(server.session_info("%s=%s" % (server.COOKIE, tok)))


if __name__ == "__main__":
    unittest.main()

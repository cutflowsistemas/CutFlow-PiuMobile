import io, json, os, sys, tempfile, time, unittest, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["NEST_DATA"] = tempfile.mkdtemp(prefix="nest-test-")
import store, backup

SENHA = "correta horse 42"


def fresh():
    # pasta-pai própria: o teste de zip-slip olha o pai, e o %TEMP% compartilhado pode ter sobra de outra rodada
    d = Path(tempfile.mkdtemp(prefix="nest-test-")) / "data"
    d.mkdir()
    os.environ["NEST_DATA"] = str(d)
    return d


def evil(entries: dict, senha: str = SENHA) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return backup._encrypt(buf.getvalue(), senha)


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.d = fresh()
        self.dest = Path(tempfile.mkdtemp(prefix="nest-bak-"))
        store.save({"models": [{"id": "m1"}]}, store.load()["rev"])
        store.log("import", {"n": 1}, "p1")

    def snap(self):
        return {p.name: p.read_bytes() for p in self.d.iterdir() if p.is_file()}

    def test_round_trip(self):
        f = backup.criar(self.dest, SENHA)
        self.assertRegex(f.name, backup.FILE_RE)
        self.assertEqual(f.read_bytes()[:5], b"CFBK1")
        self.assertNotIn(b"m1", f.read_bytes())  # conteúdo cifrado
        store.save({"models": []}, store.load()["rev"])
        backup.restaurar(f, SENHA)
        self.assertEqual(store.load()["models"], [{"id": "m1"}])
        self.assertEqual(store.read_history()["total"], 1)

    def test_empty_password_refused(self):
        with self.assertRaises(ValueError):
            backup.criar(self.dest, "")
        self.assertEqual(list(self.dest.iterdir()), [])

    def assertRejected(self, f, senha=SENHA, msg=None):
        before = self.snap()
        with self.assertRaises(ValueError) as cm:
            backup.restaurar(f, senha)
        self.assertNotIn(senha, str(cm.exception))
        if msg:
            self.assertEqual(str(cm.exception), msg)
        self.assertEqual(self.snap(), before)
        self.assertFalse((self.d / "backups").exists())  # nem a pasta "antes" foi criada

    def test_wrong_password(self):
        self.assertRejected(backup.criar(self.dest, SENHA), "outra senha", backup.BAD)

    def test_truncated(self):
        f = backup.criar(self.dest, SENHA)
        f.write_bytes(f.read_bytes()[:-10])
        self.assertRejected(f, msg=backup.BAD)

    def test_flipped_byte(self):
        f = backup.criar(self.dest, SENHA)
        for pos in (6, 40, -1):  # sal, corpo, tag
            b = bytearray(backup.criar(self.dest, SENHA).read_bytes())
            b[pos] ^= 1
            f.write_bytes(bytes(b))
            self.assertRejected(f, msg=backup.BAD)

    def test_bad_magic(self):
        f = self.dest / "x.cfbak"
        f.write_bytes(b"PK\x03\x04" + b"\0" * 100)
        self.assertRejected(f)

    def test_zip_slip_rejected(self):
        for name in ("../x.json", "sub/x.json", "/abs.json", "C:/x.json", "..\\x.json", "x.txt"):
            f = self.dest / "evil.cfbak"
            f.write_bytes(evil({"store.json": "{}", name: "{}"}))
            self.assertRejected(f)
        self.assertFalse((self.d.parent / "x.json").exists())

    def test_duplicate_names_rejected(self):
        f = self.dest / "dup.cfbak"
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # zipfile avisa sobre nome duplicado
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as zf:
                zf.writestr("store.json", "{}")
                zf.writestr("store.json", "{}")
        f.write_bytes(backup._encrypt(buf.getvalue(), SENHA))
        self.assertRejected(f)

    def test_non_json_rejected(self):
        f = self.dest / "bad.cfbak"
        f.write_bytes(evil({"store.json": "{quebrado"}))
        self.assertRejected(f)
        f.write_bytes(backup._encrypt(b"nao e zip", SENHA))
        self.assertRejected(f)

    def test_size_cap(self):
        f = self.dest / "big.cfbak"
        f.write_bytes(evil({"store.json": "{}", "h.jsonl": "x" * 2000}))
        old = backup.MAX_BYTES
        backup.MAX_BYTES = 1000
        try:
            self.assertRejected(f)
        finally:
            backup.MAX_BYTES = old

    def test_restore_keeps_previous_copy(self):
        f = backup.criar(self.dest, SENHA)
        store.save({"models": [{"id": "novo"}]}, store.load()["rev"])  # cria store.json.bak
        store.save_project("p9", {"parts": [9]})  # só existe depois do backup
        current = (self.d / "store.json").read_bytes()
        antes = backup.restaurar(f, SENHA)
        self.assertTrue(antes.name.startswith("antes-restaurar-"))
        self.assertEqual(antes.parent, self.d / "backups")
        self.assertEqual((antes / "store.json").read_bytes(), current)
        self.assertTrue((antes / "store.json.bak").exists())
        self.assertTrue((antes / "project_p9.json").exists())
        self.assertFalse((self.d / "project_p9.json").exists())
        self.assertNotEqual(backup.restaurar(f, SENHA), antes)  # 2º restauro no mesmo segundo

    def test_restore_failure_puts_data_back(self):
        f = backup.criar(self.dest, SENHA)
        store.save_project("p9", {"parts": [9]})
        before = self.snap()
        real, calls = store.atomic_write, []
        def boom(path, text):
            calls.append(path)
            if len(calls) == 2:
                raise OSError("disco cheio")
            real(path, text)
        store.atomic_write = boom
        try:
            with self.assertRaises(OSError):
                backup.restaurar(f, SENHA)
        finally:
            store.atomic_write = real
        self.assertEqual(self.snap(), before)

    def test_windows_device_names_refused(self):
        for n in ("CON.json", "nul.jsonl", "com1.json", "LPT9.json"):
            self.assertIsNone(backup.NAME_RE.match(n), n)
        self.assertTrue(backup.NAME_RE.match("console.json"))

    def test_config_not_in_backup_nor_replaced(self):
        backup.gravar_config({"auto": True, "destino": str(self.dest), "senha": backup.guardar_senha(SENHA)})
        f = backup.criar(self.dest, SENHA)
        backup.gravar_config({"auto": False, "manter": 3})
        backup.restaurar(f, SENHA)
        self.assertEqual(backup.ler_config()["manter"], 3)
        raw = backup._read_backup(f, SENHA)
        self.assertNotIn("backup.json", raw)

    def test_listar_and_podar(self):
        (self.dest / "notas.txt").write_text("x")
        (self.dest / "cutflow-lixo.cfbak").write_text("x")
        names = ["cutflow-2026-01-0%d-120000.cfbak" % i for i in range(1, 6)]
        for n in names:
            (self.dest / n).write_bytes(b"CFBK1")
        lst = backup.listar(self.dest)
        self.assertEqual([b["arquivo"] for b in lst], names[::-1])
        self.assertEqual(lst[0]["data"], "2026-01-05T12:00:00")
        self.assertEqual(lst[0]["bytes"], 5)
        backup.podar(self.dest, 2)
        left = sorted(p.name for p in self.dest.iterdir())
        self.assertEqual(left, sorted(names[-2:] + ["notas.txt", "cutflow-lixo.cfbak"]))
        with self.assertRaises(ValueError):
            backup.podar(self.dest, 0)
        self.assertEqual(backup.listar(self.dest / "nao-existe"), [])

    def test_scrypt_fast_enough(self):
        t = time.perf_counter()
        backup._key(SENHA, b"\0" * 16)
        self.assertLess(time.perf_counter() - t, 2.0)


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.d = fresh()

    def test_defaults_and_public_view(self):
        self.assertFalse(backup.config_publica()["auto"])
        pub = backup.gravar_config({"auto": True, "intervalo_h": 6, "manter": 5,
                                    "destino": str(self.d), "senha": backup.guardar_senha(SENHA)})
        self.assertNotIn("senha", pub)
        self.assertTrue(pub["tem_senha"])
        self.assertNotIn(SENHA, json.dumps(pub))
        self.assertNotIn(SENHA, (self.d / "backup.json").read_text(encoding="utf-8"))
        self.assertEqual(backup.ler_senha(backup.ler_config()["senha"]), SENHA)

    def test_validation(self):
        bad = [
            {"auto": 1}, {"intervalo_h": 0}, {"intervalo_h": 721}, {"intervalo_h": float("nan")},
            {"intervalo_h": True}, {"manter": 0}, {"manter": 366}, {"manter": 2.5},
            {"auto": True, "destino": "", "senha": "x"}, {"auto": True, "destino": "relativa", "senha": "x"},
            {"auto": True, "destino": str(self.d), "senha": ""}, {"destino": 5}, "nada",
        ]
        for cfg in bad:
            with self.assertRaises(ValueError, msg=repr(cfg)):
                backup.gravar_config(cfg)
        self.assertFalse((self.d / "backup.json").exists())
        pub = backup.gravar_config({"manter": 7, "intervalo_h": 1.5, "extra": "ignorado"})
        self.assertEqual(pub["manter"], 7)
        self.assertNotIn("extra", pub)

    def test_hand_edited_bad_config_falls_back(self):
        (self.d / "backup.json").write_text('{"auto": true, "manter": -1}', encoding="utf-8")
        self.assertEqual(backup.ler_config(), backup.DEFAULTS)


class SenhaTests(unittest.TestCase):
    def test_round_trip(self):
        tok = backup.guardar_senha("çãé senha")
        self.assertNotIn("senha", tok)
        self.assertEqual(backup.ler_senha(tok), "çãé senha")
        with self.assertRaises(ValueError):
            backup.guardar_senha("")
        for bad in ("", "lixo", "dpapi:%%%", "dpapi:AAAA", None):
            with self.assertRaises(ValueError):
                backup.ler_senha(bad)

    def test_fallback_off_windows(self):
        from unittest import mock
        with mock.patch.object(backup.sys, "platform", "linux"):
            tok = backup.guardar_senha(SENHA)
            self.assertTrue(tok.startswith("b64:"))
            self.assertEqual(backup.ler_senha(tok), SENHA)

    @unittest.skipUnless(sys.platform == "win32", "DPAPI só no Windows")
    def test_dpapi_is_used_on_windows(self):
        tok = backup.guardar_senha(SENHA)
        self.assertTrue(tok.startswith("dpapi:"))
        with self.assertRaises(ValueError):  # a reserva sem proteção não vale no Windows
            backup.ler_senha("b64:" + __import__("base64").b64encode(SENHA.encode()).decode())


if __name__ == "__main__":
    unittest.main()

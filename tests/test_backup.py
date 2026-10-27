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


JPG = b"\xff\xd8\xff\xe0" + b"j" * 30
PNG = b"\x89PNG\r\n\x1a\n" + b"p" * 30
PDF = b"%PDF-1.7\n" + b"d" * 30
A1, A2, A3 = "a0123456789abcdef", "afedcba9876543210", "a00000000000000ff"


class AnexosBackupTests(unittest.TestCase):
    """Anexos das Demandas (data/demandas-anexos/) no .cfbak: ida e volta, nomes e tipos recusados, backup antigo."""

    def setUp(self):
        self.d = fresh()
        self.dest = Path(tempfile.mkdtemp(prefix="nest-bak-"))
        self.pasta = self.d / "demandas-anexos"
        self.pasta.mkdir()
        (self.pasta / (A1 + ".jpg")).write_bytes(JPG)
        (self.pasta / (A2 + ".png")).write_bytes(PNG)
        (self.pasta / (A3 + ".pdf")).write_bytes(PDF)
        (self.d / "demandas.json").write_text('{"v": 1, "rev": 3}', encoding="utf-8")

    def anexos(self):
        return {p.name: p.read_bytes() for p in self.pasta.iterdir()} if self.pasta.exists() else {}

    def snap(self):
        return {p.relative_to(self.d).as_posix(): p.read_bytes() for p in self.d.rglob("*") if p.is_file()}

    def assertRejected(self, f):
        before = self.snap()
        with self.assertRaises(ValueError):
            backup.restaurar(f, SENHA)
        self.assertEqual(self.snap(), before)
        self.assertFalse((self.d / "backups").exists())

    def test_ida_e_volta(self):
        (self.pasta / "lixo.txt").write_bytes(b"fora do padrao")   # só nomes fechados entram
        (self.pasta / (A1 + ".exe")).write_bytes(JPG)
        (self.pasta / ("a" * 17 + ".jpg")).mkdir()
        f = backup.criar(self.dest, SENHA)
        raw = backup._read_backup(f, SENHA)
        self.assertEqual({k for k in raw if k.startswith("demandas-anexos/")},
                         {"demandas-anexos/%s.jpg" % A1, "demandas-anexos/%s.pdf" % A3, "demandas-anexos/%s.png" % A2})
        self.assertEqual(raw["demandas-anexos/%s.png" % A2], PNG)
        self.assertEqual(raw["demandas.json"], '{"v": 1, "rev": 3}')
        # depois do backup: um anexo some, outro chega
        (self.pasta / (A1 + ".jpg")).unlink()
        (self.pasta / "a1111111111111111.jpg").write_bytes(JPG)
        antes = backup.restaurar(f, SENHA)
        self.assertEqual(self.anexos(), {A1 + ".jpg": JPG, A2 + ".png": PNG, A3 + ".pdf": PDF})
        # o conjunto anterior inteiro (inclusive o que não é anexo) foi guardado em `antes`
        guardado = {p.name for p in (antes / "demandas-anexos").iterdir()}
        self.assertEqual(guardado, {"a1111111111111111.jpg", A2 + ".png", A3 + ".pdf", "lixo.txt", A1 + ".exe",
                                    "a" * 17 + ".jpg"})

    def test_sem_anexos_cria_backup_sem_a_pasta(self):
        for p in self.pasta.iterdir():
            p.unlink()
        self.pasta.rmdir()
        f = backup.criar(self.dest, SENHA)
        self.assertFalse(any("/" in k for k in backup._read_backup(f, SENHA)))
        backup.restaurar(f, SENHA)
        self.assertFalse(self.pasta.exists())

    def test_backup_antigo_sem_a_pasta_restaura(self):
        f = self.dest / "antigo.cfbak"
        f.write_bytes(evil({"store.json": "{}", "demandas.json": '{"v": 1, "rev": 9}'}))
        antes = backup.restaurar(f, SENHA)
        self.assertEqual(json.loads((self.d / "demandas.json").read_text(encoding="utf-8"))["rev"], 9)
        self.assertFalse(self.pasta.exists())   # o conjunto de anexos acompanha o backup: nenhum
        self.assertEqual({p.name for p in (antes / "demandas-anexos").iterdir()},
                         {A1 + ".jpg", A2 + ".png", A3 + ".pdf"})

    def test_nome_malicioso_recusado(self):
        ruins = ["demandas-anexos/../x.jpg", "demandas-anexos/sub/%s.jpg" % A1, "demandas-anexos/%s.exe" % A1,
                 "demandas-anexos/A0123456789ABCDEF.jpg", "demandas-anexos/%s.JPG" % A1, "demandas-anexos/x.jpg",
                 "demandas-anexos/%s.jpg\n" % A1, "demandas-anexos/", "demandas-anexos/%s" % A1,
                 "outra/%s.jpg" % A1, "%s.jpg" % A1, "/demandas-anexos/%s.jpg" % A1,
                 "demandas-anexos/%s.jpg.json" % A1, "demandas-anexos/a0123456789abcde.jpg"]
        for name in ruins:
            f = self.dest / "evil.cfbak"
            f.write_bytes(evil({"store.json": "{}", name: JPG}))
            self.assertRejected(f)
        self.assertFalse((self.d / "x.jpg").exists())
        self.assertFalse((self.d.parent / "x.jpg").exists())

    def test_tipo_falso_recusado(self):
        for ext, data in (("jpg", PNG), ("png", JPG), ("pdf", b"<html>%PDF-"), ("jpg", b""), ("png", b"\x89PNG"),
                          ("jpg", b"MZ\x90\x00")):
            f = self.dest / "falso.cfbak"
            f.write_bytes(evil({"store.json": "{}", "demandas-anexos/%s.%s" % (A1, ext): data}))
            self.assertRejected(f)

    def test_anexo_repetido_recusado(self):
        import warnings
        buf = io.BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with zipfile.ZipFile(buf, "w") as zf:
                zf.writestr("store.json", "{}")
                zf.writestr("demandas-anexos/%s.jpg" % A1, JPG)
                zf.writestr("demandas-anexos/%s.jpg" % A1, JPG)
        f = self.dest / "dup.cfbak"
        f.write_bytes(backup._encrypt(buf.getvalue(), SENHA))
        self.assertRejected(f)

    def test_anexos_contam_no_teto(self):
        f = self.dest / "big.cfbak"
        f.write_bytes(evil({"store.json": "{}", "demandas-anexos/%s.jpg" % A1: JPG + b"\0" * 2000}))
        old = backup.MAX_BYTES
        backup.MAX_BYTES = 1000
        try:
            self.assertRejected(f)
            with self.assertRaises(ValueError):   # criar também conta os anexos
                (self.pasta / (A1 + ".jpg")).write_bytes(JPG + b"\0" * 2000)
                backup.criar(self.dest, SENHA)
        finally:
            backup.MAX_BYTES = old

    def test_falha_no_meio_devolve_anexos(self):
        f = backup.criar(self.dest, SENHA)
        (self.pasta / "a2222222222222222.png").write_bytes(PNG)
        before = self.snap()
        real, calls = store._write_file, []

        def boom(path, data):
            calls.append(path)
            if len(calls) == 2:
                raise OSError("disco cheio")
            real(path, data)

        store._write_file = boom
        try:
            with self.assertRaises(OSError):
                backup.restaurar(f, SENHA)
        finally:
            store._write_file = real
        after = self.snap()
        self.assertEqual({k: v for k, v in after.items() if not k.startswith("backups/")}, before)

    def test_pasta_presa_nao_muda_nada(self):
        f = backup.criar(self.dest, SENHA)
        (self.pasta / "a2222222222222222.png").write_bytes(PNG)
        before = self.snap()
        real = store._replace

        def preso(src, dst, temporario=False):
            if Path(src).name == "demandas-anexos":
                raise PermissionError("em uso")
            real(src, dst, temporario)

        store._replace = preso
        try:
            with self.assertRaises(PermissionError):
                backup.restaurar(f, SENHA)
        finally:
            store._replace = real
        after = self.snap()
        self.assertEqual({k: v for k, v in after.items() if not k.startswith("backups/")}, before)


class LimitesTests(unittest.TestCase):
    """Limites e mensagens de criar/_read_backup/restaurar (sobreviventes da mutação)."""

    def setUp(self):
        self.d = fresh()
        self.dest = Path(tempfile.mkdtemp(prefix="nest-bak-"))
        (self.d / "store.json").write_text("{}", encoding="utf-8")
        self.old = (backup.MAX_BYTES, backup.MAX_ENTRIES)

    def tearDown(self):
        backup.MAX_BYTES, backup.MAX_ENTRIES = self.old

    def erro(self, f):
        with self.assertRaises(ValueError) as cm:
            backup._read_backup(f, SENHA)
        return str(cm.exception)

    def test_criar_teto_exato_e_mensagem(self):
        (self.d / "h.jsonl").write_bytes(b"x" * (3 * 2**20))
        backup.MAX_BYTES = 3 * 2**20 + 2   # store.json "{}" + h.jsonl = exatamente o teto
        backup.criar(self.dest / "a" / "b", SENHA)   # pasta de destino aninhada é criada
        backup.MAX_BYTES -= 1
        with self.assertRaises(ValueError) as cm:
            backup.criar(self.dest, SENHA)
        self.assertEqual(str(cm.exception), "Dados grandes demais para um backup (mais de 3 MB).")

    def test_tamanho_do_arquivo(self):
        f = backup.criar(self.dest, SENHA)
        backup.MAX_BYTES = f.stat().st_size - backup.HEADER_LEN - 16
        try:   # no limite exato passa da conferência do tamanho do arquivo
            backup._read_backup(f, SENHA)
        except ValueError as exc:
            self.assertNotEqual(str(exc), "Arquivo de backup grande demais.")
        backup.MAX_BYTES -= 1
        self.assertEqual(self.erro(f), "Arquivo de backup grande demais.")

    def test_vazio(self):
        f = self.dest / "v.cfbak"
        f.write_bytes(evil({}))
        self.assertEqual(self.erro(f), "Backup vazio.")

    def test_entradas_e_soma_no_limite(self):
        from unittest import mock
        f = self.dest / "n.cfbak"
        f.write_bytes(b"x")   # o tamanho do .cfbak não entra aqui: a decifragem é trocada pelo zip pronto
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("a.json", "{}")
            zf.writestr("b.json", "[]")
        with mock.patch.object(backup, "_decrypt", return_value=buf.getvalue()):
            backup.MAX_ENTRIES, backup.MAX_BYTES = 2, 4   # exatamente nos dois tetos: aceita
            self.assertEqual(backup._read_backup(f, SENHA), {"a.json": "{}", "b.json": "[]"})
            backup.MAX_ENTRIES = 1   # só entradas passam do teto
            self.assertEqual(self.erro(f), "Backup grande demais.")
            backup.MAX_ENTRIES, backup.MAX_BYTES = 2, 3   # só a soma passa
            self.assertEqual(self.erro(f), "Backup grande demais.")

    def test_mensagens_de_nome_e_conteudo(self):
        f = self.dest / "m.cfbak"
        longo = "demandas-anexos/" + "z" * 100
        f.write_bytes(evil({longo: b"x"}))
        self.assertEqual(self.erro(f), "Backup com anexo inválido: %r" % longo[:80])
        longo = "x" * 100 + ".txt"
        f.write_bytes(evil({longo: "{}"}))
        self.assertEqual(self.erro(f), "Backup com nome de arquivo inválido: %r" % longo[:80])
        f.write_bytes(evil({"a.json": "{ruim"}))
        self.assertEqual(self.erro(f), "Backup com conteúdo inválido: JSONDecodeError")

    def test_tres_restauros_no_mesmo_segundo(self):
        from unittest import mock
        f = backup.criar(self.dest, SENHA)
        with mock.patch.object(backup.time, "strftime", lambda fmt, *a: fmt.replace("%Y-%m-%d-%H%M%S", "2026-01-01-000000")):
            nomes = [backup.restaurar(f, SENHA).name for _ in range(3)]
        self.assertEqual(nomes, ["antes-restaurar-2026-01-01-000000", "antes-restaurar-2026-01-01-000000-2",
                                 "antes-restaurar-2026-01-01-000000-3"])
        self.assertTrue(all((self.d / "backups" / n).is_dir() for n in nomes))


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

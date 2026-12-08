import io, json, os, sqlite3, sys, tempfile, time, unittest, warnings, zipfile
from contextlib import closing
from pathlib import Path
from unittest import mock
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


class AnexosInventarioBackupTests(unittest.TestCase):
    """Fotos e documentos do Inventário (data/inventario-anexos/) vão no mesmo .cfbak, junto com os das Demandas."""

    def setUp(self):
        self.d = fresh()
        self.dest = Path(tempfile.mkdtemp(prefix="nest-bak-"))
        self.inv = self.d / "inventario-anexos"
        self.dem = self.d / "demandas-anexos"
        self.inv.mkdir()
        self.dem.mkdir()
        (self.inv / (A1 + ".jpg")).write_bytes(JPG)
        (self.inv / (A2 + ".pdf")).write_bytes(PDF)
        (self.dem / (A3 + ".png")).write_bytes(PNG)
        (self.d / "inventario.json").write_text('{"rev": 3}', encoding="utf-8")

    def snap(self):
        return {p.relative_to(self.d).as_posix(): p.read_bytes() for p in self.d.rglob("*")
                if p.is_file() and not p.relative_to(self.d).as_posix().startswith("backups/")}

    def test_ida_e_volta(self):
        (self.inv / "lixo.txt").write_bytes(b"fora do padrao")
        f = backup.criar(self.dest, SENHA)
        raw = backup._read_backup(f, SENHA)
        self.assertEqual({k for k in raw if "/" in k},
                         {"inventario-anexos/%s.jpg" % A1, "inventario-anexos/%s.pdf" % A2,
                          "demandas-anexos/%s.png" % A3})
        for p in self.inv.iterdir():
            p.unlink()
        (self.inv / "a1111111111111111.jpg").write_bytes(JPG)
        antes = backup.restaurar(f, SENHA)
        self.assertEqual({p.name: p.read_bytes() for p in self.inv.iterdir()}, {A1 + ".jpg": JPG, A2 + ".pdf": PDF})
        self.assertEqual([p.name for p in self.dem.iterdir()], [A3 + ".png"])
        self.assertEqual([p.name for p in (antes / "inventario-anexos").iterdir()], ["a1111111111111111.jpg"])

    def test_backup_antigo_guarda_as_fotos_atuais(self):
        f = self.dest / "antigo.cfbak"
        f.write_bytes(evil({"store.json": "{}"}))
        antes = backup.restaurar(f, SENHA)
        self.assertFalse(self.inv.exists())
        self.assertEqual({p.name for p in (antes / "inventario-anexos").iterdir()}, {A1 + ".jpg", A2 + ".pdf"})

    def test_recusa_nome_tipo_e_tamanho(self):
        for name, data in (("inventario-anexos/../x.jpg", JPG), ("inventario-anexos/x.jpg", JPG),
                           ("inventario-anexos/sub/%s.jpg" % A1, JPG), ("inventario-anexos/%s.jpg" % A1, PNG),
                           ("inventario-anexos/%s.exe" % A1, JPG), ("outra-anexos/%s.jpg" % A1, JPG)):
            f = self.dest / "evil.cfbak"
            f.write_bytes(evil({"store.json": "{}", name: data}))
            before = self.snap()
            with self.assertRaises(ValueError, msg=name):
                backup.restaurar(f, SENHA)
            self.assertEqual(self.snap(), before, name)

    def test_conta_no_teto(self):
        (self.inv / (A1 + ".jpg")).write_bytes(JPG + b"\0" * 2000)
        old = backup.MAX_BYTES
        backup.MAX_BYTES = 1000
        try:
            with self.assertRaises(ValueError):
                backup.criar(self.dest, SENHA)
        finally:
            backup.MAX_BYTES = old

    def test_pasta_presa_devolve_a_que_ja_tinha_saido(self):
        f = backup.criar(self.dest, SENHA)
        (self.inv / "a2222222222222222.png").write_bytes(PNG)
        before = self.snap()
        real, presos = store._replace, []

        def preso(src, dst, temporario=False):
            if Path(src).name == "inventario-anexos" and not presos:
                presos.append(src)
                raise PermissionError("em uso")
            real(src, dst, temporario)

        store._replace = preso
        try:
            with self.assertRaises(PermissionError):
                backup.restaurar(f, SENHA)
        finally:
            store._replace = real
        self.assertEqual(self.snap(), before)

    def test_falha_na_ultima_escrita_devolve_as_duas_pastas(self):
        f = backup.criar(self.dest, SENHA)
        (self.inv / "a2222222222222222.png").write_bytes(PNG)
        (self.dem / "a3333333333333333.png").write_bytes(PNG)
        before = self.snap()
        real, calls = store._write_file, []

        def boom(path, data):
            calls.append(path)
            if len(calls) == 3:   # os três anexos: as duas pastas já foram recriadas
                raise OSError("disco cheio")
            real(path, data)

        store._write_file = boom
        try:
            with self.assertRaises(OSError):
                backup.restaurar(f, SENHA)
        finally:
            store._write_file = real
        self.assertEqual({p.parent.name for p in calls}, {"demandas-anexos", "inventario-anexos"})
        self.assertEqual(self.snap(), before)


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
        self.old = (backup.MAX_BYTES, backup.MAX_ENTRIES, backup.MAX_BANCO_BYTES)

    def tearDown(self):
        backup.MAX_BYTES, backup.MAX_ENTRIES, backup.MAX_BANCO_BYTES = self.old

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
        backup.MAX_BANCO_BYTES = 1000   # o arquivo pode ter os dois tetos juntos
        backup.MAX_BYTES = f.stat().st_size - backup.HEADER_LEN - 16 - backup.MAX_BANCO_BYTES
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


LADOS = ("fiscal.db", "fiscal.db-wal", "fiscal.db-shm", "fiscal.db-journal")


def banco_novo(caminho: Path, valores) -> Path:
    with closing(sqlite3.connect(caminho)) as con:
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("CREATE TABLE t(x INTEGER)")
        con.executemany("INSERT INTO t VALUES (?)", [(v,) for v in valores])
        con.commit()
    return caminho


def banco_linhas(caminho: Path) -> list:
    with closing(sqlite3.connect(caminho)) as con:
        return [r[0] for r in con.execute("SELECT x FROM t ORDER BY x")]


def banco_bytes(valores) -> bytes:
    return banco_novo(Path(tempfile.mkdtemp(prefix="nest-db-")) / "fiscal.db", valores).read_bytes()


def banco_incoerente(caminho: Path) -> Path:
    """Páginas válidas (o SQLite copia sem reclamar), mas o índice não confere com a tabela: só o integrity_check vê."""
    with closing(sqlite3.connect(caminho)) as con:
        con.execute("CREATE TABLE t(x INTEGER, y INTEGER)")
        con.executemany("INSERT INTO t VALUES (?, ?)", [(i, -i) for i in range(50)])
        con.execute("CREATE INDEX i ON t(x)")
        con.commit()
        con.execute("PRAGMA writable_schema=ON")
        con.execute("UPDATE sqlite_master SET sql='CREATE INDEX i ON t(y)' WHERE name='i'")
        con.commit()
    return caminho


class BancoFiscalBackupTests(unittest.TestCase):
    """data/fiscal.db (SQLite em WAL, módulo Fiscal) no .cfbak: cópia consistente, conferência, troca e volta atrás."""

    def setUp(self):
        self.d = fresh()
        self.dest = Path(tempfile.mkdtemp(prefix="nest-bak-"))
        self.db = self.d / "fiscal.db"
        (self.d / "store.json").write_text('{"v": 1}', encoding="utf-8")

    def snap(self):
        """Tudo em data/ menos a pasta backups/."""
        out = {p.relative_to(self.d).as_posix(): p.read_bytes() for p in self.d.rglob("*") if p.is_file()}
        return {k: v for k, v in out.items() if not k.startswith("backups/")}

    def lados(self):
        """Banco atual com os três arquivos que o acompanham (conteúdo qualquer: aqui são só arquivos a mover)."""
        for nome in LADOS:
            (self.d / nome).write_bytes(("atual " + nome).encode())

    def pacote(self, entradas) -> Path:
        f = self.dest / "p.cfbak"
        f.write_bytes(evil(entradas))
        return f

    def test_ida_e_volta_pega_o_que_so_esta_no_wal_e_nao_o_que_nao_foi_confirmado(self):
        with closing(sqlite3.connect(self.db, isolation_level=None)) as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("PRAGMA wal_autocheckpoint=0")
            con.execute("CREATE TABLE t(x INTEGER)")
            con.execute("INSERT INTO t VALUES (1), (2)")
            con.execute("BEGIN")
            con.execute("INSERT INTO t VALUES (3)")   # aberta: não pode entrar no backup
            self.assertGreater((self.d / "fiscal.db-wal").stat().st_size, 0)
            f = backup.criar(self.dest, SENHA)
            con.execute("ROLLBACK")
        raw = backup._read_backup(f, SENHA)
        self.assertEqual({k for k in raw if k.startswith("fiscal")}, {"fiscal.db"})
        self.assertTrue(raw["fiscal.db"].startswith(b"SQLite format 3\x00"))
        with closing(sqlite3.connect(self.db)) as con:
            con.execute("INSERT INTO t VALUES (4)")
            con.commit()
        antes = backup.restaurar(f, SENHA)
        self.assertEqual(self.db.read_bytes(), raw["fiscal.db"])
        self.assertEqual(banco_linhas(self.db), [1, 2])
        self.assertEqual(banco_linhas(antes / "fiscal.db"), [1, 2, 4])

    def test_sem_banco_o_backup_nao_leva_banco(self):
        f = backup.criar(self.dest, SENHA)
        self.assertEqual(set(backup._read_backup(f, SENHA)), {"store.json"})
        backup.restaurar(f, SENHA)
        self.assertFalse(self.db.exists())

    def test_banco_ainda_vazio_vai_e_volta(self):
        self.db.write_bytes(b"")
        backup.restaurar(backup.criar(self.dest, SENHA), SENHA)
        with closing(sqlite3.connect(self.db)) as con:
            self.assertEqual(con.execute("SELECT count(*) FROM sqlite_master").fetchone(), (0,))

    def sem_fiscal(self, aviso):
        """Faz um backup e confere que saiu sem o Fiscal: nome marcado, o resto dentro, o motivo avisado."""
        antes, avisos = self.snap(), []
        f = backup.criar(self.dest, SENHA, avisos)
        self.assertRegex(f.name, r"^cutflow-\d{4}-\d{2}-\d{2}-\d{6}-sem-fiscal\.cfbak$")
        self.assertEqual(avisos, [aviso])
        conteudo = backup._read_backup(f, SENHA)
        self.assertEqual(set(conteudo), {"store.json", "backup-sem-fiscal.json"})
        self.assertEqual(json.loads(conteudo["backup-sem-fiscal.json"]), {"motivo": aviso})
        self.assertEqual([(b["arquivo"], b["sem_fiscal"]) for b in backup.listar(self.dest)], [(f.name, True)])
        self.assertEqual(self.snap(), antes)   # o banco com problema fica onde está
        return f

    def test_banco_vivo_ilegivel_fica_de_fora_com_aviso(self):
        self.db.write_bytes(b"lixo" * 1000)
        self.sem_fiscal("Não foi possível copiar o banco do módulo Fiscal (fiscal.db): file is not a database."
                        " Ele ficou de fora deste backup.")

    def test_banco_vivo_incoerente_fica_de_fora_com_aviso(self):
        banco_incoerente(self.db)   # restaurar recusaria o backup inteiro se ele entrasse
        self.sem_fiscal("O banco do módulo Fiscal (fiscal.db) está danificado e ficou de fora deste backup.")

    def test_banco_de_fora_sem_pedir_o_aviso(self):
        self.db.write_bytes(b"lixo" * 1000)
        self.assertTrue(backup.criar(self.dest, SENHA).name.endswith("-sem-fiscal.cfbak"))

    def test_backup_completo_nao_tem_aviso_nem_marca(self):
        banco_novo(self.db, [1])
        avisos = []
        f = backup.criar(self.dest, SENHA, avisos)
        self.assertRegex(f.name, r"^cutflow-\d{4}-\d{2}-\d{2}-\d{6}\.cfbak$")
        self.assertEqual(avisos, [])
        self.assertEqual(set(backup._read_backup(f, SENHA)), {"store.json", "fiscal.db"})
        self.assertEqual([b["sem_fiscal"] for b in backup.listar(self.dest)], [False])

    def test_marca_solta_em_data_nao_entra_no_backup(self):
        (self.d / "backup-sem-fiscal.json").write_text("{}", encoding="utf-8")
        banco_novo(self.db, [1])
        f = backup.criar(self.dest, SENHA)
        self.assertEqual(set(backup._read_backup(f, SENHA)), {"store.json", "fiscal.db"})

    def test_restaurar_sem_fiscal_nao_toca_no_banco_atual(self):
        self.db.write_bytes(b"lixo" * 1000)
        f = backup.criar(self.dest, SENHA)
        self.lados()   # o banco de agora, com os arquivos que o acompanham
        (self.d / "store.json").write_text('{"v": 2}', encoding="utf-8")
        antes = backup.restaurar(f, SENHA)
        for nome in LADOS:
            self.assertEqual((self.d / nome).read_bytes(), ("atual " + nome).encode(), nome)
            self.assertFalse((antes / nome).exists(), nome)
        self.assertEqual((self.d / "store.json").read_text(encoding="utf-8"), '{"v": 1}')
        self.assertEqual((antes / "store.json").read_text(encoding="utf-8"), '{"v": 2}')
        self.assertFalse((self.d / "backup-sem-fiscal.json").exists())

    def test_falha_ao_restaurar_sem_fiscal_mantem_o_banco_atual(self):
        self.lados()
        antes = self.snap()
        f = self.pacote({"backup-sem-fiscal.json": "{}", "store.json": "{}"})
        with mock.patch.object(store, "atomic_write", side_effect=OSError("disco cheio")):
            with self.assertRaises(OSError):
                backup.restaurar(f, SENHA)
        self.assertEqual(self.snap(), antes)

    def test_marca_junto_do_banco_vale_o_banco(self):
        self.lados()
        dados = banco_bytes([5])
        antes = backup.restaurar(self.pacote({"backup-sem-fiscal.json": "{}", "store.json": "{}", "fiscal.db": dados}), SENHA)
        self.assertEqual(self.db.read_bytes(), dados)
        self.assertEqual((antes / "fiscal.db").read_bytes(), b"atual fiscal.db")
        self.assertFalse((self.d / "backup-sem-fiscal.json").exists())

    def test_poda_guarda_o_ultimo_backup_com_o_fiscal(self):
        def nomes(*dias_marcas):
            out = ["cutflow-2026-01-0%d-120000%s.cfbak" % (dia, "-sem-fiscal" if sem else "") for dia, sem in dias_marcas]
            for n in out:
                (self.dest / n).write_bytes(b"CFBK1")
            return out

        c1, c2, s3, s4, s5 = nomes((1, False), (2, False), (3, True), (4, True), (5, True))
        self.assertEqual(sorted(backup.podar(self.dest, 2)), [c1, s3])
        self.assertEqual([b["arquivo"] for b in backup.listar(self.dest)], [s5, s4, c2])
        self.assertEqual(backup.podar(self.dest, 1), [s4])
        self.assertEqual([b["arquivo"] for b in backup.listar(self.dest)], [s5, c2])
        c6, = nomes((6, False))   # voltou a sair completo: a poda normal volta a valer
        self.assertEqual(sorted(backup.podar(self.dest, 1)), [c2, s5])
        self.assertEqual([b["arquivo"] for b in backup.listar(self.dest)], [c6])

    def test_poda_sem_nenhum_completo_segue_o_limite(self):
        todos = ["cutflow-2026-01-0%d-120000-sem-fiscal.cfbak" % i for i in (1, 2, 3)]
        for n in todos:
            (self.dest / n).write_bytes(b"CFBK1")
        self.assertEqual(backup.podar(self.dest, 2), [todos[0]])

    def test_banco_travado_desiste_no_prazo(self):
        banco_novo(self.db, [1])
        with closing(sqlite3.connect(self.db, isolation_level=None)) as con:
            con.execute("PRAGMA journal_mode=DELETE")   # fora do WAL, a trava exclusiva impede a leitura
            con.execute("BEGIN EXCLUSIVE")
            with mock.patch.object(backup, "PRAZO_BANCO", 0.2), mock.patch.object(backup, "ESPERA_BANCO", 0):
                inicio = time.monotonic()
                with self.assertRaises(ValueError) as cm:
                    backup.criar(self.dest, SENHA)
            self.assertGreaterEqual(time.monotonic() - inicio, 0.2)   # espera o prazo antes de desistir
            self.assertLess(time.monotonic() - inicio, 10)
        self.assertEqual(str(cm.exception), "O banco do módulo Fiscal está ocupado; tente o backup de novo.")
        self.assertEqual(list(self.dest.iterdir()), [])

    def test_prazo_nao_derruba_copia_que_terminou(self):
        banco_novo(self.db, [7])
        with mock.patch.object(backup, "PRAZO_BANCO", -1):
            f = backup.criar(self.dest, SENHA)
        self.assertIn("fiscal.db", backup._read_backup(f, SENHA))

    def test_banco_invalido_no_backup_recusado_sem_mudar_nada(self):
        bom = banco_bytes(range(2000))
        ruim = banco_incoerente(Path(tempfile.mkdtemp(prefix="nest-db-")) / "fiscal.db").read_bytes()
        casos = {"vazio": b"", "texto": b"lixo" * 100, "so o cabecalho": b"SQLite format 3\x00" + b"\xff" * 200,
                 "cortado": bom[:len(bom) // 2], "indice incoerente": ruim}
        self.lados()
        antes = self.snap()
        for nome, dados in casos.items():
            with self.subTest(nome):
                f = self.pacote({"store.json": "{}", "fiscal.db": dados})
                with self.assertRaises(ValueError) as cm:
                    backup.restaurar(f, SENHA)
                self.assertEqual(str(cm.exception), "Backup com o banco do módulo Fiscal inválido.")
                self.assertEqual(self.snap(), antes)
                self.assertFalse((self.d / "backups").exists())

    def test_so_o_nome_exato_do_banco_entra(self):
        bom = banco_bytes([1])
        for nome in ("FISCAL.DB", "outro.db", "x/fiscal.db", "../fiscal.db", "fiscal.db-wal", "fiscal.db-shm", "fiscal.db\n"):
            with self.subTest(nome):
                with self.assertRaises(ValueError):
                    backup.restaurar(self.pacote({"store.json": "{}", nome: bom}), SENHA)
                self.assertFalse((self.d / "backups").exists())

    def test_banco_repetido_recusado(self):
        bom = banco_bytes([1])
        buf = io.BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            with zipfile.ZipFile(buf, "w") as zf:
                zf.writestr("fiscal.db", bom)
                zf.writestr("fiscal.db", bom)
        f = self.dest / "dup.cfbak"
        f.write_bytes(backup._encrypt(buf.getvalue(), SENHA))
        with self.assertRaises(ValueError) as cm:
            backup.restaurar(f, SENHA)
        self.assertEqual(str(cm.exception), "Backup com nome de arquivo inválido: 'fiscal.db'")

    def test_tetos_separados_do_banco_e_do_resto(self):
        banco_novo(self.db, range(2000))
        tamanho = len(backup._banco_copia())
        resto = len((self.d / "store.json").read_bytes())
        # cada um exatamente no próprio teto: a soma passa de qualquer um dos dois, e mesmo assim vale
        with mock.patch.object(backup, "MAX_BYTES", resto), mock.patch.object(backup, "MAX_BANCO_BYTES", tamanho):
            f = backup.criar(self.dest, SENHA)
            self.assertEqual(len(backup._read_backup(f, SENHA)["fiscal.db"]), tamanho)
            backup.restaurar(f, SENHA)
        self.assertEqual(banco_linhas(self.db), list(range(2000)))

    def test_banco_maior_que_o_teto_dele_fica_de_fora_com_aviso(self):
        banco_novo(self.db, range(2000))
        f = backup.criar(self.dest, SENHA)
        tamanho = len(backup._read_backup(f, SENHA)["fiscal.db"])
        f.unlink()
        with mock.patch.object(backup, "MAX_BANCO_BYTES", tamanho - 1), \
                mock.patch.object(backup, "_banco_integro") as conferir:
            self.sem_fiscal("O banco do módulo Fiscal (fiscal.db) passa de %d MB e ficou de fora deste backup."
                            % ((tamanho - 1) // 2**20))
        conferir.assert_not_called()   # recusa antes de conferir e de ler para a memória

    def test_banco_grande_demais_no_arquivo_e_recusado_ao_restaurar(self):
        banco_novo(self.db, range(2000))
        f = backup.criar(self.dest, SENHA)
        tamanho = len(backup._read_backup(f, SENHA)["fiscal.db"])
        with mock.patch.object(backup, "MAX_BANCO_BYTES", tamanho - 1), mock.patch.object(backup, "MAX_BYTES", 2**20):
            with self.assertRaises(ValueError) as cm:
                backup.restaurar(f, SENHA)
        self.assertEqual(str(cm.exception), "O banco do módulo Fiscal (fiscal.db) no backup passa de %d MB."
                         % ((tamanho - 1) // 2**20))
        self.assertFalse((self.d / "backups").exists())

    def test_mensagens_dos_tetos_do_banco_em_mb(self):
        banco_novo(self.db, [1])
        with closing(sqlite3.connect(self.db)) as con:
            con.execute("CREATE TABLE g(b BLOB)")
            con.execute("INSERT INTO g VALUES (zeroblob(?))", (3 * 2**20 + 1,))
            con.commit()
        f = backup.criar(self.dest, SENHA)
        with mock.patch.object(backup, "MAX_BANCO_BYTES", 3 * 2**20):
            avisos = []
            backup.criar(Path(tempfile.mkdtemp(prefix="nest-bak-")), SENHA, avisos)
            self.assertIn("passa de 3 MB e ficou de fora", avisos[0])
            with self.assertRaises(ValueError) as cm:
                backup.restaurar(f, SENHA)
            self.assertEqual(str(cm.exception), "O banco do módulo Fiscal (fiscal.db) no backup passa de 3 MB.")

    def test_o_resto_nao_usa_o_teto_do_banco(self):
        banco_novo(self.db, [1])
        (self.d / "h.jsonl").write_bytes(b"x" * 5000)
        with mock.patch.object(backup, "MAX_BYTES", 5000):
            with self.assertRaises(ValueError) as cm:
                backup.criar(self.dest, SENHA)
        self.assertEqual(str(cm.exception), "Dados grandes demais para um backup (mais de 0 MB).")

    def test_tetos_reais_cabem_na_cifra(self):
        self.assertEqual((backup.MAX_BYTES, backup.MAX_BANCO_BYTES), (512 * 2**20, 1024 * 2**20))
        # o AES-GCM cifra no máximo 2**31 - 1 bytes de uma vez
        self.assertLess((backup.MAX_BYTES + backup.MAX_BANCO_BYTES) * 1.01, 2**31 - 1)

    def test_backup_sem_banco_guarda_o_atual_com_os_arquivos_dele(self):
        self.lados()
        antes = backup.restaurar(self.pacote({"store.json": "{}"}), SENHA)
        for nome in LADOS:
            self.assertFalse((self.d / nome).exists(), nome)
            self.assertEqual((antes / nome).read_bytes(), ("atual " + nome).encode())

    def test_banco_restaurado_nao_herda_wal_do_anterior(self):
        self.lados()
        dados = banco_bytes([5])
        antes = backup.restaurar(self.pacote({"store.json": "{}", "fiscal.db": dados}), SENHA)
        self.assertEqual(self.db.read_bytes(), dados)
        for nome in LADOS[1:]:
            self.assertFalse((self.d / nome).exists(), nome)
            self.assertTrue((antes / nome).exists(), nome)
        self.assertFalse((self.d / "demandas-anexos").exists())   # o banco não cria a pasta de anexos
        self.assertEqual(banco_linhas(self.db), [5])

    def preso(self, *nomes, pasta=None):
        """store._replace que recusa mover os nomes dados quando saem de `pasta` (padrão: data/)."""
        real = store._replace

        def troca(src, dst, temporario=False):
            origem = Path(src)
            dentro = origem.parent == self.d if pasta is None else origem.parent.name.startswith(pasta)
            if origem.name in nomes and dentro:
                raise PermissionError("em uso")
            real(src, dst, temporario)

        return mock.patch.object(store, "_replace", troca)

    def com_tudo(self):
        """Um backup e, depois dele, um estado atual diferente com banco, anexo e dois .json."""
        banco_novo(self.db, [1])
        f = backup.criar(self.dest, SENHA)
        self.lados()
        (self.d / "demandas-anexos").mkdir()
        (self.d / "demandas-anexos" / (A1 + ".jpg")).write_bytes(JPG)
        store.atomic_write(self.d / "store.json", '{"v": 2}')   # cria o .bak
        (self.d / "outro.json").write_text("{}", encoding="utf-8")
        return f

    def test_arquivo_preso_na_saida_nao_muda_nada(self):
        f = self.com_tudo()
        antes = self.snap()
        for nome in LADOS + ("demandas-anexos", "store.json", "outro.json"):
            with self.subTest(nome), self.preso(nome):
                with self.assertRaises(PermissionError):
                    backup.restaurar(f, SENHA)
                self.assertEqual(self.snap(), antes)

    @unittest.skipUnless(sys.platform == "win32", "só o Windows impede mover arquivo aberto")
    def test_banco_aberto_de_verdade_nao_muda_nada(self):
        banco_novo(self.db, [1])
        f = backup.criar(self.dest, SENHA)
        store.atomic_write(self.d / "store.json", '{"v": 2}')
        with closing(sqlite3.connect(self.db)) as con:
            con.execute("INSERT INTO t VALUES (2)")
            con.commit()
            with self.assertRaises(PermissionError):
                backup.restaurar(f, SENHA)
            self.assertEqual([r[0] for r in con.execute("SELECT x FROM t ORDER BY x")], [1, 2])
        self.assertEqual((self.d / "store.json").read_text(encoding="utf-8"), '{"v": 2}')
        self.assertEqual(banco_linhas(self.db), [1, 2])

    def test_falha_depois_de_gravar_o_banco_devolve_o_atual(self):
        self.lados()
        antes = self.snap()
        f = self.pacote({"fiscal.db": banco_bytes([9]), "store.json": "{}"})   # o banco é gravado antes do .json
        with mock.patch.object(store, "atomic_write", side_effect=OSError("disco cheio")):
            with self.assertRaises(OSError):
                backup.restaurar(f, SENHA)
        self.assertEqual(self.snap(), antes)

    def test_falha_ao_gravar_o_banco_devolve_tudo(self):
        f = self.com_tudo()
        antes = self.snap()
        real = store._write_file

        def cheio(path, data):
            if path.name == "fiscal.db":
                raise OSError("disco cheio")
            real(path, data)

        with mock.patch.object(store, "_write_file", cheio):
            with self.assertRaises(OSError):
                backup.restaurar(f, SENHA)
        self.assertEqual(self.snap(), antes)

    def test_falha_sem_banco_atual_remove_o_que_entrou(self):
        antes = self.snap()
        f = self.pacote({"fiscal.db": banco_bytes([9]), "store.json": "{}"})
        with mock.patch.object(store, "atomic_write", side_effect=OSError("disco cheio")):
            with self.assertRaises(OSError):
                backup.restaurar(f, SENHA)
        self.assertEqual(self.snap(), antes)

    def test_banco_preso_na_volta_fica_junto_em_antes_e_o_resto_volta(self):
        # na volta atrás o banco novo está aberto (não sai nem é substituído): o -wal antigo não pode ficar ao lado dele
        self.lados()
        novo = banco_bytes([9])
        f = self.pacote({"fiscal.db": novo, "store.json": "{}"})
        real = Path.unlink

        def sem_apagar(caminho, *a, **k):
            if caminho == self.db:
                raise PermissionError("em uso")
            return real(caminho, *a, **k)

        with mock.patch.object(store, "atomic_write", side_effect=OSError("disco cheio")), \
                mock.patch.object(Path, "unlink", sem_apagar), self.preso("fiscal.db", pasta="antes-restaurar-"):
            with self.assertRaises(OSError) as cm:
                backup.restaurar(f, SENHA)
        self.assertEqual(str(cm.exception), "disco cheio")   # o erro que chega é o da falha original
        self.assertEqual((self.d / "store.json").read_text(encoding="utf-8"), '{"v": 1}')
        self.assertEqual(self.db.read_bytes(), novo)
        (antes,) = (self.d / "backups").iterdir()
        for nome in LADOS:
            self.assertEqual((antes / nome).read_bytes(), ("atual " + nome).encode())
        for nome in LADOS[1:]:
            self.assertFalse((self.d / nome).exists(), nome)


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

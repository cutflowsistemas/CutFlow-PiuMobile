"""CDR (CorelDRAW): o servidor pede ao Corel instalado, via dwgconv cdr-to-dxf, um DXF em mm.

Sem Corel e dwgconv (CI), roda só a parte com o conversor simulado; o teste real usa tests/fixtures/amostra.cdr
(placa 300x200 em 10,10 com furo de raio 20 em 110,60; peça com uma curva Bézier; grupo de dois quadrados 50x50;
PowerClip 100x100 com um quadrado 40x40 dentro; um texto).
"""
import http.client, os, shutil, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path
from unittest import mock
sys.path.insert(0, os.environ.get("NEST_SRC") or str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("NEST_DATA", tempfile.mkdtemp(prefix="nest-cdr-"))
import server
from http.server import ThreadingHTTPServer

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "amostra.cdr"
DXF = "0\nSECTION\n2\nENTITIES\n0\nLWPOLYLINE\n8\nCORTE\n90\n2\n70\n1\n10\n0\n20\n0\n10\n5\n20\n0\n0\nENDSEC\n0\nEOF\n"


def fake_conv(dxf=DXF):
    """_dwgconv simulado: grava o DXF no destino, como o conversor faria."""
    seen = []
    def run(cmd, src, dst, *extra, timeout=120):
        seen.append((cmd, src.read_bytes(), timeout, src.parent))
        dst.write_text(dxf, encoding="utf-8")
    return run, seen


def entities(dxf: str):
    """[(tipo, {código: [valores]})] da seção ENTITIES."""
    lines = dxf.replace("\r\n", "\n").split("\n")
    pairs = [(lines[i].strip(), lines[i + 1].strip()) for i in range(0, len(lines) - 1, 2)]
    start = next(k for k, p in enumerate(pairs) if p == ("2", "ENTITIES"))
    out = []
    for code, val in pairs[start + 1:]:
        if code == "0":
            if val == "ENDSEC":
                break
            out.append((val, {}))
        elif out:
            out[-1][1].setdefault(code, []).append(val)
    return out


class CdrConverterTests(unittest.TestCase):
    def test_sem_conversor(self):
        with mock.patch.object(server, "find_dwgconv", return_value=None):
            with self.assertRaises(RuntimeError) as ctx:
                server.cdr_to_dxf(b"x")
        self.assertEqual(str(ctx.exception), "Leitura de CDR indisponível: falta o conversor do programa (dwgconv). "
                                             "Salve como DXF no CorelDRAW.")

    def test_converte_e_limpa_a_pasta(self):
        run, seen = fake_conv()
        with mock.patch.object(server, "find_dwgconv", return_value="dwgconv.exe"), mock.patch.object(server, "_dwgconv", run):
            self.assertEqual(server.cdr_to_dxf(b"CDR-BYTES"), DXF)
        (cmd, data, timeout, work), = seen
        self.assertEqual((cmd, data, timeout), ("cdr-to-dxf", b"CDR-BYTES", 180))
        self.assertFalse(work.exists())                                  # pasta temporária apagada
        self.assertTrue(work.name.startswith("nest-cdr-"), work.name)

    def test_dxf_com_bytes_invalidos_nao_quebra(self):
        def run(cmd, src, dst, *extra, timeout=120):
            dst.write_bytes(b"0\nTEXT\n1\nPE\xc7A\n")              # cp1252, não UTF-8
        with mock.patch.object(server, "find_dwgconv", return_value="dwgconv.exe"), mock.patch.object(server, "_dwgconv", run):
            self.assertEqual(server.cdr_to_dxf(b"x"), "0\nTEXT\n1\nPE�A\n")

    def test_pasta_ja_apagada_mantem_a_mensagem(self):
        def gone(cmd, src, dst, *extra, timeout=120):
            shutil.rmtree(src.parent)
            raise RuntimeError("sumiu")
        with mock.patch.object(server, "find_dwgconv", return_value="dwgconv.exe"), mock.patch.object(server, "_dwgconv", gone):
            with self.assertRaises(RuntimeError) as ctx:
                server.cdr_to_dxf(b"x")
        self.assertTrue(str(ctx.exception).startswith("Não foi possível ler este CDR (sumiu)."))

    def test_falha_do_corel_vira_mensagem(self):
        def broken(*a, **k):
            raise RuntimeError("COMException: Falha ao abrir documento")
        with mock.patch.object(server, "find_dwgconv", return_value="dwgconv.exe"), mock.patch.object(server, "_dwgconv", broken):
            with self.assertRaises(RuntimeError) as ctx:
                server.cdr_to_dxf(b"x")
        self.assertEqual(str(ctx.exception), "Não foi possível ler este CDR (COMException: Falha ao abrir documento). "
                                             "A leitura usa o CorelDRAW instalado neste computador; "
                                             "sem ele, salve como DXF no CorelDRAW.")
        self.assertFalse(server.CDR_LOCK.locked())                       # erro não prende a fila

    def test_corel_travado(self):
        def hang(*a, **k):
            raise subprocess.TimeoutExpired("dwgconv", 180)
        with mock.patch.object(server, "find_dwgconv", return_value="dwgconv.exe"), mock.patch.object(server, "_dwgconv", hang):
            with self.assertRaises(RuntimeError) as ctx:
                server.cdr_to_dxf(b"x")
        self.assertEqual(str(ctx.exception), "O CorelDRAW não respondeu a tempo. Veja se ele abriu alguma janela de aviso, "
                                             "ou salve como DXF.")
        self.assertFalse(server.CDR_LOCK.locked())

    def test_um_arquivo_por_vez_no_corel(self):
        live, peak = [0], [0]
        def slow(cmd, src, dst, *extra, timeout=120):
            live[0] += 1
            peak[0] = max(peak[0], live[0])
            time.sleep(0.05)
            live[0] -= 1
            dst.write_text(DXF, encoding="utf-8")
        with mock.patch.object(server, "find_dwgconv", return_value="dwgconv.exe"), mock.patch.object(server, "_dwgconv", slow):
            ts = [threading.Thread(target=server.cdr_to_dxf, args=(b"x",)) for _ in range(4)]
            for t in ts:
                t.start()
            for t in ts:
                t.join()
        self.assertEqual(peak[0], 1)

    def test_dwgconv_repassa_o_prazo(self):
        done = subprocess.CompletedProcess([], 0, b"", b"")
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(server, "find_dwgconv", return_value="dwgconv.exe"), \
                mock.patch.object(server.subprocess, "run", return_value=done) as run:
            dst = Path(tmp) / "o.dxf"
            dst.write_text("x")
            server._dwgconv("cdr-to-dxf", Path(tmp) / "i.cdr", dst, timeout=180)
            server._dwgconv("to-dxf", Path(tmp) / "i.dwg", dst)
        self.assertEqual([c.kwargs["timeout"] for c in run.call_args_list], [180, 120])
        self.assertTrue(all(c.kwargs["capture_output"] is True for c in run.call_args_list))

    def _dwgconv_com(self, code, stderr, grava=True):
        done = subprocess.CompletedProcess([], code, b"", stderr)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(server, "find_dwgconv", return_value="dwgconv.exe"),                 mock.patch.object(server.subprocess, "run", return_value=done):
            dst = Path(tmp) / "o.dxf"
            if grava:
                dst.write_text("x")
            with self.assertRaises(RuntimeError) as ctx:
                server._dwgconv("to-dxf", Path(tmp) / "i.dwg", dst)
        return str(ctx.exception)

    def test_dwgconv_erros(self):
        self.assertEqual(self._dwgconv_com(2, b"  COMException: falhou \r\n"), "COMException: falhou")   # código != 0
        self.assertEqual(self._dwgconv_com(0, b"", grava=False), "falha no conversor DWG")        # ok mas sem saída
        self.assertEqual(self._dwgconv_com(2, None), "falha no conversor DWG")
        self.assertEqual(self._dwgconv_com(2, b"erro \xff"), "erro �")                         # stderr não UTF-8
        with mock.patch.object(server, "find_dwgconv", return_value=None):
            with self.assertRaises(RuntimeError) as ctx:
                server._dwgconv("to-dxf", Path("i.dwg"), Path("o.dxf"))
        self.assertEqual(str(ctx.exception), "conversor DWG não encontrado")

    def test_corel_installed(self):
        fake = mock.MagicMock()
        fake.HKEY_CLASSES_ROOT = "HKCR"
        with mock.patch.dict(sys.modules, {"winreg": fake}):
            self.assertTrue(server.corel_installed())
            fake.OpenKey.assert_called_once_with("HKCR", "CorelDRAW.Application")
            fake.OpenKey.side_effect = OSError
            self.assertFalse(server.corel_installed())
        with mock.patch.dict(sys.modules, {"winreg": None}):            # fora do Windows
            self.assertFalse(server.corel_installed())


class CdrRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def post(self, body):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            c.request("POST", "/api/cdr", body, {"Content-Type": "application/octet-stream", "X-Filename": "Placa_6mm.cdr"})
            r = c.getresponse()
            return r.status, r.getheader("Content-Type"), r.read().decode("utf-8")
        finally:
            c.close()

    def test_rota_devolve_dxf(self):
        run, seen = fake_conv()
        with mock.patch.object(server, "find_dwgconv", return_value="dwgconv.exe"), mock.patch.object(server, "_dwgconv", run):
            st, ctype, text = self.post(b"CDR")
        self.assertEqual((st, text), (200, DXF))
        self.assertTrue(ctype.startswith("text/plain"))
        self.assertEqual(seen[0][1], b"CDR")

    def test_rota_erro_400_com_mensagem(self):
        with mock.patch.object(server, "find_dwgconv", return_value=None):
            st, _, text = self.post(b"CDR")
        self.assertEqual(st, 400)
        self.assertIn("Leitura de CDR indisponível", text)


@unittest.skipUnless(server.find_dwgconv() and server.corel_installed() and FIXTURE.is_file()
                     and not os.environ.get("NEST_SEM_COREL"),
                     "precisa do CorelDRAW instalado e do dwgconv compilado (NEST_SEM_COREL=1 pula, como na mutação)")
class CdrRealTests(unittest.TestCase):
    """Conversão de verdade pelo CorelDRAW."""

    @classmethod
    def setUpClass(cls):
        cls.dxf = server.cdr_to_dxf(FIXTURE.read_bytes())
        cls.ents = entities(cls.dxf)

    def closed_boxes(self):
        boxes = []
        for kind, g in self.ents:
            if kind == "LWPOLYLINE" and g.get("70") == ["1"]:
                xs, ys = [float(v) for v in g["10"]], [float(v) for v in g["20"]]
                boxes.append((min(xs), min(ys), max(xs), max(ys)))
        return sorted(boxes)

    def test_retangulos_em_mm(self):
        self.assertEqual(self.closed_boxes(), [(0, 300, 50, 350), (10, 10, 310, 210), (100, 300, 150, 350),
                                               (600, 10, 700, 110), (620, 30, 660, 70)])

    def test_curvas_viram_spline_cubica(self):
        splines = [g for kind, g in self.ents if kind == "SPLINE"]
        self.assertEqual(len(splines), 5)                                # furo (4 quartos) + curva da peça
        for g in splines:
            self.assertEqual((g["71"], len(g["10"]), g["40"]), (["3"], 4, ["0"] * 4 + ["1"] * 4))
        furo = [(float(x), float(y)) for g in splines for x, y in zip(g["10"], g["20"])]
        perto = [p for p in furo if abs(((p[0] - 110) ** 2 + (p[1] - 60) ** 2) ** .5 - 20) < 1e-3]
        self.assertGreaterEqual(len(perto), 8)                           # pontas dos 4 quartos no raio 20
        self.assertIn((560.0, 30.0), furo)                               # controle da curva da peça

    def test_texto_e_unidade(self):
        self.assertEqual([k for k, _ in self.ents].count("TEXT"), 1)     # não vira peça; orienta a separação
        (texto,) = [g for k, g in self.ents if k == "TEXT"]
        self.assertEqual(texto["1"], ["LOTE 1"])                          # o texto de verdade, não "texto"
        self.assertAlmostEqual(float(texto["10"][0]), 10.6, delta=1)       # canto esquerdo da caixa do texto
        self.assertGreater(float(texto["40"][0]), 1)
        head = self.dxf.splitlines()
        i = [ln.strip() for ln in head].index("$INSUNITS")
        self.assertEqual([head[i + 1].strip(), head[i + 2].strip()], ["70", "4"])   # milímetros


if __name__ == "__main__":
    unittest.main()

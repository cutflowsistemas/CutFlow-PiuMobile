"""Leitores do sistema: o do Linux contra um /proc falso (roda em qualquer sistema), a lógica de bytes do Windows
com dados montados, e uma conferência do leitor do Windows de verdade (só no Windows).
"""

import os
import struct
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import monitoramento_coleta as base  # noqa: E402
import monitoramento_coleta_linux as linux  # noqa: E402
import monitoramento_coleta_win as win  # noqa: E402

STAT = """cpu  100 10 50 800 40 5 5 0 7 3
cpu0 60 5 30 390 20 5 0 0 0 0
cpu1 40 5 20 410 20 0 5 0 0 0
intr 12345
btime 1000
"""
MEMINFO = """MemTotal:       16000 kB
MemFree:         1000 kB
MemAvailable:    6000 kB
SwapTotal:       2000 kB
SwapFree:        1500 kB
"""
NET = """Inter-|   Receive                                                |  Transmit
 face |bytes    packets errs drop fifo frame compressed multicast|bytes    packets errs drop fifo colls carrier compressed
    lo:  999999     10    0    0    0     0          0         0   999999     10    0    0    0     0       0          0
  eth0: 1000 5 0 0 0 0 0 0 2000 6 0 0 0 0 0 0
 wlan0:3000 5 0 0 0 0 0 0 4000 6 0 0 0 0 0 0
  eth1: 7 1 0 0 0 0 0 0 7 1 0 0 0 0 0 0
docker0: 8 1 0 0 0 0 0 0 8 1 0 0 0 0 0 0
"""
DISKS = """   8       0 sda 100 0 2000 0 50 0 4000 0 2 0 0
   8       1 sda1 90 0 1800 0 40 0 3000 0 1 0 0
 259       0 nvme0n1 10 0 100 0 5 0 300 0 1 0 0
   7       0 loop0 10 0 999999 0 5 0 999999 0 9 0 0
"""


def proc_falso() -> Path:
    raiz = Path(tempfile.mkdtemp(prefix="nest-proc-"))

    def grava(caminho, texto):
        alvo = raiz / caminho
        alvo.parent.mkdir(parents=True, exist_ok=True)
        alvo.write_text(texto, encoding="utf-8")

    grava("proc/stat", STAT)
    grava("proc/meminfo", MEMINFO)
    grava("proc/net/dev", NET)
    grava("proc/diskstats", DISKS)
    grava("proc/uptime", "93600.55 100.00\n")
    for placa, estado in (("eth0", "up"), ("wlan0", "up"), ("eth1", "down")):
        grava("sys/class/net/%s/device/vendor" % placa, "x")
        grava("sys/class/net/%s/operstate" % placa, estado + "\n")
    grava("sys/class/net/eth0/speed", "1000\n")
    grava("sys/class/net/wlan0/wireless/x", "x")
    grava("sys/class/net/docker0/operstate", "up\n")   # sem device: placa virtual
    for disco in ("sda", "nvme0n1"):
        grava("sys/block/%s/device/model" % disco, "x")
    grava("sys/block/loop0/size", "1")
    return raiz


class Linux(unittest.TestCase):
    def setUp(self):
        self.raiz = proc_falso()
        self.l = linux.LeitorLinux(self.raiz)

    def test_cpu_ocioso_conta_espera_de_disco_e_ignora_convidado(self):
        self.assertEqual(self.l.cpu(), (840, 1010))
        self.assertEqual(self.l.nucleos(), [(410, 510), (430, 500)])

    def test_memoria_e_swap(self):
        self.assertEqual(self.l.memoria(), {"usada": 10000 * 1024, "total": 16000 * 1024})
        self.assertEqual(self.l.swap(), {"usada": 500 * 1024, "total": 2000 * 1024})

    def test_rede_so_placas_de_verdade_ligadas(self):
        r = self.l.rede()
        self.assertEqual(r["contadores"], {"eth0": (1000, 2000), "wlan0": (3000, 4000)})
        self.assertEqual(r["placas"], [{"tipo": "cabo", "mbps": 1000}, {"tipo": "wifi", "mbps": None}])

    def test_velocidade_desconhecida(self):
        (self.raiz / "sys/class/net/eth0/speed").write_text("-1\n", encoding="utf-8")
        self.assertIsNone(self.l.rede()["placas"][0]["mbps"])

    def test_disco_soma_so_discos_inteiros_de_verdade(self):
        self.assertEqual(self.l.disco(), {"le": 2100 * 512, "grava": 4300 * 512, "fila": 3})

    def test_sem_disco_falha_em_vez_de_zerar(self):
        (self.raiz / "proc/diskstats").write_text("", encoding="utf-8")
        self.assertRaises(OSError, self.l.disco)

    def test_ligado(self):
        self.assertEqual(self.l.ligado_ms(), 93600550)

    def test_uma_metrica_quebrada_nao_derruba_as_outras(self):
        (self.raiz / "proc/meminfo").unlink()
        r = self.l.ler_rapido()
        self.assertEqual(sorted(r), ["cpu", "disco", "ligado_ms", "memoria", "nucleos", "rede", "swap"])
        self.assertEqual((r["memoria"], r["swap"]), (None, None))
        self.assertEqual(r["cpu"], (840, 1010))


class Espaco(unittest.TestCase):
    def test_espaco_por_pasta(self):
        pasta = tempfile.mkdtemp(prefix="nest-esp-")
        r = base.Leitor().ler_espaco({"dados": pasta, "falta": os.path.join(pasta, "nao-existe")})
        self.assertEqual([e["id"] for e in r], ["dados"])
        self.assertEqual(sorted(r[0]), ["id", "livre", "nome", "total"])
        self.assertGreaterEqual(r[0]["total"], r[0]["livre"])
        self.assertNotIn(os.path.basename(pasta), r[0]["nome"])

    def test_escolhe_o_leitor_do_sistema(self):
        with unittest.mock.patch.object(base.os, "name", "posix"):
            self.assertIsInstance(base.leitor(), linux.LeitorLinux)
        with unittest.mock.patch.object(base.os, "name", "nt"), unittest.mock.patch.object(win, "LeitorWindows", lambda: "win"):
            self.assertEqual(base.leitor(), "win")


def paginacao(*arquivos) -> bytes:
    """Entradas de SystemPagefileInformation: próximo, total, em uso, pico (páginas) e o nome (16 bytes)."""
    out = b""
    for i, (total, uso) in enumerate(arquivos):
        proximo = 32 if i + 1 < len(arquivos) else 0
        out += struct.pack("<4I", proximo, total, uso, uso) + b"\0" * 16
    return out


class WindowsBytes(unittest.TestCase):
    def test_soma_os_arquivos_de_paginacao(self):
        self.assertEqual(win.ler_paginacao(paginacao((100, 10), (50, 5)), 4096),
                         {"usada": 15 * 4096, "total": 150 * 4096})
        self.assertEqual(win.ler_paginacao(paginacao((100, 10)), 4096), {"usada": 10 * 4096, "total": 100 * 4096})

    def test_sem_arquivo_de_paginacao(self):
        self.assertEqual(win.ler_paginacao(b"", 4096), {"usada": 0, "total": 0})

    def test_so_placa_fisica_ligada(self):
        self.assertTrue(win.placa_vale(flags=0b101, estado=1, tipo=6))
        self.assertTrue(win.placa_vale(flags=0b001, estado=1, tipo=71))
        self.assertFalse(win.placa_vale(flags=0b100, estado=1, tipo=6))    # virtual
        self.assertFalse(win.placa_vale(flags=0b011, estado=1, tipo=6))    # filtro sobre a placa
        self.assertFalse(win.placa_vale(flags=0b101, estado=2, tipo=6))    # desligada
        self.assertFalse(win.placa_vale(flags=0b101, estado=1, tipo=24))   # loopback

    def test_tipo_da_placa(self):
        self.assertEqual([win.tipo_placa(t) for t in (6, 71, 23)], ["cabo", "wifi", "outra"])

    def test_linha_da_tabela_de_rede_tem_o_tamanho_do_windows(self):
        import ctypes
        self.assertEqual(ctypes.sizeof(win.LinhaPlaca), 1352)


@unittest.skipUnless(os.name == "nt", "APIs do Windows")
class WindowsDeVerdade(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.l = win.LeitorWindows()

    def test_leituras_plausiveis(self):
        a = self.l.ler_rapido()
        fim = time.monotonic() + 0.3
        while time.monotonic() < fim:   # ocupa um núcleo para os contadores andarem
            pass
        b = self.l.ler_rapido()
        self.assertGreater(b["cpu"][1], a["cpu"][1])
        self.assertLessEqual(b["cpu"][0], b["cpu"][1])
        self.assertEqual(len(b["nucleos"]), min(os.cpu_count(), 64))
        self.assertTrue(all(o <= t for o, t in b["nucleos"]))
        self.assertTrue(0 < b["memoria"]["usada"] < b["memoria"]["total"])
        self.assertTrue(0 <= b["swap"]["usada"] <= b["swap"]["total"])
        self.assertGreaterEqual(b["disco"]["le"], a["disco"]["le"])
        self.assertGreater(b["disco"]["le"], 0)
        self.assertGreaterEqual(b["disco"]["fila"], 0)
        self.assertGreater(b["ligado_ms"], 1000)
        self.assertIsInstance(b["rede"]["contadores"], dict)
        for placa in b["rede"]["placas"]:
            self.assertIn(placa["tipo"], ("cabo", "wifi", "outra"))

    def test_primeira_leitura_do_disco_ja_vale_como_base(self):
        self.assertGreater(win.LeitorWindows().disco()["le"], 0)


if __name__ == "__main__":
    unittest.main()

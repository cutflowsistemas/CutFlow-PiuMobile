"""Processos, discos, energia e integridade dos arquivos. A lógica de bytes do Windows roda em qualquer sistema com
dados montados; o Linux usa um /proc falso; o Windows de verdade só no Windows.
"""

import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import monitoramento_calc as c  # noqa: E402
import monitoramento_coleta as base  # noqa: E402
import monitoramento_coleta_linux as linux  # noqa: E402
import monitoramento_coleta_win as win  # noqa: E402
import monitoramento_integridade as integ  # noqa: E402

MIB = 1024 ** 2


def bloco_processos(lista, endereco=0x10000):
    """Monta o retorno de SystemProcessInformation (x64): entradas de 256 bytes com o nome logo depois."""
    out = b""
    for i, (pid, nome, threads, usuario, nucleo, privada) in enumerate(lista):
        texto = nome.encode("utf-16-le")
        entrada = bytearray(256)
        tamanho = 256 + len(texto) + (-len(texto) % 8)
        struct.pack_into("<II", entrada, 0, tamanho if i + 1 < len(lista) else 0, threads)
        struct.pack_into("<q", entrada, 8, privada)
        struct.pack_into("<qq", entrada, 40, usuario, nucleo)
        struct.pack_into("<HH", entrada, 56, len(texto), len(texto))
        struct.pack_into("<Q", entrada, 64, endereco + len(out) + 256 if texto else 0)
        struct.pack_into("<Q", entrada, 80, pid)
        out += bytes(entrada) + texto + bytes(-len(texto) % 8)
    return out


class Bytes(unittest.TestCase):
    def test_le_cada_processo(self):
        buf = bloco_processos([(0, "", 16, 0, 999, 8192), (4764, "MsMpEng.exe", 73, 100, 50, 300 * MIB)])
        self.assertEqual(win.ler_processos(buf, 0x10000), [
            {"pid": 0, "nome": "", "threads": 16, "cpu": 999, "memoria": 8192},
            {"pid": 4764, "nome": "MsMpEng.exe", "threads": 73, "cpu": 150, "memoria": 300 * MIB}])

    def test_vazio_ou_cortado(self):
        self.assertEqual(win.ler_processos(b"", 0), [])
        buf = bloco_processos([(1, "a.exe", 1, 1, 1, 1)])
        self.assertEqual(win.ler_processos(buf[:100], 0x10000), [])
        self.assertEqual(win.ler_processos(buf, 0x999999)[0]["nome"], "")   # ponteiro fora do bloco

    def test_energia(self):
        self.assertEqual(win.energia_de(1, 128, 255, 0xFFFFFFFF),
                         {"na_tomada": True, "bateria_pct": None, "autonomia_min": None, "nobreak": False})
        self.assertEqual(win.energia_de(0, 1, 80, 1320),
                         {"na_tomada": False, "bateria_pct": 80, "autonomia_min": 22, "nobreak": True})
        self.assertEqual(win.energia_de(255, 255, 255, 0xFFFFFFFF),
                         {"na_tomada": None, "bateria_pct": None, "autonomia_min": None, "nobreak": False})

    def test_discos(self):
        um = {"nome": "SSD", "tipo": "SSD", "tamanho": 500, "estado": "Healthy", "desgaste": 4, "horas": None,
              "temperatura": 41, "erros": 0, "segredo": "x"}
        esperado = [{k: um[k] for k in um if k != "segredo"}]
        self.assertEqual(win.ler_discos(json.dumps([um])), esperado)
        self.assertEqual(win.ler_discos("﻿" + json.dumps(um)), esperado)
        torto = {"nome": 5, "tipo": None, "tamanho": "x", "estado": None, "desgaste": True, "horas": "9", "temperatura": 1.5}
        self.assertEqual(win.ler_discos(json.dumps([torto, 7])), [{"nome": "disco", "tipo": "", "tamanho": None, "estado": "",
                                                                  "desgaste": None, "horas": None, "temperatura": None, "erros": None}])
        self.assertRaises(ValueError, win.ler_discos, "erro do PowerShell")
        self.assertRaises(ValueError, win.ler_discos, "[]")


class Consulta(unittest.TestCase):
    def test_roda_sem_janela_com_limite_de_tempo(self):
        l = win.LeitorWindows.__new__(win.LeitorWindows)
        saida = subprocess.CompletedProcess([], 0, stdout=b'[{"nome":"SSD","estado":"Healthy"}]', stderr=b"")
        with unittest.mock.patch.object(win.subprocess, "run", return_value=saida) as run:
            self.assertEqual(l.discos()[0]["estado"], "Healthy")
        kw = run.call_args.kwargs
        self.assertEqual(kw["timeout"], 15)
        self.assertEqual(kw["creationflags"], win.SEM_JANELA)
        self.assertIn("-NoProfile", run.call_args.args[0])

    def test_falha_vira_erro(self):
        l = win.LeitorWindows.__new__(win.LeitorWindows)
        saida = subprocess.CompletedProcess([], 1, stdout=b"", stderr=b"acesso negado")
        with unittest.mock.patch.object(win.subprocess, "run", return_value=saida):
            self.assertRaises(OSError, l.discos)

    def test_base_sem_fonte(self):
        for nome in ("processos", "discos", "energia"):
            self.assertRaises(OSError, getattr(base.Leitor(), nome))


class Linux(unittest.TestCase):
    def test_processos(self):
        raiz = Path(tempfile.mkdtemp(prefix="nest-proc-"))
        def proc(pid, nome, u, s, threads, rss):
            d = raiz / "proc" / str(pid)
            d.mkdir(parents=True)
            campos = ["S"] + ["0"] * 10 + [str(u), str(s)] + ["0"] * 4 + [str(threads), "0", "0", "0", str(rss)] + ["0"] * 5
            (d / "stat").write_text("%d (%s) %s\n" % (pid, nome, " ".join(campos)), encoding="utf-8")
        proc(7, "python3", 200, 100, 4, 10)
        proc(8, "nome (com) parênteses", 0, 1, 1, 0)
        (raiz / "proc" / "9").mkdir()   # sumiu no meio
        (raiz / "proc" / "self").mkdir()
        l = linux.LeitorLinux(raiz, hz=100, pagina=4096)
        self.assertEqual(sorted(l.processos(), key=lambda p: p["pid"]), [
            {"pid": 7, "nome": "python3", "threads": 4, "cpu": 30_000_000, "memoria": 40960},
            {"pid": 8, "nome": "nome (com) parênteses", "threads": 1, "cpu": 100_000, "memoria": 0}])


@unittest.skipUnless(os.name == "nt", "APIs do Windows")
class WindowsDeVerdade(unittest.TestCase):
    def test_processos_inclui_este_e_o_proprio_sistema(self):
        l = win.LeitorWindows()
        lista = l.processos()
        eu = next(p for p in lista if p["pid"] == os.getpid())
        self.assertIn("python", eu["nome"].lower())
        self.assertGreater(eu["memoria"], MIB)
        self.assertGreater(eu["cpu"], 0)
        self.assertGreater(len(lista), 20)

    def test_energia_le_o_sistema(self):
        self.assertEqual(sorted(win.LeitorWindows().energia()), ["autonomia_min", "bateria_pct", "na_tomada", "nobreak"])


def proc(pid, nome, cpu, memoria=MIB, threads=1):
    return {"pid": pid, "nome": nome, "threads": threads, "cpu": cpu, "memoria": memoria}


class Resumo(unittest.TestCase):
    def ver(self, antes, agora, dt=1.0, n=4, eu=10):
        return {x["id"]: x for x in c.processos_resumo(antes, agora, dt, n, eu)}

    def test_grupos_na_ordem_e_cpu_dividida_pelos_threads(self):
        antes = [proc(0, "Idle", 0), proc(10, "python.exe", 0), proc(11, "MsMpEng.exe", 0), proc(12, "motor.exe", 0),
                 proc(13, "dwgconv.exe", 0), proc(14, "CutFlow.exe", 0), proc(15, "x.exe", 0), proc(16, "y.exe", 0)]
        agora = [proc(0, "Idle", 40_000_000), proc(10, "python.exe", 4_000_000, 5 * MIB, 18), proc(11, "MsMpEng.exe", 2_000_000),
                 proc(12, "motor.exe", 20_000_000), proc(13, "dwgconv.exe", 0), proc(14, "CutFlow.exe", 0),
                 proc(15, "x.exe", 1_000_000, 2 * MIB, 3), proc(16, "y.exe", 1_000_000, 3 * MIB, 4)]
        r = c.processos_resumo(antes, agora, 1.0, 4, 10)
        self.assertEqual([x["id"] for x in r], ["servidor", "motor", "antivirus", "dwgconv", "janela", "outros"])
        v = {x["id"]: x for x in r}
        self.assertEqual((v["servidor"]["cpu"], v["servidor"]["memoria"], v["servidor"]["threads"], v["servidor"]["exe"]),
                         (10.0, 5 * MIB, 18, "python.exe"))
        self.assertEqual((v["motor"]["cpu"], v["antivirus"]["cpu"]), (50.0, 5.0))
        self.assertEqual((v["outros"]["cpu"], v["outros"]["memoria"], v["outros"]["threads"]), (5.0, 5 * MIB, 7))

    def test_primeira_leitura_sem_cpu_e_motor_sempre_aparece(self):
        r = self.ver(None, [proc(10, "python.exe", 5)])
        self.assertEqual(list(r), ["servidor", "motor", "outros"][:2])
        self.assertIsNone(r["servidor"]["cpu"])
        self.assertEqual((r["motor"]["memoria"], r["motor"]["threads"]), (0, 0))

    def test_processo_novo_ou_contador_que_voltou_conta_zero(self):
        r = self.ver([proc(10, "python.exe", 100)], [proc(10, "python.exe", 50), proc(11, "x.exe", 9_999_999)])
        self.assertEqual((r["servidor"]["cpu"], r["outros"]["cpu"]), (0.0, 0.0))

    def test_intervalo_ruim_sem_cpu(self):
        self.assertIsNone(self.ver([proc(10, "p", 0)], [proc(10, "p", 5)], dt=11)["servidor"]["cpu"])


class Integridade(unittest.TestCase):
    def setUp(self):
        self.p = Path(tempfile.mkdtemp(prefix="nest-integ-"))

    def test_store(self):
        self.assertIsNone(integ.store_info(self.p, True))
        (self.p / "store.json").write_text('{"rev": 1}', encoding="utf-8")
        r = integ.store_info(self.p, True)
        self.assertEqual((r["bytes"], r["valido"], r["bak"]), (10, True, False))
        self.assertAlmostEqual(r["gravado"] / 1000, (self.p / "store.json").stat().st_mtime, delta=1)
        (self.p / "store.json.bak").write_text("x", encoding="utf-8")
        self.assertTrue(integ.store_info(self.p, True)["bak"])
        (self.p / "store.json").write_text("{quebrado", encoding="utf-8")
        self.assertFalse(integ.store_info(self.p, True)["valido"])
        self.assertIsNone(integ.store_info(self.p, False)["valido"])
        self.assertEqual((self.p / "store.json").read_text(encoding="utf-8"), "{quebrado")   # só olha

    def test_contagem_sem_os_backups(self):
        (self.p / "a.json").write_bytes(b"x" * 3)
        (self.p / "logs").mkdir()
        (self.p / "logs" / "server.log").write_bytes(b"x" * 5)
        (self.p / "logs" / "server.log.1").write_bytes(b"x" * 7)
        (self.p / "logs" / "outro.txt").write_bytes(b"x")
        (self.p / "backups").mkdir()
        (self.p / "backups" / "b.json").write_bytes(b"x" * 100)
        self.assertEqual(integ.contar(self.p, "backups"), (4, 16))
        self.assertEqual(integ.contar(self.p / "backups"), (1, 100))
        self.assertEqual(integ.contar(self.p / "nada"), (0, 0))
        self.assertEqual(integ.logs(self.p), {"arquivos": 2, "bytes": 12, "limite": 4})


if __name__ == "__main__":
    unittest.main()

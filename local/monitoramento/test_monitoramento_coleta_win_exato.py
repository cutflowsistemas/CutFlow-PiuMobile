"""O leitor do Windows nos limites dos bytes que ele interpreta (qualquer sistema) e, só no Windows, no que o sistema
devolve de verdade.
"""

import os
import struct
import subprocess
import sys
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import monitoramento_coleta_win as win  # noqa: E402
from test_monitoramento_coleta import paginacao  # noqa: E402
from test_monitoramento_maquina import bloco_processos  # noqa: E402

MIB = 1024 ** 2


class Paginacao(unittest.TestCase):
    def test_um_arquivo_com_exatos_dezesseis_bytes_de_cabecalho(self):
        self.assertEqual(win.ler_paginacao(struct.pack("<4I", 0, 100, 10, 10), 4096), {"usada": 10 * 4096, "total": 100 * 4096})
        self.assertEqual(win.ler_paginacao(struct.pack("<4I", 0, 100, 10, 10)[:15], 4096), {"usada": 0, "total": 0})

    def test_tres_arquivos_andam_de_entrada_em_entrada(self):
        r = win.ler_paginacao(paginacao((100, 10), (50, 5), (25, 1)), 4096)
        self.assertEqual(r, {"usada": 16 * 4096, "total": 175 * 4096})


class Processos(unittest.TestCase):
    def test_numeros(self):
        self.assertEqual(win.ENTRADA_PROCESSO, 256)
        if os.name == "nt":
            self.assertEqual(win.SEM_JANELA, subprocess.CREATE_NO_WINDOW)
        self.assertEqual(win.SEM_JANELA, getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def test_buffer_com_exatamente_uma_entrada(self):
        buf = bloco_processos([(7, "", 3, 10, 20, 4096)])
        self.assertEqual(len(buf), 256)
        self.assertEqual(win.ler_processos(buf, 0x10000), [{"pid": 7, "nome": "", "threads": 3, "cpu": 30, "memoria": 4096}])
        self.assertEqual(win.ler_processos(buf[:255], 0x10000), [])

    def test_tres_entradas_andam_de_proximo_em_proximo(self):
        buf = bloco_processos([(1, "a.exe", 1, 1, 1, 1), (2, "bb.exe", 2, 2, 2, 2), (3, "ccc.exe", 3, 3, 3, 3)])
        self.assertEqual([(p["pid"], p["nome"]) for p in win.ler_processos(buf, 0x10000)], [(1, "a.exe"), (2, "bb.exe"), (3, "ccc.exe")])

    def entrada(self, ponteiro, tamanho, proximo=0x41):
        e = bytearray(256)
        struct.pack_into("<II", e, 0, proximo, 1)
        struct.pack_into("<H", e, 56, tamanho)
        struct.pack_into("<Q", e, 64, ponteiro)
        struct.pack_into("<Q", e, 80, 9)
        return bytes(e)

    def test_nome_no_comeco_do_bloco_no_fim_e_alem_do_fim(self):
        base = 0x10000
        # o ponteiro aponta para o primeiro byte do bloco: os dois primeiros bytes de "próximo" (0x0041) são a letra A
        self.assertEqual(win.ler_processos(self.entrada(base, 2, proximo=0x41), base)[0]["nome"], "A")
        buf = self.entrada(base + 254, 2, proximo=0)   # os 2 últimos bytes do bloco
        self.assertEqual(win.ler_processos(buf, base)[0]["nome"], "\0")
        self.assertEqual(win.ler_processos(self.entrada(base + 252, 10, proximo=0), base)[0]["nome"], "")   # passaria do fim
        self.assertEqual(win.ler_processos(self.entrada(base - 8, 2, proximo=0), base)[0]["nome"], "")   # antes do bloco

    def test_nome_estragado_vira_caractere_de_troca(self):
        base = 0x10000
        e = bytearray(self.entrada(base + 100, 2, proximo=0))
        e[100:102] = b"\x00\xd8"   # metade de um par substituto
        self.assertEqual(win.ler_processos(bytes(e), base)[0]["nome"], "�")


class Energia(unittest.TestCase):
    def test_carga_de_zero_a_cem_e_desconhecida_acima(self):
        for carga, esperado in ((100, 100), (101, None), (255, None), (0, 0)):
            self.assertEqual(win.energia_de(0, 1, carga, 600)["bateria_pct"], esperado, carga)

    def test_sem_bateria_nao_ha_carga_nem_autonomia(self):
        for bateria in (128, 255):
            r = win.energia_de(1, bateria, 50, 120)
            self.assertEqual((r["bateria_pct"], r["autonomia_min"], r["nobreak"]), (None, None, False), bateria)

    def test_autonomia_em_minutos_inteiros_e_desconhecida(self):
        r = win.energia_de(0, 1, 80, 150)
        self.assertEqual((r["autonomia_min"], type(r["autonomia_min"])), (2, int))
        self.assertIsNone(win.energia_de(0, 1, 80, 0xFFFFFFFF)["autonomia_min"])
        self.assertEqual(win.energia_de(0, 1, 80, 0xFFFFFFFE)["autonomia_min"], 0xFFFFFFFE // 60)


class Discos(unittest.TestCase):
    def test_texto_cortado_em_oitenta_e_item_torto_nao_para_a_lista(self):
        texto = '[7, {"nome": "%s", "tipo": "SSD", "estado": "Healthy"}]' % ("n" * 85)
        (disco,) = win.ler_discos(texto)
        self.assertEqual(len(disco["nome"]), 80)

    def test_sem_disco_na_resposta(self):
        with self.assertRaises(ValueError) as e:
            win.ler_discos("[7]")
        self.assertEqual(str(e.exception), "nenhum disco na resposta")


@unittest.skipUnless(os.name == "nt", "APIs do Windows")
class WindowsMais(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.l = win.LeitorWindows()

    def test_as_placas_trazem_contadores_e_velocidade_inteira(self):
        rede = self.l.ler_rapido()["rede"]
        if not rede["placas"]:
            self.skipTest("este computador está sem placa de rede ligada")
        self.assertTrue(rede["contadores"])
        for entrada, saida in rede["contadores"].values():
            self.assertTrue(entrada >= 0 and saida >= 0)
        self.assertEqual(len(rede["contadores"]), len(rede["placas"]))
        for placa in rede["placas"]:
            self.assertTrue(placa["mbps"] is None or (isinstance(placa["mbps"], int) and placa["mbps"] > 0))

    def test_processos_do_sistema_trazem_o_proprio_e_a_memoria_privada(self):
        lista = self.l.processos()
        eu = next(p for p in lista if p["pid"] == os.getpid())
        self.assertTrue(eu["threads"] >= 1 and 5 * MIB < eu["memoria"] < 4096 * MIB)
        self.assertTrue(all(isinstance(p["cpu"], int) and p["cpu"] >= 0 for p in lista))

    def test_discos_e_energia_do_sistema_voltam_no_formato_certo(self):
        energia = self.l.energia()
        self.assertEqual(sorted(energia), ["autonomia_min", "bateria_pct", "na_tomada", "nobreak"])
        for disco in self.l.discos():
            self.assertEqual(sorted(disco), ["desgaste", "erros", "estado", "horas", "nome", "tamanho", "temperatura", "tipo"])

    def test_tempo_suspenso_nao_e_negativo(self):
        sono = self.l.sono_ms()
        self.assertTrue(isinstance(sono, int) and sono >= 0)

    def test_o_aviso_de_fechamento_liga_e_desliga(self):
        desfaz = self.l.ouvir_fechamento(lambda: None)
        self.assertTrue(callable(desfaz))
        desfaz()   # tira o aviso: o próximo fechamento volta ao normal

    def test_nucleos_e_primeira_leitura(self):
        n = self.l.ler_rapido()["nucleos"]
        self.assertEqual(len(n), min(os.cpu_count() or 1, 64))
        self.assertTrue(all(isinstance(o, int) and isinstance(t, int) and 0 <= o <= t for o, t in n))
        self.assertTrue(0 < self.l.ler_rapido()["cpu"][1])


if __name__ == "__main__":
    unittest.main()

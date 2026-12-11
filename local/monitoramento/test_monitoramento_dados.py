"""Gravação do Monitoramento: registros em linhas JSON com teto, e as regras de aviso. Pasta temporária."""

import json
import os
import sys
import tempfile
import threading
import tracemalloc
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))
import monitoramento_calc as calc  # noqa: E402
import monitoramento_dados as d  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(tempfile.mkdtemp(prefix="nest-mon-dados-"))
        antes = os.environ.get("NEST_DATA")
        os.environ["NEST_DATA"] = str(self.pasta)
        self.addCleanup(lambda: os.environ.__setitem__("NEST_DATA", antes) if antes else os.environ.pop("NEST_DATA", None))
        disco = unittest.mock.patch.object(os, "fsync")   # milhares de gravações: o disco de verdade deixaria lento
        self.fsync = disco.start()
        self.addCleanup(disco.stop)


class Registros(Base):
    def reg(self, teto=10000):
        return d.Registro(self.pasta / "monitoramento" / "x.jsonl", teto)

    def test_acrescenta_e_le_na_ordem(self):
        r = self.reg()
        self.assertEqual(r.ler(), [])
        r.acrescentar({"t": 1, "x": "ç"}, {"t": 2})
        r.acrescentar({"t": 3})
        self.assertEqual(r.ler(), [{"t": 1, "x": "ç"}, {"t": 2}, {"t": 3}])
        self.assertEqual(r.ruins, 0)

    def test_cada_gravacao_vai_para_o_disco(self):
        r = self.reg()
        r.acrescentar({"t": 1}, {"t": 2})
        r.acrescentar({"t": 3})
        self.assertEqual(self.fsync.call_count, 2)

    def test_linha_cortada_no_fim_e_ignorada_e_nao_gruda_na_proxima(self):
        r = self.reg()
        r.acrescentar({"t": 1})
        with open(r.caminho, "ab") as fh:
            fh.write(b'{"t": 2, "cort')   # queda de luz no meio da escrita
        self.assertEqual((r.ler(), r.ruins), ([{"t": 1}], 0))
        r.acrescentar({"t": 3})
        self.assertEqual(r.ler(), [{"t": 1}, {"t": 3}])
        self.assertEqual(r.ruins, 1)   # agora é uma linha estragada no meio

    def test_um_de_cada_vez_da_o_mesmo_que_ler_tudo(self):
        r = self.reg()
        self.assertEqual(list(r.iterar()), [])
        r.acrescentar({"t": 1}, {"t": 2})
        with open(r.caminho, "ab") as fh:
            fh.write(b"\n".join([b"estragada", b"", b"[3]", b'{"t": 4}', b'{"t": 5, "cort']))
        self.assertEqual((list(r.iterar()), r.ruins), ([{"t": 1}, {"t": 2}, {"t": 4}], 2))
        self.assertEqual((r.ler(), r.ruins), ([{"t": 1}, {"t": 2}, {"t": 4}], 2))

    def test_um_de_cada_vez_nao_segura_a_trava_nem_o_arquivo_em_objetos(self):
        r = self.reg(teto=10 ** 7)
        r.acrescentar(*[{"t": 10 ** 12 + i, "tipo": "batimento", "vida": "9f2c41d0a7be"} for i in range(40000)])
        tracemalloc.start()
        self.addCleanup(tracemalloc.stop)
        itens = r.iterar()
        next(itens)
        r.acrescentar({"t": 1})   # quem grava não espera quem lê terminar
        self.assertEqual(sum(1 for _ in itens), 39999)
        pico = tracemalloc.get_traced_memory()[1]
        self.assertLess(pico, 2 * r.caminho.stat().st_size)

    def test_linha_ruim_no_meio_e_pulada_e_contada(self):
        r = self.reg()
        r.acrescentar({"t": 1})
        with open(r.caminho, "ab") as fh:
            fh.write(b"lixo\n[1]\n\xff\xfe\n\n")
        r.acrescentar({"t": 2})
        self.assertEqual((r.ler(), r.ruins), ([{"t": 1}, {"t": 2}], 3))
        r.ler()
        self.assertEqual(r.ruins, 3)   # reler não soma de novo

    def test_corta_os_mais_velhos_ao_passar_de_noventa_por_cento(self):
        r = self.reg(teto=1000)
        for i in range(200):
            r.acrescentar({"t": i, "x": "a" * 20})
            self.assertLessEqual(r.caminho.stat().st_size, 900 + 40, i)
        linhas = r.ler()
        self.assertEqual(linhas[-1]["t"], 199)
        self.assertEqual([x["t"] for x in linhas], list(range(linhas[0]["t"], 200)))
        self.assertGreater(len(linhas), 10)

    def test_linha_maior_que_o_teto_nao_e_gravada(self):
        r = self.reg(teto=100)
        r.acrescentar({"t": 1})
        r.acrescentar({"x": "a" * 200})
        self.assertEqual(r.ler(), [{"t": 1}])

    def test_numero_nao_finito_e_recusado(self):
        self.assertRaises(ValueError, self.reg().acrescentar, {"x": float("nan")})

    def test_muitas_threads_sem_linha_quebrada(self):
        r = self.reg(teto=20000)
        ts = [threading.Thread(target=lambda k=k: [r.acrescentar({"t": k * 1000 + i}) for i in range(100)]) for k in range(6)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(30)
        r.ler()
        self.assertEqual(r.ruins, 0)

    def test_os_quatro_arquivos_cheios_cabem_em_vinte_mega(self):
        maior_copia = 0.7 * max(d.TETOS.values())
        self.assertLessEqual(sum(d.TETOS.values()) + maior_copia, 20 * 1024 * 1024)

    def test_pico_real_com_os_arquivos_cheios(self):
        tetos = {k: v // 1000 for k, v in d.TETOS.items()}
        dados = d.Dados(tetos=tetos)
        pico = []
        original = d.store._replace

        def mede(*a, **kw):
            pico.append(sum(p.stat().st_size for p in (self.pasta / "monitoramento").iterdir()))
            return original(*a, **kw)

        with unittest.mock.patch.object(d.store, "_replace", mede):
            for i in range(400):
                for nome in tetos:
                    dados.registro(nome).acrescentar({"t": i, "x": "a" * 30})
        self.assertTrue(pico)
        self.assertLessEqual(max(pico), 20 * 1024 * 1024 // 1000 + 200)


class Arquivos(Base):
    def test_um_registro_por_nome_na_pasta_do_modulo(self):
        dados = d.Dados()
        self.assertEqual(sorted(d.TETOS), ["alertas", "batimentos", "horas", "minutos"])
        r = dados.registro("minutos")
        self.assertEqual(r.caminho, self.pasta / "monitoramento" / "minutos.jsonl")
        self.assertIs(dados.registro("minutos"), r)
        r.acrescentar({"t": 1})
        self.assertEqual(dados.linhas_ruins(), 0)

    def test_pasta_dos_dados_trocada_vale(self):
        dados = d.Dados()
        dados.registro("horas").acrescentar({"t": 1})
        outra = Path(tempfile.mkdtemp(prefix="nest-mon-outra-"))
        os.environ["NEST_DATA"] = str(outra)
        self.assertEqual(dados.registro("horas").ler(), [])


class Regras(Base):
    def arquivo(self):
        return self.pasta / "monitoramento.json"

    def salvar(self, **corpo):
        base = {"rev": 0, "id": "cpu", "ligada": True}
        base.update(corpo)
        return d.salvar_regra(base)

    def recusa(self, status, **corpo):
        with self.assertRaises(d.ErroRegra) as e:
            self.salvar(**corpo)
        self.assertEqual(e.exception.status, status, corpo)

    def test_padrao_sem_arquivo(self):
        rev, regras = d.ler_regras()
        self.assertEqual(rev, 0)
        self.assertEqual(list(regras), [r["id"] for r in calc.REGRAS])
        self.assertEqual(regras["cpu"], {"ligada": True, "limite": 85, "duracao_s": 300, "_rv": 0})
        self.assertEqual(regras["backup"], {"ligada": True, "limite": None, "duracao_s": 0, "_rv": 0})
        self.assertFalse(self.arquivo().exists())

    def test_grava_e_le(self):
        self.assertEqual(self.salvar(limite=70, duracao_s=60)[0], 1)
        rev, regras = d.ler_regras()
        self.assertEqual((rev, regras["cpu"]), (1, {"ligada": True, "limite": 70, "duracao_s": 60, "_rv": 1}))
        self.assertEqual(regras["memoria"]["_rv"], 0)
        self.salvar(rev=1, ligada=False)
        self.assertEqual(d.ler_regras()[1]["cpu"], {"ligada": False, "limite": 70, "duracao_s": 60, "_rv": 2})

    def test_conflito_so_na_mesma_regra(self):
        self.salvar()
        self.recusa(409, rev=0)
        self.salvar(rev=0, id="memoria")   # outra regra não mudou depois da revisão vista
        for rev in (None, True, "1", 1.0):
            self.recusa(409, rev=rev)

    def test_faixas_dos_dois_lados(self):
        for ident, baixo, alto in (("cpu", 50, 100), ("memoria", 50, 99), ("api", 50, 10000), ("sinal", 1, 50), ("disco", 50, 99)):
            for bom in (baixo, alto):
                self.salvar(rev=99, id=ident, limite=bom)
            for ruim in (baixo - 0.1, alto + 0.1):
                self.recusa(400, rev=99, id=ident, limite=ruim)
        for bom in (10, 3600):
            self.salvar(rev=99, duracao_s=bom)
        for ruim in (9, 3601, 60.5, True, "60"):
            self.recusa(400, rev=99, duracao_s=ruim)

    def test_entradas_invalidas(self):
        for corpo in ({"id": "outra"}, {"id": None}, {"id": ["cpu"]}, {"ligada": 1}, {"ligada": None}, {"limite": True},
                      {"limite": "80"}, {"limite": float("nan")}, {"limite": float("inf")}):
            self.recusa(400, **corpo)
        self.recusa(400, id="backup", limite=1)
        self.recusa(400, id="estado_disco", duracao_s=60)
        self.assertFalse(self.arquivo().exists())

    def test_arquivo_danificado_nao_e_sobrescrito(self):
        for ruim in ("{quebrado", "[1]", '{"regras": {}}', '{"rev": 1, "regras": []}', '{"rev": 1, "regras": {"cpu": 5}}',
                     '{"rev": 1, "regras": {"cpu": {"ligada": "sim", "limite": 80, "duracao_s": 60, "_rv": 1}}}',
                     '{"rev": 1, "regras": {"cpu": {"ligada": true, "limite": 800, "duracao_s": 60, "_rv": 1}}}'):
            self.arquivo().write_text(ruim, encoding="utf-8")
            self.assertRaises(d.ErroRegra, d.ler_regras)
            self.recusa(503, rev=5)
            self.assertEqual(self.arquivo().read_text(encoding="utf-8"), ruim)

    def test_regra_desconhecida_no_arquivo_e_ignorada(self):
        self.arquivo().write_text(json.dumps({"rev": 3, "regras": {"velha": {"x": 1}}}), encoding="utf-8")
        rev, regras = d.ler_regras()
        self.assertEqual((rev, "velha" in regras), (3, False))

    def test_grava_com_a_trava_do_nucleo(self):
        usada = []
        original = d.store.atomic_write

        def confere(*a):
            usada.append(d.store.LOCK._is_owned())
            return original(*a)

        with unittest.mock.patch.object(d.store, "atomic_write", confere):
            self.salvar()
        self.assertEqual(usada, [True])


if __name__ == "__main__":
    unittest.main()

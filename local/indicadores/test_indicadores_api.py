"""Versão do painel (v): igual sem recalcular, muda com qualquer arquivo lido, o filtro ou o minuto; caches de arquivo."""

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import store  # noqa: E402

from test_indicadores_gate import seed  # noqa: E402

_spec = importlib.util.spec_from_file_location("indicadores_api_teste", HERE / "api.py")
api = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(api)

R = "painel/2026-10-19/2026-10-25"


class VersaoTests(unittest.TestCase):
    def setUp(self):
        self._data = os.environ.get("NEST_DATA")
        self.data = Path(tempfile.mkdtemp(prefix="nest-ind-api-"))
        os.environ["NEST_DATA"] = str(self.data)
        seed(self.data, with_prod=True)
        api._PAINEL.clear()
        self.relogio = datetime(2026, 10, 25, 10, 0, 5)
        api._agora = lambda: self.relogio
        self.real, self.calculos = api.painel, []

        def conta(*a, **k):
            self.calculos.append(1)
            return self.real(*a, **k)
        api.painel = conta

    def tearDown(self):
        api.painel = self.real
        api._agora = datetime.now
        if self._data is None:
            os.environ.pop("NEST_DATA", None)
        else:
            os.environ["NEST_DATA"] = self._data

    def get(self, rest):
        return api.handle("GET", rest, {}, {})

    def mexe(self, nome, texto):
        p = self.data / nome
        p.write_text(texto, encoding="utf-8")
        st = p.stat()
        os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000))   # data nova mesmo no mesmo tique do relógio

    def test_igual_sem_recalcular_e_abas_dividem(self):
        a = self.get(R)
        self.assertRegex(a["v"], r"^[0-9a-f]{20}$")
        self.assertIn("cards", a)
        b = self.get(R)   # outra aba, sem v: do cache
        self.assertEqual(b, a)
        self.assertEqual(self.get(R + "/-/-/" + a["v"]), {"v": a["v"], "igual": True})
        self.assertEqual(len(self.calculos), 1)
        self.assertEqual(self.get(R + "/-/-/" + "0" * 20)["v"], a["v"])   # v velho: painel inteiro
        self.assertEqual(len(self.calculos), 1)

    def test_cada_arquivo_muda_a_versao(self):
        v = self.get(R)["v"]
        for nome in ("store.json", "producao.json", "producao-arquivo.json", "exports.jsonl", "plan_pl1.json", "plan_novo.json"):
            antigo = (self.data / nome).read_text(encoding="utf-8") if (self.data / nome).exists() else "{}"
            self.mexe(nome, antigo)
            novo = self.get(R + "/-/-/" + v)
            self.assertNotIn("igual", novo, nome)
            self.assertNotEqual(novo["v"], v, nome)
            v = novo["v"]
        self.assertEqual(len(self.calculos), 7)

    def test_plano_apagado_muda_a_versao(self):
        (self.data / "plan_velho.json").write_text("{}", encoding="utf-8")
        velho = self.data / "plan_velho.json"
        os.utime(velho, ns=(1, 1))   # o mais antigo: apagar não mexe no maior mtime
        v = self.get(R)["v"]
        velho.unlink()
        self.assertNotIn("igual", self.get(R + "/-/-/" + v))
        w = self.get(R)["v"]
        (self.data / "x.json").write_text("{}", encoding="utf-8")   # outro .json ou plan_ sem .json não conta
        (self.data / "plan_x.txt").write_text("{}", encoding="utf-8")
        self.assertTrue(self.get(R + "/-/-/" + w).get("igual"))

    def test_minuto_e_filtro_mudam_a_versao(self):
        v = self.get(R)["v"]
        self.relogio = datetime(2026, 10, 25, 10, 0, 59)
        self.assertTrue(self.get(R + "/-/-/" + v).get("igual"))   # mesmo minuto
        self.relogio = datetime(2026, 10, 25, 10, 1, 0)
        self.assertNotIn("igual", self.get(R + "/-/-/" + v))
        w = self.get(R + "/MDF/-")["v"]
        self.assertNotEqual(w, v)
        self.assertNotIn("igual", self.get(R + "/-/ACME/" + w))

    def test_versao_invalida_e_teto(self):
        for bad in ("x" * 20, "0" * 19, "A" * 20, ""):
            with self.assertRaises(api.ApiError) as cm:
                self.get(R + "/-/-/" + bad)
            self.assertEqual(cm.exception.status, 400, bad)
        old = api.PAINEL_MAX
        try:
            api.PAINEL_MAX = 1
            self.get(R)
            self.get(R + "/MDF/-")
            self.assertEqual(len(api._PAINEL), 1)
        finally:
            api.PAINEL_MAX = old

    def test_nucleo_ilegivel_503(self):
        (self.data / "store.json").write_text("{x", encoding="utf-8")
        with self.assertRaises(api.ApiError) as cm:
            self.get(R)
        self.assertEqual(cm.exception.status, 503)


class CacheArquivoTests(unittest.TestCase):
    def setUp(self):
        self._data = os.environ.get("NEST_DATA")
        self.data = Path(tempfile.mkdtemp(prefix="nest-ind-arq-"))
        os.environ["NEST_DATA"] = str(self.data)
        seed(self.data, with_prod=True)

    def tearDown(self):
        if self._data is None:
            os.environ.pop("NEST_DATA", None)
        else:
            os.environ["NEST_DATA"] = self._data

    def test_exportacoes_lidas_uma_vez_por_versao(self):
        real, lidas = store._log_lines, []
        store._log_lines = lambda p: lidas.append(p) or real(p)
        try:
            a = api._exports()
            b = api._exports()
        finally:
            store._log_lines = real
        self.assertEqual(len(lidas), 1)
        self.assertIs(a, b)
        self.assertEqual(len(a), 3)   # a linha "lixo" fica de fora
        p = self.data / "exports.jsonl"
        p.write_text(p.read_text(encoding="utf-8") + json.dumps({"t": "2026-10-23T10:00:00"}) + "\n", encoding="utf-8")
        self.assertEqual(len(api._exports()), 4)

    def test_exportacoes_ate_o_teto(self):
        old = store.EXPORTS_MAX
        try:
            store.EXPORTS_MAX = 3   # a linha "lixo" ocupa lugar no teto, como no read_history
            self.assertEqual([e["t"][:10] for e in api._exports()], ["2026-10-22", "2026-09-01"])
        finally:
            store.EXPORTS_MAX = old
            api._EXP["key"] = None

    def test_exportacoes_sem_arquivo_ou_ilegivel(self):
        (self.data / "exports.jsonl").unlink()
        self.assertEqual(api._exports(), [])
        (self.data / "exports.jsonl").mkdir()   # não dá para ler: cartão 0
        self.assertEqual(api._exports(), [])

    def test_producao_reparseada_so_quando_muda(self):
        a = api._producao()
        doc = api._PROD["doc"]
        api._producao()
        self.assertIs(api._PROD["doc"], doc)   # mesmo objeto: não releu
        self.assertEqual(a["ops"], api._com_arquivo(doc)["ops"])
        p = self.data / "producao.json"
        p.write_text("[1,", encoding="utf-8")
        self.assertIsNone(api._producao())
        p.write_text("[]", encoding="utf-8")
        self.assertIsNone(api._producao())
        old = api.PROD_MAX_BYTES
        try:
            api.PROD_MAX_BYTES = 1
            self.assertIsNone(api._producao())
            api.PROD_MAX_BYTES = 2   # "[]" tem 2 bytes: no limite ainda lê (e não é objeto)
            p.write_text("{}", encoding="utf-8")   # mesmo tamanho de "[]": a data nova é o que conta
            st = p.stat()
            os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000))
            self.assertIsNotNone(api._producao())
        finally:
            api.PROD_MAX_BYTES = old
        p.unlink()
        self.assertIsNone(api._producao())


if __name__ == "__main__":
    unittest.main()

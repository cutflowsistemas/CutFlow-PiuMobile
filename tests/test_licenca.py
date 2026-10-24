"""Licença .cflic: assinada pela chave, presa à máquina, com validade e lista de módulos."""

import datetime
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import assinatura
import licenca


class LicencaTest(unittest.TestCase):
    def setUp(self):
        self.priv = Ed25519PrivateKey.generate().private_bytes_raw()
        self._env = mock.patch.dict(os.environ, {assinatura.ENV_TESTE: assinatura.publica_de(self.priv).hex()})
        self._env.start()
        self.tmp = Path(tempfile.mkdtemp(prefix="nest-lic-"))

    def tearDown(self):
        self._env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def lic(self, chave=None, **kw):
        dados = {"cliente": "Marcenaria X", "maquina": licenca.codigo_maquina(), "modulos": ["orcamento"],
                 "validade": (datetime.date.today() + datetime.timedelta(days=30)).isoformat()}
        dados.update(kw)
        p = self.tmp / "licenca.cflic"
        p.write_text(licenca.emitir(dados, chave or self.priv), encoding="utf-8")
        return p

    def test_codigo_maquina_estavel(self):
        c = licenca.codigo_maquina()
        self.assertRegex(c, r"^[0-9A-F]{5}(-[0-9A-F]{5}){3}$")
        self.assertEqual(c, licenca.codigo_maquina())

    def test_valida(self):
        lic = licenca.ler(self.lic())
        self.assertEqual(lic["cliente"], "Marcenaria X")
        self.assertTrue(licenca.modulo_liberado(lic, "orcamento"))
        self.assertFalse(licenca.modulo_liberado(lic, "outro"))   # módulo fora da lista

    def test_codigo_sem_tracos_vale(self):
        licenca.ler(self.lic(maquina=licenca.codigo_maquina().replace("-", "").lower()))

    def test_vence_hoje_ainda_vale(self):
        licenca.ler(self.lic(validade=datetime.date.today().isoformat()))

    def recusa(self, p, trecho):
        with self.assertRaises(ValueError) as cm:
            licenca.ler(p)
        self.assertIn(trecho, str(cm.exception))

    def test_outra_maquina(self):
        self.recusa(self.lic(maquina="AAAAA-BBBBB-CCCCC-DDDDD"), "outra máquina")

    def test_vencida(self):
        self.recusa(self.lic(validade=(datetime.date.today() - datetime.timedelta(days=1)).isoformat()), "vencida")

    def test_vencida_depois_de_lida(self):
        lic = licenca.ler(self.lic())
        lic = dict(lic, validade="2000-01-01")
        self.assertFalse(licenca.modulo_liberado(lic, "orcamento"))

    def test_dados_alterados(self):
        p = self.lic()
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["dados"]["modulos"].append("outro")
        p.write_text(json.dumps(doc), encoding="utf-8")
        self.recusa(p, "Assinatura")

    def test_outra_chave(self):
        self.recusa(self.lic(chave=Ed25519PrivateKey.generate().private_bytes_raw()), "Assinatura")

    def test_tipos_invalidos(self):
        self.recusa(self.lic(modulos="orcamento"), "módulos")
        self.recusa(self.lic(modulos=["../x"]), "módulos")
        self.recusa(self.lic(validade="31/12/2099"), "Validade")
        self.recusa(self.lic(validade="2099-02-30"), "Validade")
        self.recusa(self.lic(cliente=""), "cliente")

    def test_ilegivel_e_ausente(self):
        p = self.tmp / "x.cflic"
        for txt in ("", "[]", '{"dados": {}, "assinatura": "zz"}', '{"dados": [], "assinatura": ""}'):
            p.write_text(txt, encoding="utf-8")
            self.recusa(p, "ilegível")
        self.recusa(self.tmp / "nao_existe.cflic", "não encontrada")

    def test_variavel_ignorada_no_compilado(self):
        p = self.lic()
        with mock.patch.object(assinatura, "compilado", return_value=True):
            self.recusa(p, "Assinatura")


if __name__ == "__main__":
    unittest.main()

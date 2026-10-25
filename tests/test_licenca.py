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

    def recusa(self, p, trecho, exata=None):
        with self.assertRaises(ValueError) as cm:
            licenca.ler(p)
        self.assertIn(trecho, str(cm.exception))
        if exata is not None:   # a mensagem aparece para o cliente: o texto inteiro é contrato
            self.assertEqual(str(cm.exception), exata)

    def test_outra_maquina(self):
        aqui = licenca.codigo_maquina()
        self.recusa(self.lic(maquina="AAAAA-BBBBB-CCCCC-DDDDD"), "outra máquina",
                    "Licença emitida para outra máquina (esta é %s)." % aqui)

    def test_vencida(self):
        ontem = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
        self.recusa(self.lic(validade=ontem), "vencida", "Licença vencida em %s." % ontem)

    def test_mensagens_exatas(self):
        self.recusa(self.lic(modulos="orcamento"), "módulos", "Lista de módulos inválida na licença.")
        self.recusa(self.lic(validade="31/12/2099"), "Validade", "Validade inválida na licença.")
        self.recusa(self.lic(validade="2099-02-30"), "Validade", "Validade inválida na licença.")
        self.recusa(self.lic(cliente=""), "cliente", "Licença sem cliente ou máquina.")
        self.recusa(self.lic(chave=Ed25519PrivateKey.generate().private_bytes_raw()), "Assinatura",
                    "Assinatura da licença inválida.")
        p = self.tmp / "x.cflic"
        p.write_text("[]", encoding="utf-8")
        self.recusa(p, "ilegível", "Arquivo de licença ilegível.")
        self.recusa(self.tmp / "nao_existe.cflic", "não encontrada", "Licença não encontrada.")
        p = self.lic()   # emitida antes: o mock vale só para a leitura
        with mock.patch.object(licenca, "codigo_maquina", side_effect=OSError):
            self.recusa(p, "código", "Não foi possível ler o código desta máquina.")

    def test_validade_de_tipo_errado(self):
        # tipo errado tem que dar ValueError com a mensagem, nunca TypeError solto (or virando and)
        self.recusa(self.lic(validade=20991231), "Validade", "Validade inválida na licença.")
        self.recusa(self.lic(validade=None), "Validade", "Validade inválida na licença.")

    def test_tamanho_maximo_exato(self):
        p = self.lic()
        txt = p.read_text(encoding="utf-8")
        cheio = txt + " " * (licenca.MAX_LICENCA - len(txt.encode("utf-8")))   # espaço no fim continua JSON válido
        p.write_bytes(cheio.encode("utf-8"))   # bytes: no Windows write_text mudaria o fim de linha e o tamanho
        self.assertEqual(len(p.read_bytes()), 64 * 1024)
        licenca.ler(p)                                                       # exatamente no limite: aceita
        p.write_bytes((cheio + " ").encode("utf-8"))
        self.recusa(p, "ilegível", "Arquivo de licença ilegível.")          # um byte além: recusa

    def test_canonico_e_o_que_a_assinatura_cobre(self):
        # bytes fixos: o emissor e o programa precisam gerar exatamente estes, senão nenhuma licença confere
        self.assertEqual(licenca.canonico({"b": 1, "a": "ç", "c": [1, 2]}), '{"a":"ç","b":1,"c":[1,2]}'.encode("utf-8"))

    def test_emitir_formato_do_arquivo(self):
        txt = licenca.emitir({"cliente": "Açaí Móveis"}, self.priv)
        self.assertIn('"cliente": "Açaí Móveis"', txt)        # sem \u escapado: o arquivo é legível
        self.assertTrue(txt.startswith('{\n "dados": {\n  "cliente"'), txt[:40])   # indentação de 1

    def test_codigo_com_espacos_vale(self):
        licenca.ler(self.lic(maquina=licenca.codigo_maquina().replace("-", " ")))

    def test_codigo_maquina_formato_exato(self):
        import hashlib
        with mock.patch.object(licenca, "_guid", return_value="  ABC-def \n"):
            h = hashlib.sha256(b"abc-def").hexdigest()[:20].upper()
            self.assertEqual(licenca.codigo_maquina(), "-".join(h[i:i + 5] for i in range(0, 20, 5)))

    def test_guid_do_registro_do_windows(self):
        chamadas = []

        class Chave:
            def __enter__(self):
                return "k"

            def __exit__(self, *a):
                return False

        fake = mock.MagicMock(HKEY_LOCAL_MACHINE="HKLM", KEY_READ=1, KEY_WOW64_64KEY=256)
        fake.OpenKey.side_effect = lambda *a: chamadas.append(a) or Chave()
        fake.QueryValueEx.return_value = ("GUID-123", 1)
        with mock.patch.dict(sys.modules, {"winreg": fake}):
            self.assertEqual(licenca._guid(), "GUID-123")
        self.assertEqual(chamadas, [("HKLM", r"SOFTWARE\Microsoft\Cryptography", 0, 257)])
        fake.QueryValueEx.assert_called_once_with("k", "MachineGuid")

    def test_guid_fora_do_windows(self):
        with mock.patch.dict(sys.modules, {"winreg": None}), mock.patch.object(licenca, "Path") as P:   # sem winreg
            P.return_value.read_text.return_value = " maquina-linux \t"
            self.assertEqual(licenca._guid(), "maquina-linux")
            P.assert_called_once_with("/etc/machine-id")
            P.return_value.read_text.side_effect = OSError
            with mock.patch("uuid.getnode", return_value=0xABC):
                self.assertEqual(licenca._guid(), "000000000abc")

    def test_liberado_no_ultimo_dia_e_licenca_quebrada(self):
        hoje = datetime.date.today().isoformat()
        self.assertTrue(licenca.modulo_liberado({"modulos": ["m"], "validade": hoje}, "m"))
        self.assertFalse(licenca.modulo_liberado({}, "m"))
        self.assertFalse(licenca.modulo_liberado({"modulos": ["m"], "validade": "lixo"}, "m"))
        self.assertFalse(licenca.modulo_liberado({"modulos": None, "validade": hoje}, "m"))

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

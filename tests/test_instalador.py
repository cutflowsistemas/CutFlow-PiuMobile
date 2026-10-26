"""Instalador: a EULA aparece com aceite obrigatório, vai para a pasta do programa, e com rascunho o setup sai "-teste"."""
import re
import unittest
from pathlib import Path

INST = Path(__file__).resolve().parents[1] / "installer"
# mesma regra do installer/build.ps1 (rascunho ou [CAMPO] sem preencher: instalador só de teste)
TRAVA = re.compile(r"^\s*RASCUNHO|\[[A-Z][^\]\r\n]{1,40}\]", re.M)


class EulaTests(unittest.TestCase):
    def test_iss_mostra_e_instala_a_eula(self):
        iss = (INST / "EncaixeChapa.iss").read_text(encoding="utf-8")
        setup = iss.split("[Setup]", 1)[1].split("\n[", 1)[0]
        self.assertRegex(setup, r"(?m)^LicenseFile=EULA\.txt\s*$")
        self.assertRegex(iss, r'(?m)^Source: "EULA\.txt"; DestDir: "\{app\}"')

    def test_eula_utf8_com_bom_e_todas_as_secoes(self):
        raw = (INST / "EULA.txt").read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))   # o Inno Setup 6 só lê acentos certos com BOM
        txt = raw.decode("utf-8-sig")
        nums = [int(n) for n in re.findall(r"(?m)^(\d{1,2})\. [A-ZÁÉÍÓÚÂÊÔÃÕÇ]", txt)]
        self.assertEqual(nums, list(range(1, 16)))
        for termo in ("Lei nº 9.609/1998", "Lei nº 13.709/2018", "Código da máquina", "CONFERÊNCIA ANTES DO CORTE"):
            self.assertIn(termo, txt)

    def test_rascunho_gera_setup_de_teste(self):
        build = (INST / "build.ps1").read_text(encoding="utf-8")
        self.assertIn("EULA.txt", build)
        self.assertIn(r"'(?m)^\s*RASCUNHO'", build)
        self.assertIn(r"'\[[A-Z][^\]\r\n]{1,40}\]'", build)
        self.assertIn('$sufixo = "-teste"', build)
        self.assertIn('"/DSufixo=$sufixo"', build)
        self.assertIn("EncaixeChapa-Setup-$Version$sufixo.exe", build)
        iss = (INST / "EncaixeChapa.iss").read_text(encoding="utf-8")
        self.assertIn("OutputBaseFilename=EncaixeChapa-Setup-{#AppVersion}{#Sufixo}", iss)
        self.assertRegex(iss, r'#ifndef Sufixo\s+#define Sufixo ""')   # sem rascunho: nome normal
        txt = (INST / "EULA.txt").read_text(encoding="utf-8-sig")
        self.assertTrue(TRAVA.search(txt))   # o texto atual ainda é rascunho: setup de teste
        pronto = re.sub(r"(?m)^RASCUNHO.*\n", "", txt)
        pronto = re.sub(r"\[[A-Z][^\]\r\n]{1,40}\]", "Empresa Exemplo", pronto)
        self.assertIsNone(TRAVA.search(pronto))   # preenchido: passa
        self.assertTrue(TRAVA.search("foro de [CIDADE/UF]."))
        self.assertIsNone(TRAVA.search("item [a] e nota [1]"))


if __name__ == "__main__":
    unittest.main()

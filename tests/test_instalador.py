"""Instalador: a EULA aparece com aceite obrigatório, vai para a pasta do programa, e com rascunho o setup sai "-teste"."""
import ast
import importlib.util
import re
import sys
import unittest
from pathlib import Path

INST = Path(__file__).resolve().parents[1] / "installer"
ROOT = INST.parent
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


def _modulo(nome: str) -> bool:
    try:
        return importlib.util.find_spec(nome) is not None
    except ModuleNotFoundError:   # "pacote.atributo" em que o pacote é um módulo simples
        return False


def importados(arquivos) -> set:
    """Todo módulo que esses .py importam (no topo ou dentro de função). "from a import b" conta a.b se b é módulo."""
    nomes = set()
    for arquivo in arquivos:
        for no in ast.walk(ast.parse(arquivo.read_text(encoding="utf-8"))):
            if isinstance(no, ast.Import):
                nomes.update(a.name for a in no.names)
            elif isinstance(no, ast.ImportFrom) and no.module and not no.level:
                for a in no.names:
                    filho = "%s.%s" % (no.module, a.name)
                    nomes.add(filho if no.module != "__future__" and _modulo(filho) else no.module)
    return nomes


# Vão dentro da python3X.dll no Windows, que é o alvo da compilação (ver o comentário no build.ps1); no Linux do CI
# são extensões, e perguntar ao interpretador de lá daria falta onde não há.
EMBUTIDOS_NO_WINDOWS = {"binascii", "zlib"}


class StdlibDosModulosTests(unittest.TestCase):
    """Módulo carregado na hora só acha a stdlib compilada junto (--include-module do build.ps1)."""
    def setUp(self):
        self.build = (INST / "build.ps1").read_text(encoding="utf-8")
        bloco = re.search(r"(?ms)^\$stdlib = (.*?)\r?\n\$nuitka", self.build).group(1)
        self.lista = re.findall(r'"([A-Za-z0-9_.]+)"', bloco)

    def test_o_que_o_modulo_fiscal_importa_vai_junto(self):
        for nome in ("sqlite3", "xml.etree.ElementTree", "xml.parsers.expat", "urllib.request", "ssl", "queue", "zipfile"):
            self.assertIn(nome, self.lista)

    def test_todo_import_do_modulo_fiscal_entra_no_servidor_compilado(self):
        nucleo = re.search(r"(?m)^\$mods = (.*)", self.build).group(1)
        nucleo = re.findall(r'"([A-Za-z0-9_]+)"', nucleo)
        # o que o próprio servidor importa o Nuitka já leva; o resto tem de estar na lista $stdlib
        vai_junto = importados([ROOT / "server.py"] + [ROOT / (m + ".py") for m in nucleo]) | set(self.lista) | set(nucleo)
        vai_junto |= {".".join(n.split(".")[:i]) for n in vai_junto for i in range(1, n.count(".") + 1)}
        pasta = ROOT / "local" / "fiscal"
        fontes = [f for f in pasta.glob("*.py") if not f.name.startswith("test_")]
        proprios = {f.stem for f in fontes}
        self.assertGreater(len(fontes), 20)
        # __future__ é resolvido na compilação
        falta = {n for n in importados(fontes) - vai_junto - proprios - {"__future__"} - EMBUTIDOS_NO_WINDOWS
                 if n not in sys.builtin_module_names}
        self.assertEqual(falta, set(), "ponha na lista $stdlib do installer/build.ps1")

    @unittest.skipUnless(sys.platform == "win32", "o que é embutido muda de um sistema para outro")
    def test_os_dispensados_sao_mesmo_embutidos_no_windows(self):
        self.assertEqual(EMBUTIDOS_NO_WINDOWS - set(sys.builtin_module_names), set())

    def test_o_leitor_de_imports_enxerga_submodulo_e_import_dentro_de_funcao(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            f = Path(d, "m.py")
            fonte = ("from xml.etree import ElementTree", "from os import path, sep", "def f():", "    import wave")
            f.write_text("\n".join(fonte), encoding="utf-8")
            self.assertEqual(importados([f]), {"xml.etree.ElementTree", "os.path", "os", "wave"})

    def test_cada_nome_existe_e_nao_e_embutido_no_interpretador(self):
        # embutido (zlib no Windows) já vai dentro da python3X.dll, e o Nuitka não o localiza como módulo a incluir
        self.assertEqual(len(self.lista), len(set(self.lista)))
        for nome in self.lista:
            self.assertIsNotNone(importlib.util.find_spec(nome), nome)
            if sys.platform == "win32":
                self.assertNotIn(nome, sys.builtin_module_names)

    def test_build_confere_a_dll_do_sqlite(self):
        for arq in ('"_sqlite3.pyd"', '"sqlite3.dll"'):
            self.assertIn(arq, self.build)
        self.assertRegex(self.build, r"Get-ChildItem \$srv -Recurse -File -Filter \$f")


if __name__ == "__main__":
    unittest.main()

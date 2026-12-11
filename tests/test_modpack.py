"""Pacote .cfmod: só instala o que a chave assinou, byte a byte, sem nome perigoso; a pasta instalada
é conferida de novo a cada carga. Chave de teste gerada aqui e apontada por NEST_PUBKEY_TEST."""

import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import assinatura
import modpack


def _par():
    priv = Ed25519PrivateKey.generate().private_bytes_raw()
    return priv, assinatura.publica_de(priv)


class Base(unittest.TestCase):
    def setUp(self):
        self.priv, pub = _par()
        self._env = mock.patch.dict(os.environ, {assinatura.ENV_TESTE: pub.hex()})
        self._env.start()
        self.tmp = Path(tempfile.mkdtemp(prefix="nest-modpack-"))
        self.mods = self.tmp / "modulos"
        self.src = self.tmp / "demo"
        self.src.mkdir()
        (self.src / "api.py").write_text("STATIC = ('demo.js',)\n", encoding="utf-8")
        (self.src / "demo.js").write_text("console.log(1)\n", encoding="utf-8")
        (self.src / "seed.json").write_text("{}", encoding="utf-8")
        (self.src / "test_demo.py").write_text("x = 1\n", encoding="utf-8")
        (self.src / "contrato.json").write_text("{}", encoding="utf-8")   # documento: só os testes leem
        (self.src / "api.py.bak").write_text("velho\n", encoding="utf-8")
        (self.src / "__pycache__").mkdir()

    def tearDown(self):
        self._env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def pacote(self, nome="demo.cfmod", chave=None):
        out = self.tmp / nome
        modpack.empacotar(self.src, chave or self.priv, "1.0", out)
        return out

    def refazer(self, pkg, troca=None, extra=None, manifest=None, chave=None):
        """Reescreve o zip: troca conteúdo, junta entradas ou reassina outro manifest."""
        with zipfile.ZipFile(pkg) as z:
            ent = {n: z.read(n) for n in z.namelist()}
        ent.update(troca or {})
        ent.update(extra or {})
        if manifest is not None:
            ent["manifest.json"] = json.dumps(manifest).encode()
            ent["manifest.sig"] = assinatura.assinar(ent["manifest.json"], chave or self.priv)
        with zipfile.ZipFile(pkg, "w") as z:
            for n, b in ent.items():
                z.writestr(n, b)
        return pkg


class PacoteTest(Base):
    def test_valido_instala_e_confere(self):
        m = modpack.verificar_pacote(self.pacote())
        self.assertEqual(sorted(m["files"]), ["api.py", "demo.js", "seed.json"])   # sem teste, contrato, .bak, cache
        self.assertEqual(modpack.instalar(self.pacote(), self.mods), "demo")
        self.assertEqual(modpack.verificar_instalado(self.mods / "demo")["version"], "1.0")
        self.assertEqual(sorted(p.name for p in self.mods.iterdir()), ["demo"])   # sem .tmp/.old

    def test_reinstalar_troca_versao(self):
        modpack.instalar(self.pacote(), self.mods)
        (self.src / "demo.js").write_text("console.log(2)\n", encoding="utf-8")
        modpack.instalar(self.pacote("v2.cfmod"), self.mods)
        self.assertEqual((self.mods / "demo" / "demo.js").read_text(encoding="utf-8"), "console.log(2)\n")
        self.assertEqual(sorted(p.name for p in self.mods.iterdir()), ["demo"])

    def recusa(self, pkg, trecho):
        with self.assertRaises(ValueError) as cm:
            modpack.instalar(pkg, self.mods)
        self.assertIn(trecho, str(cm.exception))
        self.assertFalse((self.mods / "demo").exists())

    def test_byte_alterado(self):
        self.recusa(self.refazer(self.pacote(), troca={"demo.js": b"console.log(9)\n"}), "adulterado")

    def test_arquivo_extra(self):
        self.recusa(self.refazer(self.pacote(), extra={"x.py": b"import os"}), "fora do manifest")

    def test_arquivo_faltando(self):
        pkg = self.pacote()
        with zipfile.ZipFile(pkg) as z:
            ent = {n: z.read(n) for n in z.namelist() if n != "demo.js"}
        with zipfile.ZipFile(pkg, "w") as z:
            for n, b in ent.items():
                z.writestr(n, b)
        self.recusa(pkg, "faltando")

    def test_outra_chave(self):
        self.recusa(self.pacote(chave=_par()[0]), "Assinatura")

    def test_sem_chave_real_recusa(self):
        self._env.stop()   # sem a variável vale a CHAVE_PUBLICA provisória (zeros): nada passa
        try:
            self.recusa(self.pacote(), "Assinatura")
        finally:
            self._env.start()

    def test_assinatura_forjada_sob_chave_fraca(self):
        """Ed25519 aceita R=identidade, S=0 sob chave de ordem pequena: a provisória não pode valer."""
        forjada = bytes([1]) + bytes(63)
        for chave in (bytes(32), bytes([1]) + bytes(31)):
            self.assertFalse(assinatura.verificar(b'{"name":"pirata"}', forjada, chave))

    def test_zip_slip(self):
        evil = b"print('mal')"
        for nome in ("../evil.py", "sub/evil.py", "..\\evil.py", "C:/evil.py", "/evil.py"):
            m = modpack.verificar_pacote(self.pacote())
            m["files"][nome] = modpack._sha(evil)
            self.recusa(self.refazer(self.pacote(), extra={nome: evil}, manifest=m), "não permitido")
        self.assertFalse((self.tmp / "evil.py").exists())

    def test_nome_de_modulo_invalido(self):
        for nome in ("../x", "Demo", "pendentes", ""):
            m = modpack.verificar_pacote(self.pacote())
            m["name"] = nome
            self.recusa(self.refazer(self.pacote(), manifest=m), "Nome de módulo")

    def test_fonte_woff2_entra_no_pacote(self):
        (self.src / "fonte.woff2").write_bytes(b"wOF2\x00\x01")
        self.assertIn("fonte.woff2", modpack.verificar_pacote(self.pacote())["files"])

    def test_tipo_nao_permitido_e_dispositivo(self):
        for nome in ("run.exe", "con.js", "manifest.json", "fonte.ttf"):
            m = modpack.verificar_pacote(self.pacote())
            m["files"][nome] = modpack._sha(b"x")
            self.recusa(self.refazer(self.pacote(), extra={nome: b"x"}, manifest=m), "não permitido")

    def test_grande_demais(self):
        big = b"0" * (modpack.MAX_ARQUIVO + 1)
        m = modpack.verificar_pacote(self.pacote())
        m["files"]["big.js"] = modpack._sha(big)
        self.recusa(self.refazer(self.pacote(), extra={"big.js": big}, manifest=m), "grande demais")

    def test_nao_e_zip(self):
        p = self.tmp / "lixo.cfmod"
        p.write_bytes(b"nada")
        self.recusa(p, "ilegível")


class InstaladoTest(Base):
    def setUp(self):
        super().setUp()
        modpack.instalar(self.pacote(), self.mods)
        self.pasta = self.mods / "demo"

    def test_arquivo_trocado_depois(self):
        (self.pasta / "api.py").write_text("import os; os.system('x')\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "adulterado"):
            modpack.verificar_instalado(self.pasta)

    def test_arquivo_novo_ou_pycache(self):
        (self.pasta / "__pycache__").mkdir()
        with self.assertRaisesRegex(ValueError, "fora do manifest"):
            modpack.verificar_instalado(self.pasta)

    def test_arquivo_apagado(self):
        (self.pasta / "demo.js").unlink()
        with self.assertRaisesRegex(ValueError, "faltando"):
            modpack.verificar_instalado(self.pasta)

    def test_pasta_renomeada(self):
        os.replace(self.pasta, self.mods / "outro")
        with self.assertRaisesRegex(ValueError, "outro módulo"):
            modpack.verificar_instalado(self.mods / "outro")


class PendentesTest(Base):
    def test_um_bom_um_ruim(self):
        pend = self.mods / "pendentes"
        pend.mkdir(parents=True)
        shutil.copy(self.pacote(), pend / "a_bom.cfmod")
        ruim = self.refazer(self.pacote("r.cfmod"), troca={"api.py": b"mal"})
        shutil.copy(ruim, pend / "b_ruim.cfmod")
        res = modpack.processar_pendentes(self.mods)
        self.assertEqual([(r["arquivo"], r["ok"]) for r in res], [("a_bom.cfmod", True), ("b_ruim.cfmod", False)])
        self.assertIn("adulterado", res[1]["erro"])
        modpack.verificar_instalado(self.mods / "demo")
        self.assertEqual(sorted(p.name for p in pend.iterdir()), ["recusados"])
        self.assertTrue((pend / "recusados" / "b_ruim.cfmod").is_file())

    def test_sem_pasta(self):
        self.assertEqual(modpack.processar_pendentes(self.tmp / "nada"), [])

    def test_versao_antiga_recusada(self):
        """O instalador deixa o pacote em pendentes/: um assinado antigo não pode voltar por cima."""
        novo = self.tmp / "novo.cfmod"
        modpack.empacotar(self.src, self.priv, "2.0", novo)
        modpack.instalar(novo, self.mods)
        pend = self.mods / "pendentes"
        pend.mkdir()
        shutil.copy(self.pacote(), pend / "velho.cfmod")   # versão 1.0
        res = modpack.processar_pendentes(self.mods)
        self.assertFalse(res[0]["ok"])
        self.assertIn("mais antiga", res[0]["erro"])
        self.assertEqual(modpack.verificar_instalado(self.mods / "demo")["version"], "2.0")


class CompiladoTest(Base):
    def test_variavel_ignorada_no_compilado(self):
        pkg = self.pacote()
        modpack.verificar_pacote(pkg)
        with mock.patch.object(assinatura, "compilado", return_value=True):
            self.assertEqual(assinatura.chave_em_uso(), bytes.fromhex(assinatura.CHAVE_PUBLICA))
            with self.assertRaisesRegex(ValueError, "Assinatura"):
                modpack.verificar_pacote(pkg)

    def test_compilado_falso_no_codigo_fonte(self):
        self.assertFalse(assinatura.compilado())


if __name__ == "__main__":
    unittest.main()

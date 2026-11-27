"""O módulo Fiscal vira um .cfmod: cabe nos tetos do pacote, leva só o que roda (sem testes nem documentos) e o que foi
instalado carrega sozinho, sem arquivo de fora da pasta."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import assinatura
import modpack

# carrega o api.py instalado como o servidor faz e atende um pedido de ponta a ponta (abre o banco, roda os ganchos)
CARREGAR = """
import json, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import server
mod = server._load_local("fiscal", Path(sys.argv[2]) / "api.py")
ctx = {"papel": "maquina", "usuario": None, "nome": None, "admin": False}
for rota in mod.ROUTES:
    mod._resolve(rota.handler)
saida = {"static": mod.STATIC, "rev": mod.handle("GET", "", {}, ctx),
         "clientes": mod.handle("POST", "clients", {"m": "GET"}, ctx),
         "pastas": sorted({str(Path(m.__file__).parent) for n, m in sys.modules.items() if n.startswith("fiscal_")})}
print(json.dumps(saida))
"""


class PacoteDoFiscalTests(unittest.TestCase):
    def setUp(self):
        priv = Ed25519PrivateKey.generate().private_bytes_raw()
        env = mock.patch.dict(os.environ, {assinatura.ENV_TESTE: assinatura.publica_de(priv).hex()})
        env.start()
        self.addCleanup(env.stop)
        self.tmp = Path(tempfile.mkdtemp(prefix="nest-fis-pacote-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.pacote = self.tmp / "fiscal.cfmod"
        self.manifest = modpack.empacotar(HERE, priv, "1.0", self.pacote)

    def test_leva_so_o_que_roda(self):
        py = {f.name for f in HERE.glob("*.py") if not f.name.startswith("test_")}
        tela = {f.name for f in HERE.iterdir() if f.suffix in (".js", ".css", ".woff2")}
        self.assertIn("api.py", py)
        self.assertLessEqual({"fiscal.js", "fiscal-fontes.css"}, tela)
        self.assertEqual(set(self.manifest["files"]), py | tela)
        for nome in tela:   # nada na pasta que o servidor não sirva (sobra de compilação)
            self.assertRegex(nome, r"^fiscal[A-Za-z0-9_-]*\.(js|css|woff2)$")
        with zipfile.ZipFile(self.pacote) as z:
            self.assertEqual(set(z.namelist()), py | tela | {"manifest.json", "manifest.sig"})

    def test_cabe_nos_tetos(self):
        self.assertEqual(modpack.verificar_pacote(self.pacote), self.manifest)
        with zipfile.ZipFile(self.pacote) as z:
            tamanhos = {i.filename: i.file_size for i in z.infolist()}
        self.assertLessEqual(len(self.manifest["files"]), modpack.MAX_ARQUIVOS)
        self.assertLessEqual(max(tamanhos.values()), modpack.MAX_ARQUIVO)
        self.assertLessEqual(sum(tamanhos.values()), modpack.MAX_TOTAL)
        self.assertLessEqual(tamanhos["manifest.json"], modpack.MAX_MANIFEST)

    def test_instalado_confere_e_carrega_sozinho(self):
        destino = self.tmp / "modulos"
        self.assertEqual(modpack.instalar(self.pacote, destino), "fiscal")
        pasta = destino / "fiscal"
        modpack.verificar_instalado(pasta)
        env = {**os.environ, "NEST_DATA": str(self.tmp / "data"), "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUTF8": "1"}
        r = subprocess.run([sys.executable, "-c", CARREGAR, str(ROOT), str(pasta)], env=env, cwd=self.tmp,
                           capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        saida = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual(saida["rev"], {"rev": 0})
        self.assertEqual(saida["clientes"], {"data": []})
        self.assertEqual([Path(p).resolve() for p in saida["pastas"]], [pasta.resolve()])
        self.assertEqual(saida["static"], sorted(f for f in self.manifest["files"] if not f.endswith(".py")))
        modpack.verificar_instalado(pasta)   # rodar não deixou arquivo a mais na pasta assinada


if __name__ == "__main__":
    unittest.main()

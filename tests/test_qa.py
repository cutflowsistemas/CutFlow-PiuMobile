"""qa.py: recorte da mutação por função (--funcoes)."""

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import qa

SRC = "def a():\n    return 1\n\n\ndef b(x):\n    if x:\n        return 2\n    return 3\n"


class Recorte(unittest.TestCase):
    def test_linhas_so_das_funcoes_pedidas(self):
        self.assertIsNone(qa._linhas_das_funcoes(SRC, None))
        self.assertEqual(qa._linhas_das_funcoes(SRC, ["a"]), {1, 2})
        self.assertEqual(qa._linhas_das_funcoes(SRC, ["b"]), {5, 6, 7, 8})
        self.assertEqual(qa._linhas_das_funcoes(SRC, ["nada"]), set())

    def test_opcao_funcoes_na_linha_de_comando(self):
        visto = {}
        with mock.patch.object(sys, "argv", ["qa.py", "mutate", "x.py", "--funcoes", "_view,_chapa,"]), \
                mock.patch.object(qa, "cmd_mutate", lambda a: visto.setdefault("f", a.funcoes) and 0):
            self.assertEqual(qa.main(), 0)
        self.assertEqual(visto["f"], ["_view", "_chapa"])
        with mock.patch.object(sys, "argv", ["qa.py", "mutate"]), \
                mock.patch.object(qa, "cmd_mutate", lambda a: visto.setdefault("sem", a.funcoes) or 0):
            qa.main()
        self.assertIsNone(visto["sem"])


if __name__ == "__main__":
    unittest.main()

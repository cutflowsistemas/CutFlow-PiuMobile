"""qa.py: recorte da mutação (por função, pelo diff, pelo cache), mapa de cobertura por teste e execução em paralelo."""

import argparse
import ast
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import qa
from importlib.util import find_spec

# ferramentas de desenvolvimento (requirements-dev.txt): sem elas, os testes que as usam são pulados
TEM_COVERAGE = find_spec("coverage") is not None
TEM_MUTMUT = find_spec("mutmut") is not None

SRC = "def a():\n    return 1\n\n\ndef b(x):\n    if x:\n        return 2\n    return 3\n"
# 1 X = 1 / 2 (vazia) / 3 class K: / 4 def m(self): / 5 return X / 6 (vazia) / 7 def f(y): / 8 for i in y: /
# 9 print(i) / 10 def g(): / 11 return 0 / 12 return y / 13 (vazia) / 14 def f(): / 15 return 9
SRC2 = ("X = 1\n\nclass K:\n    def m(self):\n        return X\n\ndef f(y):\n    for i in y:\n        print(i)\n"
        "    def g():\n        return 0\n    return y\n\ndef f():\n    return 9\n")


def args(**kw):
    base = dict(arquivos=[], tudo=False, funcoes=None, sem_cache=False, j=2, estrito=False)
    return argparse.Namespace(**{**base, **kw})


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
                mock.patch.object(qa, "cmd_mutate", lambda a: visto.setdefault("sem", (a.funcoes, a.tudo, a.sem_cache)) or 0):
            qa.main()
        self.assertEqual(visto["sem"], (None, False, False))
        with mock.patch.object(sys, "argv", ["qa.py", "mutate", "--tudo", "--sem-cache"]), \
                mock.patch.object(qa, "cmd_mutate", lambda a: visto.setdefault("tudo", (a.tudo, a.sem_cache)) or 0):
            qa.main()
        self.assertEqual(visto["tudo"], (True, True))

    def test_mutacao_usa_no_maximo_4_processos_por_padrao(self):
        """Com todos os núcleos, a mutação derrubava a máquina; testes e cobertura seguem usando quase todos."""
        def jota(cmd, nucleos, *extra):
            visto = []
            with mock.patch.object(qa.os, "cpu_count", return_value=nucleos), \
                    mock.patch.object(sys, "argv", ["qa.py", cmd, *extra]), \
                    mock.patch.object(qa, "cmd_" + cmd.replace("-", "_"), lambda a: visto.append(a.j) or 0):
                qa.main()
            return visto[0]

        for cmd in ("mutate", "mutate-js"):
            self.assertEqual([jota(cmd, n) for n in (None, 1, 2, 4, 5, 16)], [1, 1, 1, 3, 4, 4], cmd)
            self.assertEqual(jota(cmd, 16, "-j", "9"), 9, cmd)   # quem pede mais, leva
            self.assertEqual(jota(cmd, 16, "-j", "1"), 1, cmd)
        for cmd in ("unit", "cover", "all"):
            self.assertEqual([jota(cmd, n) for n in (None, 1, 4, 16)], [1, 1, 3, 15], cmd)

    def test_instrucoes_conta_so_o_cabecalho_dos_blocos(self):
        inst = qa._instrucoes(SRC2)
        self.assertEqual(inst[1], (1, 1))
        self.assertEqual(inst[3], (3, 3))                 # class: só o cabeçalho
        self.assertEqual(inst[5], (5, 5))
        self.assertEqual((inst[8], inst[9]), ((8, 8), (9, 9)))
        self.assertEqual(inst[12], (12, 12))
        self.assertNotIn(2, inst)
        multi = qa._instrucoes("def h(a,\n      b):\n    return (a +\n            b)\n")
        self.assertEqual((multi[1], multi[2], multi[3], multi[4]), ((1, 2), (1, 2), (3, 4), (3, 4)))

    def test_funcoes_com_nome_qualificado(self):
        f = qa._funcoes(SRC2)
        self.assertEqual(f[5], ("K.m", 4, 5))
        self.assertEqual(f[9], ("f", 7, 12))
        self.assertEqual(f[11], ("f.g", 10, 11))          # a mais interna
        self.assertEqual(f[15], ("f#2", 14, 15))          # nome repetido
        self.assertNotIn(1, f)
        self.assertNotIn(3, f)
        self.assertEqual(qa._funcoes("if X:\n    def z():\n        pass\n")[2], ("z", 2, 3))   # def dentro de if


class PeloDiff(unittest.TestCase):
    def test_so_as_instrucoes_mudadas(self):
        self.assertEqual(qa._linhas_do_diff(SRC2, "@@ -9 +9 @@\n-x\n+y\n"), {9})
        self.assertEqual(qa._linhas_do_diff(SRC2, "@@ -8,2 +8,2 @@\n"), {8, 9})
        self.assertEqual(qa._linhas_do_diff(SRC2, "@@ -1,0 +1,1 @@\n"), {1})                 # fora de função
        self.assertEqual(qa._linhas_do_diff(SRC2, "@@ -2 +2 @@\n"), set())                    # linha vazia
        self.assertEqual(qa._linhas_do_diff(SRC2, "@@ -5,3 +4,0 @@\n"), {4, 5})              # só remoção
        self.assertEqual(qa._linhas_do_diff(SRC2, "@@ -1 +1 @@\n@@ -20 +11 @@\n"), {1, 11})
        self.assertEqual(qa._linhas_do_diff(SRC2, ""), set())
        multi = "def h(a):\n    return (a +\n            1)\n"
        self.assertEqual(qa._linhas_do_diff(multi, "@@ -3 +3 @@\n"), {2, 3})                 # instrução de 2 linhas

    def test_hash_por_funcao(self):
        h1 = qa._hashes(SRC2, "t")
        self.assertEqual({k: v[:2] for k, v in h1.items()},
                         {"<módulo>": (1, 15), "K.m": (4, 5), "f": (7, 12), "f.g": (10, 11), "f#2": (14, 15)})
        h2 = qa._hashes(SRC2.replace("return 9", "return 8"), "t")
        self.assertEqual([k for k in h1 if h1[k][2] != h2[k][2]], ["<módulo>", "f#2"])
        h3 = qa._hashes(SRC2, "outro teste")
        self.assertTrue(all(h1[k][2] != h3[k][2] for k in h1))
        with mock.patch.object(qa, "CACHE_VERSAO", qa.CACHE_VERSAO + 1):
            self.assertNotEqual(qa._hashes(SRC2, "t")["f"][2], h1["f"][2])

    def test_linhas_alteradas(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        (tmp / "m.py").write_text(SRC2, encoding="utf-8")
        (tmp / "t.py").write_text("teste", encoding="utf-8")
        git, chamadas = {}, []

        def fake(*a):
            chamadas.append(a)
            return mock.Mock(returncode=git[a[0]], stdout=git.get("out", ""))

        with mock.patch.object(qa, "ROOT", tmp), mock.patch.object(qa, "_git", fake), \
                mock.patch.dict(qa.CRITICO, {"m.py": (["t.py"], None)}):
            git.update({"ls-files": 0, "diff": 0, "out": "@@ -9 +9 @@\n"})   # no Git: pelo diff
            self.assertEqual(qa._linhas_alteradas("m.py", {}), {9})
            self.assertEqual(chamadas, [("ls-files", "--error-unmatch", "m.py"), ("diff", "-U0", "HEAD", "--", "m.py")])
            git.update({"ls-files": 1, "check-ignore": 1})                    # novo, ainda não commitado
            self.assertEqual(qa._linhas_alteradas("m.py", {}), set(range(1, 16)))
            self.assertEqual(chamadas[-1], ("check-ignore", "-q", "m.py"))
            git["check-ignore"] = 0                                           # módulo local: pelo cache
            self.assertEqual(qa._linhas_alteradas("m.py", {}), set(range(1, 16)))
            hs = qa._hashes(SRC2, qa._h_testes(["t.py"]))
            cache = {k: {"hash": v[2]} for k, v in hs.items()}
            self.assertEqual(qa._linhas_alteradas("m.py", cache), set())
            cache["f.g"]["hash"] = "velho"
            self.assertEqual(qa._linhas_alteradas("m.py", cache), {10, 11})
            cache["f.g"] = cache["<módulo>"] = {"hash": "velho"}
            self.assertEqual(qa._linhas_alteradas("m.py", cache), {1, 2, 3, 6, 10, 11, 13})   # fora de função + f.g

    def test_escopo(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        (tmp / "mutacao-cache.json").write_text(json.dumps({"b.py": {"f": {"hash": "h"}}}), encoding="utf-8")
        vistos = []

        def alteradas(alvo, c):
            vistos.append((alvo, c))
            return {3} if alvo == "b.py" else set()

        with mock.patch.object(qa, "critico_existente", return_value=["a.py", "b.py"]), \
                mock.patch.object(qa, "_linhas_alteradas", side_effect=alteradas), mock.patch.object(qa, "OUT", tmp):
            self.assertEqual(qa._escopo(args()), [("b.py", {3})])
        self.assertEqual(vistos, [("a.py", {}), ("b.py", {"f": {"hash": "h"}})])          # cache de cada alvo
        with mock.patch.object(qa, "critico_existente", return_value=["licenca.py"]):
            (alvo, linhas), = qa._escopo(args(tudo=True))
        self.assertEqual((alvo, linhas), ("licenca.py", None))                # escopo crítico inteiro
        (alvo, linhas), = qa._escopo(args(arquivos=["server.py"], funcoes=["cdr_to_dxf"]))
        self.assertEqual(linhas, qa._linhas_das_funcoes((ROOT / "server.py").read_text(encoding="utf-8"), ["cdr_to_dxf"]))


@unittest.skipUnless(TEM_COVERAGE, "coverage não instalado (requirements-dev.txt)")
class MapaDeCobertura(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        (self.tmp / "alvo.py").write_text("x = 1\n", encoding="utf-8")
        (self.tmp / "t1.py").write_text("", encoding="utf-8")
        (self.tmp / "t2.py").write_text("", encoding="utf-8")
        self.banco = self.tmp / ".cov"

    def grava(self, por_contexto, arquivo="alvo.py"):
        from coverage import CoverageData
        d = CoverageData(basename=str(self.banco))
        for ctx, linhas in por_contexto.items():
            d.set_context(ctx)
            d.add_lines({str(self.tmp / arquivo): linhas})
        d.write()
        futuro = time.time() + 5
        os.utime(self.banco, (futuro, futuro))

    def test_quem_executa_cada_linha(self):
        self.grava({"t1.py": [1, 2], "t2.py": [2, 3], "outro.py": [4]})
        with mock.patch.object(qa, "ROOT", self.tmp):
            m = qa._quem_cobre(self.banco, "alvo.py", ["t1.py", "t2.py"])
        self.assertEqual(m, {1: {"t1.py"}, 2: {"t1.py", "t2.py"}, 3: {"t2.py"}, 4: set()})

    def test_sem_mapa_valido(self):
        with mock.patch.object(qa, "ROOT", self.tmp):
            self.assertIsNone(qa._quem_cobre(self.banco, "alvo.py", ["t1.py"]))          # não existe
            self.grava({"": [1]})
            self.assertIsNone(qa._quem_cobre(self.banco, "alvo.py", ["t1.py"]))          # sem contextos
            self.banco.unlink()
            self.grava({"t1.py": [1]}, arquivo="outro.py")
            self.assertIsNone(qa._quem_cobre(self.banco, "alvo.py", ["t1.py"]))          # alvo não medido
            self.banco.unlink()
            self.grava({"t1.py": [1]})
            self.assertEqual(qa._quem_cobre(self.banco, "alvo.py", ["t1.py"]), {1: {"t1.py"}})
            igual = self.banco.stat().st_mtime
            os.utime(self.tmp / "t1.py", (igual, igual))                                  # mesmo instante: vale
            self.assertEqual(qa._quem_cobre(self.banco, "alvo.py", ["t1.py"]), {1: {"t1.py"}})
            depois = self.banco.stat().st_mtime + 5
            os.utime(self.tmp / "t1.py", (depois, depois))                                # teste mudou depois
            self.assertIsNone(qa._quem_cobre(self.banco, "alvo.py", ["t1.py"]))
            os.utime(self.tmp / "t1.py", (0, 0))
            os.utime(self.tmp / "alvo.py", (depois, depois))                              # alvo mudou depois
            self.assertIsNone(qa._quem_cobre(self.banco, "alvo.py", ["t1.py"]))

    def test_mapa_usa_o_cover_em_dia_e_senao_mede(self):
        with mock.patch.object(qa, "OUT", self.tmp), mock.patch.object(qa, "_quem_cobre", return_value={1: {"t1.py"}}) as qc, \
                mock.patch.object(qa, "_roda_testes") as roda:
            self.assertEqual(qa._mapa("alvo.py", ["t1.py"], 2), ({1: {"t1.py"}}, False))
            qc.assert_called_once_with(self.tmp / ".coverage", "alvo.py", ["t1.py"])
            roda.assert_not_called()
            (self.tmp / "ultima-cobertura.json").write_text(json.dumps({"falhas": ["t1.py"]}), encoding="utf-8")
            roda.return_value = ["t1.py"]
            self.assertEqual(qa._mapa("alvo.py", ["t1.py"], 2), (None, True))           # falhou no cover: refaz
        velho = self.tmp / ".mut-sub_alvo.py.velho"
        velho.write_text("x")
        outro = self.tmp / ".mut-outro.py"
        outro.write_text("x")
        with mock.patch.object(qa, "OUT", self.tmp), mock.patch.object(qa, "_quem_cobre", side_effect=[None, {2: {"t2.py"}}]), \
                mock.patch.object(qa, "_roda_testes", return_value=[]) as roda, mock.patch.object(qa.subprocess, "run") as run:
            self.assertEqual(qa._mapa("sub/alvo.py", ["t1.py", "t2.py"], 3), ({2: {"t2.py"}}, False))
        banco = self.tmp / ".mut-sub_alvo.py"
        roda.assert_called_once_with(["t1.py", "t2.py"], 3, banco=banco)
        self.assertFalse(velho.exists())                                                 # resto da última vez apagado
        self.assertTrue(outro.exists())
        self.assertEqual(run.call_args.args[0], [qa.PY, "-m", "coverage", "combine", "-q", "--rcfile",
                                                 str(qa.ROOT / ".coveragerc")])
        self.assertEqual(run.call_args.kwargs["env"]["COVERAGE_FILE"], str(banco))
        with mock.patch.object(qa, "OUT", self.tmp), mock.patch.object(qa, "_quem_cobre", return_value=None), \
                mock.patch.object(qa, "_roda_testes", return_value=[]), mock.patch.object(qa.subprocess, "run"), \
                mock.patch("builtins.print") as pr:
            self.assertEqual(qa._mapa("alvo.py", ["t1.py", "t2.py"], 2), ({"*": {"t1.py", "t2.py"}}, False))
        pr.assert_called_once_with("alvo.py: sem dados de cobertura por teste; cada mutante roda todos os testes do alvo")

    def test_cobertura_de_verdade_por_arquivo_de_teste(self):
        """_roda_testes com banco + combine + _quem_cobre num projeto mínimo, sem simular o coverage."""
        (self.tmp / ".coveragerc").write_text("[run]\nbranch = True\n", encoding="utf-8")
        (self.tmp / "alvo.py").write_text("def um():\n    return 1\n\n\ndef dois():\n    return 2\n", encoding="utf-8")
        (self.tmp / "tests").mkdir()
        for nome, chama in (("test_um.py", "um"), ("test_dois.py", "dois")):
            (self.tmp / "tests" / nome).write_text(
                "import sys, unittest\nsys.path.insert(0, %r)\nimport alvo\n"
                "class T(unittest.TestCase):\n    def test(self):\n        alvo.%s()\n" % (str(self.tmp), chama),
                encoding="utf-8")
        testes = ["tests/test_um.py", "tests/test_dois.py"]
        with mock.patch.object(qa, "ROOT", self.tmp), mock.patch.object(qa, "OUT", self.tmp / ".qa"), \
                mock.patch("builtins.print"):
            mapa, falhou = qa._mapa("alvo.py", testes, 2)
        self.assertFalse(falhou)
        self.assertEqual({ln: mapa[ln] for ln in (1, 2, 5, 6)},
                         {1: set(testes), 2: {"tests/test_um.py"}, 5: set(testes), 6: {"tests/test_dois.py"}})


class Execucao(unittest.TestCase):
    def test_roda_em_paralelo_e_aponta_falhas(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        (tmp / "tests").mkdir()
        ok = "import unittest\nclass T(unittest.TestCase):\n    def test_a(self):\n        pass\n    def test_b(self):\n        pass\n"
        (tmp / "tests" / "test_ok.py").write_text(ok, encoding="utf-8")
        (tmp / "tests" / "test_ruim.py").write_text(ok.replace("pass\n    def", "self.fail('x')\n    def", 1), encoding="utf-8")
        (tmp / "tests" / "test_so.py").write_text(ok, encoding="utf-8")
        (tmp / ".qa").mkdir()                                                  # já existe: não pode quebrar
        (tmp / ".qa" / "tempos.json").write_text(json.dumps({"tests/test_ok.py": 1, "tests/test_ruim.py": 5}))
        with mock.patch.object(qa, "ROOT", tmp), mock.patch.object(qa, "OUT", tmp / ".qa"), \
                mock.patch.object(qa, "modulos", return_value=[]), \
                mock.patch.object(qa, "SERIAL", {"tests/test_so.py"}), mock.patch("builtins.print") as pr:
            testes = qa.arquivos_de_teste()
            self.assertEqual(testes, ["tests/test_ok.py", "tests/test_ruim.py", "tests/test_so.py"])
            self.assertEqual(qa._roda_testes(testes, 1), ["tests/test_ruim.py"])
        texto = (tmp / ".qa" / "tempos.json").read_text(encoding="utf-8")
        tempos = json.loads(texto)
        self.assertEqual(list(tempos), testes)                                # gravado em ordem
        self.assertTrue(all(isinstance(v, float) and v == round(v, 1) and 0 <= v < 60 for v in tempos.values()), tempos)
        linhas = [str(c.args[0]) for c in pr.call_args_list if c.args]
        res = [ln for ln in linhas if ln[:5] in ("ok   ", "FALHA")]
        # j=1: o mais lento da última vez primeiro; o SERIAL no fim
        self.assertEqual([ln[:5] + ln.split()[-3] for ln in res],
                         ["FALHA" + "tests/test_ruim.py", "ok   tests/test_ok.py", "ok   tests/test_so.py"])
        self.assertRegex(res[0], r"^FALHA +\d+\.\ds  tests/test_ruim\.py +2 testes$")
        falha = linhas[linhas.index(res[0]) + 1].splitlines()                 # saída só de quem falhou
        self.assertIn("FAIL: test_a (test_ruim.T.test_a)", falha)
        self.assertEqual(falha[-1], "FAILED (failures=1)")
        self.assertRegex(linhas[-1], r"^6 testes em 3 arquivos, \d+ s$")

    def test_escopo_critico_aponta_para_o_que_existe(self):
        """Nome errado na tabela CRITICO tiraria um arquivo, um teste ou uma função da mutação sem ninguém ver."""
        for alvo, (testes, funcoes) in qa.CRITICO.items():
            self.assertTrue((qa.ROOT / alvo).is_file(), alvo)
            self.assertTrue(testes, alvo)
            for t in testes:
                self.assertTrue(t.startswith(("tests/", "local/")) and (qa.ROOT / t).is_file(), (alvo, t))
            if funcoes is not None:
                arvore = ast.parse((qa.ROOT / alvo).read_text(encoding="utf-8"))
                nomes = {n.name for n in ast.walk(arvore) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
                self.assertTrue(funcoes, alvo)
                self.assertEqual(set(funcoes) - nomes, set(), alvo)
        self.assertIn("tests/test_rotas_backup_modulos.py", qa.CRITICO["server.py"][0])   # onde o backup da tela é testado
        self.assertTrue({"backup_agora", "backup_tick"} <= set(qa.CRITICO["server.py"][1]))

    def test_modulo_fiscal_inteiro_no_escopo_critico(self):
        """Arquivo novo ou renomeado do Fiscal não pode sair da cobertura e da mutação sem ninguém ver."""
        modulos = sorted(p.relative_to(qa.ROOT).as_posix() for p in (qa.ROOT / "local" / "fiscal").glob("*.py")
                         if not p.name.startswith("test_"))
        no_escopo = sorted(a for a in qa.CRITICO if a.startswith("local/fiscal/"))
        self.assertEqual(no_escopo, modulos)
        for alvo in no_escopo:
            testes, funcoes = qa.CRITICO[alvo]
            self.assertIsNone(funcoes, alvo)   # o arquivo inteiro
            self.assertTrue(testes, alvo)
            for t in testes:
                self.assertTrue(t.startswith("local/fiscal/test_") and (qa.ROOT / t).is_file(), (alvo, t))

    def test_js(self):
        with mock.patch.object(qa.shutil, "which", return_value=None):
            self.assertEqual(qa._js(), (1, ["js: node não encontrado"]))

        checados = []

        def run(cmd, **kw):
            if cmd[1] == "--check":
                checados.append(cmd[2])
                return mock.Mock(returncode=1 if cmd[2].endswith("app.js") else 0, stderr=" erro de sintaxe ")
            if cmd[1] == "tests/e2e_jsdom.js":
                raise qa.subprocess.TimeoutExpired(cmd, 1)
            ruim = cmd[1] == "tests/editor_e2e.js"
            return mock.Mock(returncode=0, stdout="PASS a\n" + ("FAIL b\n" if ruim else ""), stderr="")

        with mock.patch.object(qa.shutil, "which", return_value="node"), mock.patch.object(qa.subprocess, "run", run), \
                mock.patch.object(qa.subprocess, "call", return_value=0):
            code, linhas = qa._js()
        self.assertEqual(code, 1)
        self.assertEqual(linhas[0], "app.js: sintaxe\nerro de sintaxe")
        self.assertTrue(linhas[1].startswith("js: sintaxe de ") and linhas[1].endswith(" com erro"))
        self.assertIn("tests/e2e_jsdom.js: FALHOU (passou de %d s)" % qa.JS_TIMEOUT, linhas)
        self.assertIn("tests/editor_e2e.js: FALHOU (0) FAIL b", linhas)
        self.assertIn("tests/backup_ui_check.js: OK", linhas)
        for c in ("editor_ui_check", "producao_check", "modulos_locais_check", "demandas_check"):
            self.assertIn("tests/%s.js: OK" % c, linhas)
        telas = ["geomopt_check", "sketch_check", "backup_ui_check", "e2e_jsdom", "editor_ui_check", "editor_e2e",
                 "producao_check", "modulos_locais_check", "demandas_check", "fiscal_check", "monitoramento_check", "inventario_check"]
        rodados = [ln.split(":")[0] for ln in linhas if ln.startswith("tests/")]
        self.assertEqual(rodados, ["tests/%s.js" % c for c in telas])   # nenhum check de tela fica de fora
        self.assertTrue(all((qa.ROOT / f).is_file() for f in rodados), rodados)
        # tema.js (aplica o tema salvo antes do 1º paint) entra no lint junto com app.js e o geomopt:
        # sem isto, um erro de sintaxe nele passaria batido pelo "js: sintaxe" do qa.py.
        for nome in ("app.js", "tema.js", "geomopt.js", "geomopt.worker.js"):
            self.assertTrue(any(str(c).endswith(nome) for c in checados), nome)
        sintaxe = {Path(c).relative_to(qa.ROOT).as_posix() for c in checados}   # e os .js de desktop/, editor/ e dos módulos
        for nome in ("desktop/main.js", "editor/editor.js", "local/demandas/demandas.js"):
            self.assertIn(nome, sintaxe)
        with mock.patch.object(qa.shutil, "which", return_value="node"), \
                mock.patch.object(qa.subprocess, "run", return_value=mock.Mock(returncode=0, stdout="", stderr="")), \
                mock.patch.object(qa.subprocess, "call", return_value=1):                       # sem jsdom
            code, linhas = qa._js()
        self.assertEqual(code, 0)
        self.assertIn("js: jsdom não encontrado (NODE_PATH); checks de tela pulados", linhas)
        self.assertEqual(linhas[-1], "tests/sketch_check.js: OK")
        with mock.patch.object(qa, "_js", return_value=(3, ["a", "b"])), mock.patch("builtins.print") as pr:
            self.assertEqual(qa.cmd_js(args()), 3)
        pr.assert_called_once_with("a\nb")

    def test_unit(self):
        with mock.patch.object(qa, "_roda_testes", return_value=["tests/x.py"]) as roda, mock.patch("builtins.print") as pr:
            self.assertEqual(qa.cmd_unit(args(j=3)), 1)
        self.assertEqual(roda.call_args.args[1], 3)
        pr.assert_called_with("unit:", "FALHOU em tests/x.py")
        with mock.patch.object(qa, "_roda_testes", return_value=[]), mock.patch("builtins.print") as pr:
            self.assertEqual(qa.cmd_unit(args()), 0)
        pr.assert_called_with("unit:", "OK")

    def test_cover(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        out = tmp / ".qa"
        out.mkdir()
        (out / ".coverage.velho").write_text("x")
        files = {str(tmp / "a.py"): {"summary": {"covered_lines": 9, "num_statements": 10, "covered_branches": 1,
                                                 "num_branches": 4}},
                 str(tmp / "b.py"): {"summary": {"covered_lines": 7, "num_statements": 10}}}
        (out / "cobertura.json").write_text(json.dumps({"files": files}), encoding="utf-8")
        visto = {}

        def roda(testes, j, banco=None):
            visto["banco"] = banco
            visto["sobrou"] = list(out.glob(".coverage*"))
            return falhas

        for falhas, estrito, esperado in (([], False, 0), ([], True, 1), (["tests/t.py"], False, 1)):
            with mock.patch.object(qa, "ROOT", tmp), mock.patch.object(qa, "OUT", out), \
                    mock.patch.object(qa, "critico_existente", return_value=["a.py", "b.py", "c.py"]), \
                    mock.patch.object(qa, "arquivos_de_teste", return_value=["tests/t.py"]), \
                    mock.patch.object(qa, "_roda_testes", roda), mock.patch.object(qa, "run", return_value=0), \
                    mock.patch("builtins.print") as pr:
                self.assertEqual(qa.cmd_cover(args(estrito=estrito)), esperado)
            saida = "\n".join(" ".join(map(str, c.args)) for c in pr.call_args_list)
            self.assertEqual(visto, {"banco": out / ".coverage", "sobrou": []})              # banco velho apagado
            self.assertIn("  %-42s linhas  90.0%%  branches  25.0%%" % "a.py", saida)
            self.assertIn("  %-42s linhas  70.0%%  branches 100.0%%" % "b.py", saida)
            self.assertIn("  %-42s sem dados" % "c.py", saida)
            self.assertIn("cover: abaixo da meta: b.py, c.py", saida)
            self.assertEqual(json.loads((out / "ultima-cobertura.json").read_text(encoding="utf-8")), {"falhas": falhas})

    def test_all_roda_os_testes_uma_vez(self):
        with mock.patch.object(qa, "cmd_lint", return_value=0), mock.patch.object(qa, "_js", return_value=(1, ["js x", "js y"])), \
                mock.patch.object(qa, "_motor", return_value=(0, ["motor z"])), \
                mock.patch.object(qa, "cmd_cover", return_value=0) as cover, mock.patch.object(qa, "cmd_unit") as unit, \
                mock.patch("builtins.print") as pr:
            self.assertEqual(qa.cmd_all(args()), 1)
        unit.assert_not_called()
        cover.assert_called_once()
        pr.assert_called_once_with("js x\njs y\nmotor z")

    def test_all_falha_quando_o_motor_falha(self):
        with mock.patch.object(qa, "cmd_lint", return_value=0), mock.patch.object(qa, "_js", return_value=(0, [])), \
                mock.patch.object(qa, "_motor", return_value=(1, ["motor: FALHOU"])), \
                mock.patch.object(qa, "cmd_cover", return_value=0), mock.patch("builtins.print"):
            self.assertEqual(qa.cmd_all(args()), 1)


@unittest.skipUnless(TEM_MUTMUT, "mutmut não instalado (requirements-dev.txt)")
class Mutacao(unittest.TestCase):
    """cmd_mutate de ponta a ponta num projeto mínimo, com o mapa e o _testa simulados."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        (self.tmp / "alvo.py").write_text("def f(x):\n    return x + 1\n\n\ndef g():\n    return 2\n", encoding="utf-8")
        (self.tmp / "t.py").write_text("teste", encoding="utf-8")
        self.chamadas = []

    def roda(self, **kw):
        def testa(copia, ordem):
            self.chamadas.append(list(ordem))
            return False, 0.0, ordem[0]
        with mock.patch.object(qa, "ROOT", self.tmp), mock.patch.object(qa, "OUT", self.tmp / ".qa"), \
                mock.patch.dict(qa.CRITICO, {"alvo.py": (["t.py", "u.py"], None)}), \
                mock.patch.object(qa, "_copia", side_effect=lambda d: d.mkdir(parents=True) or d), \
                mock.patch.object(qa, "_mapa", return_value=({2: {"t.py"}}, False)), \
                mock.patch.object(qa, "_testa", side_effect=testa), mock.patch("builtins.print"):
            code = qa.cmd_mutate(args(arquivos=["alvo.py"], j=1, **kw))
        return code, json.loads((self.tmp / ".qa" / "mutacao-parcial.json").read_text(encoding="utf-8"))["alvo.py"]

    def test_linha_sem_teste_nem_roda_e_cache_reaproveita(self):
        code, r = self.roda()
        self.assertEqual(code, 1)                                             # g sem teste: nota abaixo da meta
        self.assertGreater(r["morto"], 0)
        self.assertGreater(r["sem_teste"], 0)
        self.assertEqual(r["do_cache"], 0)
        self.assertEqual(len(self.chamadas), r["morto"])                     # só os de f rodaram
        self.assertTrue(all(c == ["t.py"] for c in self.chamadas))            # só quem executa a linha
        self.assertTrue(all(s["linha"] == 6 and s["sem_teste"] for s in r["sobreviventes"]))
        self.assertAlmostEqual(r["pontuacao"], round(100 * r["morto"] / (r["morto"] + r["sem_teste"]), 1))
        n = len(self.chamadas)
        code2, r2 = self.roda()
        self.assertEqual((len(self.chamadas), r2["do_cache"]), (n, r["morto"] + r["sem_teste"]))
        self.assertEqual({k: r2[k] for k in ("morto", "sem_teste", "pontuacao")}, {k: r[k] for k in ("morto", "sem_teste", "pontuacao")})
        (self.tmp / "alvo.py").write_text("\n\ndef f(x):\n    return x + 1\n\n\ndef g():\n    return 3\n", encoding="utf-8")
        _, r3 = self.roda()                                                   # f só desceu 2 linhas: cache vale
        self.assertEqual(len(self.chamadas), n)
        self.assertEqual(r3["do_cache"], r["morto"])
        _, r4 = self.roda(sem_cache=True)
        self.assertEqual(r4["do_cache"], 0)

    def test_arquivo_fora_do_critico(self):
        with mock.patch("builtins.print"):
            self.assertEqual(qa.cmd_mutate(args(arquivos=["nao_existe.py"])), 2)


if __name__ == "__main__":
    unittest.main()

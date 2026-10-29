"""Editor de Peças no servidor: validação de sketch/params do produto (store.py) e módulo opcional (server.py).

Nada aqui toca em editor/ nem em data/: os arquivos do módulo são criados numa pasta temporária
apontada por server.ROOT, e os dados ficam em NEST_DATA temporário.
"""
import copy, http.client, json, os, sys, tempfile, threading, unittest
from unittest import mock
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ["NEST_DATA"] = tempfile.mkdtemp(prefix="nest-sketch-")
import store, server
from http.server import ThreadingHTTPServer


def sketch():
    return {
        "v": 1, "name": "Esboço1",
        "ents": [{"id": "p1", "t": "pt", "x": 0, "y": 0}, {"id": "p2", "t": "pt", "x": 600, "y": 0},
                 {"id": "p3", "t": "pt", "x": 600, "y": 400}, {"id": "p4", "t": "pt", "x": 300, "y": 200},
                 {"id": "l1", "t": "line", "a": "p1", "b": "p2"}, {"id": "l2", "t": "line", "a": "p2", "b": "p3", "aux": True},
                 {"id": "a1", "t": "arc", "c": "p4", "a": "p3", "b": "p1"}, {"id": "c1", "t": "circle", "c": "p4", "r": 20}],
        "cons": [{"id": "k1", "t": "horizontal", "e": ["l1"]}, {"id": "k2", "t": "fix", "e": ["p1"]}],
        "dims": [{"id": "d1", "name": "D1", "t": "hdist", "e": ["p1", "p2"], "expr": "L", "driven": False, "at": [300, -66]}],
        "feats": [{"id": "f1", "name": "Furação em linha1", "t": "holeRow", "on": True,
                   "p": {"n": "nFuros", "pitch": "32", "d": "5"}, "ref": ["l1"]}],
        "groups": [{"id": "g1", "t": "slot", "e": ["l1", "a1"]}],
    }


def product(**extra):
    part = {"id": 1, "name": "Lateral", "qty": 2, "rings": [[[0, 0], [600, 0], [600, 400], [0, 400]]],
            "w": 600, "h": 400, "A": 240000, "holes": 0, "sig": "60000|600|400|0", "sketch": sketch(), "geo": "a1b2c3d4"}
    doc = {"name": "Poltrona", "uid": 1, "files": [], "parts": [part],
           "params": [{"name": "L", "expr": "600", "desc": "largura"}, {"name": "nFuros", "expr": "floor((L - 74) / 32) + 1"}]}
    doc.update(extra)
    return doc


def fresh():
    d = Path(tempfile.mkdtemp(prefix="nest-sketch-"))
    os.environ["NEST_DATA"] = str(d)
    return d


class ValidateTests(unittest.TestCase):
    def setUp(self):
        self.d = fresh()

    def bad(self, doc, fragment):
        with self.assertRaises(ValueError) as cm:
            store.save_project("pr1", doc, "product")
        self.assertIn(fragment, str(cm.exception))
        self.assertFalse((self.d / "product_pr1.json").exists(), "recusa não pode gravar nada")

    def test_legacy_product_without_sketch_is_unchanged(self):
        doc = {"name": "Antigo", "uid": 1, "files": [], "parts": [{"id": 1, "rings": [[[0, 0], [1, 0], [1, 1]]], "qty": 1, "extra": {"x": 1}}]}
        store.save_project("pr1", doc, "product")
        back = store.load_project("pr1", "product")
        self.assertEqual({k: v for k, v in back.items() if k != "rev"}, doc)

    def test_valid_sketch_round_trip_and_unknown_fields_dropped(self):
        doc = product()
        doc["parts"][0]["sketch"]["ents"][0]["evil"] = "<script>"
        doc["parts"][0]["sketch"]["hack"] = {"a": 1}
        doc["params"][0]["admin"] = True
        store.save_project("pr1", doc, "product")
        back = store.load_project("pr1", "product")
        sk = back["parts"][0]["sketch"]
        self.assertNotIn("evil", sk["ents"][0])
        self.assertNotIn("hack", sk)
        self.assertNotIn("admin", back["params"][0])
        self.assertEqual(sk["dims"][0]["expr"], "L")
        self.assertEqual(sk["feats"][0]["p"]["n"], "nFuros")
        self.assertTrue(sk["ents"][5]["aux"])

    def test_project_kind_is_not_validated(self):
        store.save_project("p1", {"parts": [{"sketch": "qualquer"}]}, "project")  # encaixe não tem esboço: nada a conferir

    def test_non_finite_and_bool_numbers_rejected(self):
        for v in (float("nan"), float("inf"), -float("inf"), True, "10", 1e7):
            doc = product()
            doc["parts"][0]["sketch"]["ents"][0]["x"] = v
            self.bad(doc, "número finito")
        doc = product()
        doc["parts"][0]["sketch"]["ents"][7]["r"] = 0
        self.bad(doc, "raio")

    def test_duplicate_ids_rejected(self):
        doc = product()
        doc["parts"][0]["sketch"]["ents"].append({"id": "p1", "t": "pt", "x": 1, "y": 1})
        self.bad(doc, "repetido")
        doc = product()
        doc["parts"][0]["sketch"]["dims"].append({"id": "d2", "name": "d1", "t": "len", "e": ["l1"]})
        self.bad(doc, "nome repetido")

    def test_bad_references_and_types_rejected(self):
        cases = [
            (("ents", 4, "a"), "p999", "referência inexistente"),
            (("ents", 4, "a"), "l1", "referência inexistente"),   # linha liga pontos, não linhas
            (("cons", 0, "e"), ["zz"], "referência inexistente"),
            (("cons", 0, "t"), "teleport", "tipo desconhecido"),
            (("dims", 0, "t"), "volume", "tipo desconhecido"),
            (("feats", 0, "t"), "explode", "tipo desconhecido"),
            (("ents", 0, "t"), "bezier", "tipo desconhecido"),   # spline passou a valer (§9.1)
            (("feats", 0, "ref"), ["nada"], "referência inexistente"),
        ]
        for (lst, i, key), val, frag in cases:
            doc = product()
            doc["parts"][0]["sketch"][lst][i][key] = val
            self.bad(doc, frag)

    def test_limits(self):
        doc = product()
        doc["parts"][0]["sketch"]["ents"] = [{"id": "p%d" % i, "t": "pt", "x": i, "y": 0} for i in range(2001)]
        self.bad(doc, "no máximo 2000")
        doc = product()
        doc["parts"][0]["sketch"]["name"] = "x" * 61
        self.bad(doc, "Nome do esboço")
        doc = product()
        doc["parts"][0]["sketch"]["dims"][0]["expr"] = "30000"
        self.bad(doc, "20000")
        doc = product(params=[{"name": "P%d" % i, "expr": "1"} for i in range(201)])
        self.bad(doc, "no máximo 200")

    def test_large_sketch_rejected(self):
        doc = product()
        doc["parts"][0]["sketch"]["name"] = "Esboço1"
        doc["parts"][0]["sketch"]["junk"] = "x" * (2 * 1024 * 1024 + 10)  # campo desconhecido também conta no tamanho
        self.bad(doc, "2 MB")

    def test_nesting_rejected(self):
        deep = 0
        for _ in range(50):
            deep = [deep]
        doc = product()
        doc["parts"][0]["sketch"]["ents"][0]["x"] = deep
        self.bad(doc, "número finito")
        doc = product()
        doc["parts"][0]["sketch"]["dims"][0]["expr"] = "(" * 61 + "1" + ")" * 61
        self.bad(doc, "aninhamento")
        doc = product()
        doc["parts"][0]["sketch"]["dims"][0]["expr"] = "(L+1"
        self.bad(doc, "sem fechar")
        doc = product()
        doc["params"][1]["expr"] = "x" * 241
        self.bad(doc, "240")

    def test_params_names(self):
        for name in ("1L", "L-1", "", "a b", "x" * 61, None):
            self.bad(product(params=[{"name": name, "expr": "1"}]), "nome inválido")
        self.bad(product(params=[{"name": "L", "expr": "1"}, {"name": "l", "expr": "2"}]), "repetido")
        self.bad(product(params=[{"name": "L", "expr": 600}]), "expressão")

    def test_variants_and_origin(self):
        ok = product(variants=[{"id": "P", "name": "Poltrona P", "set": {"L": "520"}, "product": "pr2"}],
                     origin={"base": "pr0", "variant": "M", "baseRev": 3})
        store.save_project("pr1", ok, "product")
        back = store.load_project("pr1", "product")
        self.assertEqual(back["variants"][0]["set"], {"L": "520"})
        self.assertEqual(back["origin"]["baseRev"], 3)
        os.remove(self.d / "product_pr1.json")
        self.bad(product(variants=[{"id": "P", "name": "P", "set": {"Z": "1"}}]), "parâmetro inexistente")
        self.bad(product(variants=[{"id": "P", "name": "P", "set": {}, "product": "../x"}]), "Identificador")
        self.bad(product(origin={"base": "pr0", "variant": "M", "baseRev": True}), "revisão")
        self.bad(product(origin={"base": "pr0", "variant": "M", "baseRev": -1}), "revisão")

    def test_feature_names(self):
        doc = product()
        doc["parts"][0]["sketch"]["feats"][0]["names"] = {"n": "D1", "pitch": "Passo"}
        store.save_project("pr1", doc, "product")
        self.assertEqual(store.load_project("pr1", "product")["parts"][0]["sketch"]["feats"][0]["names"]["pitch"], "Passo")
        os.remove(self.d / "product_pr1.json")
        for names, frag in (({"zz": "D1"}, "inexistente"), ({"n": "D1", "d": "d1"}, "repetido"), ({"n": ""}, "nome de cota"),
                            ({"n": "x" * 61}, "nome de cota"), ({"n": "a\x01"}, "nome de cota"), ({"n": 5}, "nome de cota"), (["D1"], "inválidos")):
            doc = product()
            doc["parts"][0]["sketch"]["feats"][0]["names"] = names
            self.bad(doc, frag)

    def test_guides(self):
        doc = product()
        doc["parts"][0]["sketch"]["guides"] = [{"id": "g1", "o": "h", "at": 12.5, "x": 1}, {"id": "g2", "o": "v", "at": -20000}]
        store.save_project("pr1", doc, "product")
        self.assertEqual(store.load_project("pr1", "product")["parts"][0]["sketch"]["guides"],
                         [{"id": "g1", "o": "h", "at": 12.5}, {"id": "g2", "o": "v", "at": -20000}])
        os.remove(self.d / "product_pr1.json")
        for gs, frag in (([{"id": "g1", "o": "d", "at": 1}], "orientação"), ([{"id": "g1", "o": "h", "at": 1}] * 2, "repetido"),
                         ([{"id": "g1", "o": "h", "at": 20001}], "posição"), ([{"id": "g1", "o": "h", "at": float("nan")}], "posição"),
                         ([{"id": "g1", "o": "h"}], "posição"), ([{"id": "g%d" % i, "o": "h", "at": 1} for i in range(201)], "200"),
                         ({"g1": 1}, "lista")):
            doc = product()
            doc["parts"][0]["sketch"]["guides"] = gs
            self.bad(doc, frag)

    def test_geo_hash_format(self):
        doc = product()
        doc["parts"][0]["geo"] = "<b>"
        self.bad(doc, "hash")

    def test_conflict_and_bak(self):
        r1 = store.save_project("pr1", product(), "product")
        doc2 = product(name="Poltrona 2")
        r2 = store.save_project("pr1", dict(doc2, rev=r1), "product")
        path = self.d / "product_pr1.json"
        self.assertEqual(json.loads((path.with_name(path.name + ".bak")).read_text("utf-8"))["name"], "Poltrona")
        with self.assertRaises(store.Conflict):   # janela velha gravando com a rev antiga
            store.save_project("pr1", dict(product(name="velha"), rev=r1), "product")
        before, bak = path.read_bytes(), path.with_name(path.name + ".bak").read_bytes()
        bad = product()
        bad["parts"][0]["sketch"]["ents"][0]["x"] = float("nan")
        with self.assertRaises(ValueError):
            store.save_project("pr1", dict(bad, rev=r2), "product")
        self.assertEqual(path.read_bytes(), before, "recusa não muda o arquivo")
        self.assertEqual(path.with_name(path.name + ".bak").read_bytes(), bak, "nem a cópia .bak")
        self.assertEqual(store.load_project("pr1", "product")["name"], "Poltrona 2")


class SplineAndPatternTests(unittest.TestCase):
    """Contrato §9.1/9.2/9.3: spline, campos skip/dir do lpattern e parâmetros novos do espelho."""

    def bad(self, sk, fragment):
        with self.assertRaises(ValueError) as cm:
            store.validate_sketch(sk)
        self.assertIn(fragment, str(cm.exception))

    def with_spline(self, **s):
        sk = sketch()
        sk["ents"].append(dict({"id": "s1", "t": "spline", "p": ["p1", "p2", "p3"]}, **s))
        return sk

    def test_spline_open_and_closed_accepted(self):
        for closed in (False, True):
            out = store.validate_sketch(self.with_spline(closed=closed, cor="x"))
            self.assertEqual(out["ents"][-1], {"id": "s1", "t": "spline", "p": ["p1", "p2", "p3"], "closed": closed})
        out = store.validate_sketch(self.with_spline(p=["p1", "p2"], aux=True))
        self.assertEqual(out["ents"][-1], {"id": "s1", "t": "spline", "p": ["p1", "p2"], "aux": True})

    def test_pique_flag(self):
        """pq = pique (linha aberta fora do contorno): booleano, nunca junto com construção."""
        out = store.validate_sketch(self.with_spline(p=["p1", "p2"], pq=True))
        self.assertEqual(out["ents"][-1], {"id": "s1", "t": "spline", "p": ["p1", "p2"], "pq": True})
        out = store.validate_sketch(self.with_spline(p=["p1", "p2"], pq=False, aux=False))
        self.assertEqual(out["ents"][-1], {"id": "s1", "t": "spline", "p": ["p1", "p2"], "aux": False, "pq": False})
        for kw, msg in ((dict(pq=1), "Entidade s1: 'pq' deve ser verdadeiro ou falso."),
                        (dict(aux="sim"), "Entidade s1: 'aux' deve ser verdadeiro ou falso."),
                        (dict(aux=True, pq=True), "Entidade s1: pique não pode ser geometria de construção.")):
            with self.subTest(msg=msg), self.assertRaises(ValueError) as cm:
                store.validate_sketch(self.with_spline(**kw))
            self.assertEqual(str(cm.exception), msg)
            self.bad(self.with_spline(**kw), msg)   # gravação do produto recusa sem gravar

    def test_spline_rejected(self):
        self.bad(self.with_spline(p=["p1"]), "lista de 2 a 500")
        sk = sketch()
        sk["ents"] += [{"id": "q%d" % i, "t": "pt", "x": i, "y": 0} for i in range(501)]
        sk["ents"].append({"id": "s1", "t": "spline", "p": ["q%d" % i for i in range(501)]})
        self.bad(sk, "lista de 2 a 500")
        self.bad(self.with_spline(p=["p1", "l1"]), "referência inexistente")
        self.bad(self.with_spline(p=["p1", "p2", "p1"]), "ponto repetido")
        self.bad(self.with_spline(closed=1), "'closed' deve ser")
        self.bad(self.with_spline(p=["p1", "p2"], closed=True), "3 pontos ou mais")
        self.bad(self.with_spline(t="bezier"), "tipo desconhecido")

    def test_cons_dims_on_spline(self):
        # o solver recusa restrição/cota na entidade spline; nos pontos dela vale (§9.1)
        sk = self.with_spline()
        sk["cons"].append({"id": "k9", "t": "tangent", "e": ["l1", "s1"]})
        self.bad(sk, "Restrição k9: “tangent” não se aplica a spline")
        sk = self.with_spline()
        sk["dims"].append({"id": "d9", "name": "D9", "t": "len", "e": ["s1"], "expr": "100"})
        self.bad(sk, "Cota d9: “len” não se aplica a spline")
        sk = self.with_spline()
        sk["cons"].append({"id": "k9", "t": "coincident", "e": ["p3", "p4"]})
        sk["dims"].append({"id": "d9", "name": "D9", "t": "hdist", "e": ["p1", "p3"], "expr": "600"})
        out = store.validate_sketch(sk)
        self.assertEqual(out["cons"][-1]["e"], ["p3", "p4"])
        self.assertEqual(out["dims"][-1]["e"], ["p1", "p3"])

    def pattern(self, **f):
        sk = sketch()
        sk["feats"].append(dict({"id": "f2", "name": "Padrão1", "t": "lpattern",
                                 "p": {"n1": "3", "d1": "50", "ang1": "0", "n2": "2", "d2": "40", "ang2": "90",
                                       "total": "0", "seed": "1"}, "ref": ["f1"]}, **f))
        return sk

    def test_lpattern_skip_dir_accepted(self):
        out = store.validate_sketch(self.pattern(skip=[[1, 0], [2, 1]], dir=["l1", None], lixo=1))
        f = out["feats"][-1]
        self.assertEqual((f["skip"], f["dir"]), ([[1, 0], [2, 1]], ["l1", None]))
        self.assertNotIn("lixo", f)
        self.assertEqual(store.validate_sketch(self.pattern(dir=[]))["feats"][-1]["dir"], [])

    def test_lpattern_skip_dir_rejected(self):
        self.bad(self.pattern(skip=[[500, 0]]), "'skip' espera pares")
        self.bad(self.pattern(skip=[[0, 0]]), "'skip' espera pares")
        self.bad(self.pattern(skip=[[1, True]]), "'skip' espera pares")
        self.bad(self.pattern(skip=[[i % 499 + 1, 0] for i in range(501)]), "no máximo 500")
        self.bad(self.pattern(dir=["c1"]), "linha existente")
        self.bad(self.pattern(dir=["l1", None, None]), "no máximo 2")

    def test_mirror_expressions(self):
        sk = sketch()
        sk["feats"].append({"id": "f2", "name": "Espelho1", "t": "mirror", "p": {"am": "2", "ax": "L / 2", "ay": "0"},
                            "ref": ["f1"], "skip": [[1, 0]]})
        f = store.validate_sketch(sk)["feats"][-1]
        self.assertEqual(f["p"], {"am": "2", "ax": "L / 2", "ay": "0"})
        self.assertNotIn("skip", f)   # skip só vale para lpattern


class SrcAndLibraryTests(unittest.TestCase):
    def setUp(self):
        self.d = fresh()

    SRC = [["L", 0, 0, 600, 0], ["A", 300, 300, 30, 0, 90], ["C", 300, 200, 20],
           ["P", 1, [0, 0, 0, 600, 0, 1, 600, 400, 0]], ["L", 1, 1, 2, 2, "REBAIXO_5"]]

    def test_src_round_trip(self):
        doc = product()
        doc["parts"][0]["src"] = copy.deepcopy(self.SRC)
        store.save_project("pr1", doc, "product")
        self.assertEqual(store.load_project("pr1", "product")["parts"][0]["src"], self.SRC)

    def test_src_rejected(self):
        bad = [["X", 1, 2], ["L", 0, 0, 1], ["L", 0, 0, 1, float("nan")], ["C", 0, 0, 0], ["A", 0, 0, -1, 0, 90],
               ["P", 2, [0, 0, 0, 1, 1, 0]], ["P", 1, [0, 0, 0, 1]], ["P", True, [0, 0, 0, 1, 1, 0]],
               ["L", 0, 0, 1, 1, "a\x01b"], ["L", 0, 0, 1, 1, 7], "L", ["L", True, 0, 1, 1]]
        for e in bad:
            doc = product()
            doc["parts"][0]["src"] = [e]
            with self.assertRaises(ValueError, msg=repr(e)):
                store.save_project("pr1", doc, "product")
        doc = product()
        doc["parts"][0]["src"] = [["C", 0, 0, 1]] * 20001
        with self.assertRaises(ValueError):
            store.save_project("pr1", doc, "product")
        self.assertFalse((self.d / "product_pr1.json").exists())

    def test_library_part(self):
        part = dict(product()["parts"][0], src=self.SRC)
        store.save_project("pm1", {"name": "Pé", "part": part, "evil": 1, "rev": 0}, "part")
        back = store.load_project("pm1", "part")
        self.assertEqual(set(back) - {"rev"}, {"name", "part"})
        self.assertEqual(back["part"]["sketch"]["name"], "Esboço1")
        for doc, frag in (({"name": "", "part": part}, "Nome"), ({"name": "x", "part": {"rings": []}}, "contorno"),
                          ({"name": "x", "part": {"rings": [[[0, 0], [1, 0], [1, float("inf")]]]}}, "finito"),
                          ({"name": "x", "part": dict(part, src=[["Z"]])}, "origem")):
            with self.assertRaises(ValueError) as cm:
                store.save_project("pm2", doc, "part")
            self.assertIn(frag, str(cm.exception))
        self.assertFalse((self.d / "part_pm2.json").exists())
        self.assertTrue(store.delete_project("pm1", "part").startswith("part_pm1.json.excluido-"))

    def test_library_index_in_store(self):
        doc = store.load()
        self.assertEqual(doc["library"], [])
        store.save({"library": [{"id": "pm1", "name": "Pé"}]}, doc["rev"])
        self.assertEqual(store.load()["library"][0]["id"], "pm1")
        with self.assertRaises(ValueError):
            store.save({"library": {}}, store.load()["rev"])


class ReviewFixTests(unittest.TestCase):
    """Achados do revisor (rodada 5)."""
    def setUp(self):
        self.d = fresh()

    def bad(self, doc, fragment, kind="product", pid="pr1"):
        with self.assertRaises(ValueError) as cm:
            store.save_project(pid, doc, kind)
        self.assertIn(fragment, str(cm.exception))

    def test_names_used_in_expressions(self):
        for ch in '"@;':
            doc = product()
            doc["parts"][0]["sketch"]["dims"][0]["name"] = "D" + ch + "1"
            self.bad(doc, "não use")
            doc = product()
            doc["parts"][0]["sketch"]["feats"][0]["name"] = "Fur" + ch
            self.bad(doc, "não use")
            doc = product()
            doc["parts"][0]["sketch"]["feats"][0]["names"] = {"n": "X" + ch}
            self.bad(doc, "não use")

    def test_reserved_param_names(self):
        for name in ("__proto__", "constructor", "prototype", "Pi", "PI", "MAX", "min", "Round", "floor", "ceil", "abs",
                     "sqrt", "sin", "cos", "tan", "int", "sgn", "IIF"):
            self.bad(product(params=[{"name": name, "expr": "1"}]), "reservado")
        store.save_project("pr1", product(params=[{"name": "pino", "expr": "1"}]), "product")

    def test_angle_literal_and_required_expr(self):
        for val in ("0", "360.5", "-10", "nan"):
            doc = product()
            doc["parts"][0]["sketch"]["dims"].append({"id": "d2", "name": "A1", "t": "angle", "e": ["l1", "l2"], "expr": val})
            self.bad(doc, "ângulo")
        doc = product()
        doc["parts"][0]["sketch"]["dims"].append({"id": "d2", "name": "A1", "t": "arcangle", "e": ["a1"], "expr": "360"})
        doc["parts"][0]["sketch"]["dims"].append({"id": "d3", "name": "M1", "t": "len", "e": ["l1"], "driven": True})
        store.save_project("pr1", doc, "product")   # 360 vale; cota de referência sem expr vale
        os.remove(self.d / "product_pr1.json")
        for extra in ({}, {"driven": False}):
            doc = product()
            doc["parts"][0]["sketch"]["dims"].append(dict({"id": "d2", "name": "M1", "t": "len", "e": ["l1"]}, **extra))
            self.bad(doc, "precisa de valor")

    def test_ids_unique_across_ents_groups_feats(self):
        doc = product()
        doc["parts"][0]["sketch"]["feats"][0]["id"] = "l1"
        self.bad(doc, "entre entidades, grupos e recursos")
        doc = product()
        doc["parts"][0]["sketch"]["groups"][0]["id"] = "f1"
        self.bad(doc, "entre entidades, grupos e recursos")

    def test_src_poly_flag_is_int(self):
        for flag in (1.0, True, "1"):
            doc = product()
            doc["parts"][0]["src"] = [["P", flag, [0, 0, 0, 1, 1, 0]]]
            self.bad(doc, "0 ou 1")

    def test_library_whitelist_and_rev(self):
        part = dict(product()["parts"][0], qty=9, mat="MDF", evil={"x": 1})
        r1 = store.save_project("pm1", {"name": "Pé", "part": part}, "part")
        back = store.load_project("pm1", "part")["part"]
        self.assertEqual(set(back), {"rings", "w", "h", "A", "holes", "sketch", "geo", "name"})
        r2 = store.save_project("pm1", {"name": "Pé 2", "part": part, "rev": r1}, "part")
        with self.assertRaises(store.Conflict):
            store.save_project("pm1", {"name": "velho", "part": part, "rev": r1}, "part")
        self.assertEqual(store.load_project("pm1", "part")["name"], "Pé 2")
        self.assertEqual(r2, r1 + 1)

    def test_store_library_index_validated(self):
        rev = store.load()["rev"]
        for lib in ([{"id": "../x", "name": "a"}], [{"id": "pm1", "name": ""}], [{"id": "pm1", "name": "x" * 121}], ["pm1"],
                    [{"id": "pm1"}]):
            with self.assertRaises(ValueError, msg=repr(lib)):
                store.save({"library": lib}, rev)
        store.save({"library": [{"id": "pm1", "name": "Pé", "createdAt": "x"}]}, rev)

    def test_project_drops_sketch(self):
        store.save_project("p1", {"parts": [{"id": 1, "rings": [], "sketch": {"v": 1}, "src": [1], "guides": [], "qty": 2}, "x"]}, "project")
        parts = store.load_project("p1")["parts"]
        self.assertEqual(parts[0], {"id": 1, "rings": [], "qty": 2})

    def test_params_unknown_and_cycles(self):
        cases = [([{"name": "a", "expr": "b + 1"}, {"name": "b", "expr": "a * 2"}], "circular a → b → a"),
                 ([{"name": "a", "expr": "naoexiste * 2"}], "desconhecido naoexiste"),
                 ([{"name": "a", "expr": "a + 1"}], "circular a → a"),
                 ([{"name": "a", "expr": "1"}, {"name": "b", "expr": "c"}, {"name": "c", "expr": "max(b; a)"}], "circular b → c → b")]
        for ps, frag in cases:
            self.bad(product(params=ps), frag)
        ok = [{"name": "L", "expr": "600"}, {"name": "W", "expr": "max(l; 2) + \"D1@Esboço1\" * pi + 1e3 + 2,5"},
              {"name": "n", "expr": "floor((L - 74) / 32) + 1 + min(W, 3)"}]
        store.save_project("pr1", product(params=ok), "product")   # funções, pi, cotas entre aspas e números não são nomes
        os.remove(self.d / "product_pr1.json")
        self.bad(product(params=ok, variants=[{"id": "P", "name": "P", "set": {"L": "n * 2"}}]), "Variante P: referência circular")
        self.bad(product(params=ok, variants=[{"id": "P", "name": "P", "set": {"L": "zz"}}]), "desconhecido zz")
        self.bad(product(params=[{"name": "a", "expr": "min"}]), "desconhecido min")   # função sem ( é nome

    def test_deleted_doc_does_not_come_back_from_bak(self):
        store.save_project("pr1", product(), "product")
        store.save_project("pr1", product(name="B"), "product")   # agora há .bak
        store.delete_project("pr1", "product")
        doc = store.load_project("pr1", "product")
        self.assertEqual(doc["rev"], 0)
        self.assertNotIn("name", doc)
        self.assertFalse((self.d / "product_pr1.json").exists())


class SheetSketchTests(unittest.TestCase):
    """Chapa desenhada no editor de peças: settings.sheets[].sketch tem a mesma validação do produto."""
    def setUp(self):
        self.d = fresh()

    def test_sheet_sketch_validated(self):
        sh = {"id": "sh1", "name": "Chapa", "outline": [[0, 0], [10, 0], [10, 10]], "holes": [], "sketch": sketch(), "params": [{"name": "L", "expr": "600"}]}
        r = store.save({"settings": {"sheets": [sh]}}, 0)
        self.assertEqual(r["rev"], 1)
        bad = dict(sh, sketch={**sketch(), "ents": [{"id": "p1", "t": "pt", "x": float("nan"), "y": 0}]})
        with self.assertRaises(ValueError):
            store.save({"settings": {"sheets": [bad]}}, 1)
        with self.assertRaises(ValueError):
            store.save({"settings": {"sheets": [dict(sh, params=[{"name": "a", "expr": "a + 1"}])]}}, 1)


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        self.d = fresh()

    def req(self, method, path, body=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            h = {"Host": "127.0.0.1:%d" % self.port}
            if body is not None:
                h["Content-Length"] = str(len(body))
            c.request(method, path, body=body, headers=h)
            r = c.getresponse()
            return r.status, r.headers, r.read()
        finally:
            c.close()

    def fake_root(self):
        """Cópia mínima do programa com o módulo do editor (arquivos falsos) numa pasta temporária."""
        root = Path(tempfile.mkdtemp(prefix="nest-root-"))
        (root / "editor").mkdir()
        for name in ("editor.js", "editor.css", "sketch.js", "esboco.js", "esboco_bg.wasm", "segredo.txt", "notas.md", "esboco.d.ts"):
            (root / "editor" / name).write_bytes(b"\0asm" if name.endswith(".wasm") else ("/* %s */" % name).encode())
        return root

    def test_module_off_without_files(self):
        with mock.patch.object(server, "ROOT", Path(tempfile.mkdtemp(prefix="nest-root-"))):
            st, _, body = self.req("GET", "/api/modules")
            self.assertFalse(json.loads(body)["editor"])
            self.assertEqual(self.req("GET", "/editor/editor.js")[0], 404)

    def test_module_files_whitelist_and_types(self):
        root = self.fake_root()
        with mock.patch.object(server, "ROOT", root):
            self.assertTrue(json.loads(self.req("GET", "/api/modules")[2])["editor"])
            want = {"/editor/editor.js": "text/javascript", "/editor/sketch.js": "text/javascript", "/editor/esboco.js": "text/javascript",
                    "/editor/editor.css": "text/css", "/editor/esboco_bg.wasm": "application/wasm"}
            for p, ctype in want.items():
                st, h, _ = self.req("GET", p)
                self.assertEqual(st, 200, p)
                self.assertEqual(h.get("Content-Type").split(";")[0], ctype, p)
                self.assertEqual(h.get("X-Content-Type-Options"), "nosniff")
            for p in ("/editor/segredo.txt", "/editor/notas.md", "/editor/esboco.d.ts", "/editor/", "/editor",
                      "/editor/%65ditor.js", "/editor/../server.py", "/editor/editor.js/../segredo.txt", "/EDITOR/editor.js"):
                self.assertEqual(self.req("GET", p)[0], 404, p)
            (root / "editor" / "editor.js").unlink()   # sem o editor.js o módulo inteiro some
            self.assertFalse(json.loads(self.req("GET", "/api/modules")[2])["editor"])
            self.assertEqual(self.req("GET", "/editor/esboco_bg.wasm")[0], 404)

    def test_library_route(self):
        part = product()["parts"][0]
        self.assertEqual(self.post("/api/part/pm9", json.dumps({"name": "Pé", "part": part}).encode())[0], 200)
        self.assertEqual(json.loads(self.req("GET", "/api/part/pm9")[2])["name"], "Pé")
        st, _, body = self.post("/api/part/pm8", json.dumps({"name": "Pé", "part": {"rings": "x"}}).encode())
        self.assertEqual(st, 400)
        self.assertIn("contorno", body.decode("utf-8"))
        self.assertEqual(self.post("/api/part/pm9/delete", b"{}")[0], 200)
        self.assertEqual(self.post("/api/part/..%2Fx", b"{}")[0], 400)

    def test_csp_allows_wasm_only(self):
        csp = self.req("GET", "/api/modules")[1].get("Content-Security-Policy")
        script = next(d for d in csp.split(";") if d.strip().startswith("script-src")).split()
        self.assertIn("'wasm-unsafe-eval'", script)
        self.assertNotIn("'unsafe-eval'", script)
        self.assertNotIn("'unsafe-inline'", script)

    def post(self, path, raw):
        return self.req("POST", path, raw)

    def test_http_validation_conflict_and_nesting(self):
        st, _, body = self.post("/api/product/pr1", json.dumps(product()).encode())
        self.assertEqual(st, 200, body)
        rev = json.loads(body)["rev"]
        raw = json.dumps(product()).replace('"x": 600', '"x": NaN', 1).encode()   # o json do Python aceitaria NaN
        st, _, body = self.post("/api/product/pr1", raw)
        self.assertEqual(st, 400)
        self.assertIn("número finito", body.decode("utf-8"))
        st, _, body = self.post("/api/product/pr1", json.dumps(dict(product(name="B"), rev=rev)).encode())
        self.assertEqual(st, 200)
        st, _, body = self.post("/api/product/pr1", json.dumps(dict(product(name="C"), rev=rev)).encode())
        self.assertEqual(st, 409)   # outra janela gravou antes: recarregar, nunca sobrescrever
        self.assertEqual(json.loads(self.req("GET", "/api/product/pr1")[2])["name"], "B")
        deep = ("[" * 100000 + "]" * 100000).encode()
        st, _, body = self.post("/api/product/pr1", b'{"parts":' + deep + b"}")
        self.assertEqual(st, 400)
        self.assertEqual(json.loads(self.req("GET", "/api/product/pr1")[2])["name"], "B")


if __name__ == "__main__":
    unittest.main()

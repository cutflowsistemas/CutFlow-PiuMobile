"""Corte comum: peças iguais viram blocos (par 180° encostado, linhas e colunas) e voltam
desmontadas. Dentro do bloco a distância é 0 (laser/faca) ou o diâmetro da fresa; entre blocos
e peças soltas, o espaço pedido. O desmonte é conferido em todos os giros e com espelho."""
import collections, itertools, os, sys, unittest
from pathlib import Path
sys.path.insert(0, os.environ.get("NEST_SRC") or str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine, nest
from test_part_gap import poly_dist

TRAP = [[[0, 0], [60, 0], [50, 40], [10, 40]]]
TILT = [[list(p) for p in r] for r in nest.transform([[[0, 0], [80, 0], [80, 20], [0, 20]]], 23, False)[0]]
SHAPES = {"T": TRAP, "R": TILT}


def items():
    return ([{"id": "T", "rings": TRAP, "area": 2000, "mirror": False, "rot": "free", "gid": ""}] * 25
            + [{"id": "R", "rings": TILT, "area": 1600, "mirror": False, "rot": "free", "gid": ""}] * 9)


def pts(rings, q):
    return sorted((round(x + q["x"], 4), round(y + q["y"], 4)) for r in nest.transform(rings, q["a"], q["mi"])[0] for x, y in r)


class ExplodeTests(unittest.TestCase):
    def test_members_match_block_in_any_turn(self):
        p = {"seconds": 1, "gap": 4, "mar": 5, "rot": -1, "cs": 2, "common": {"mode": "fresa", "d": 6},
             "groups": {"G": {"w": 500, "h": 300, "items": items()}}}
        pb, explode = engine.blocks(p)
        blk = {it["id"]: it["rings"] for it in pb["groups"]["G"]["items"] if it["id"].startswith("blk:")}
        self.assertTrue(blk)
        for bid, rings in blk.items():
            for a, mi in itertools.product((0.0, 90.0, 180.0, 270.0, 33.0), (0, 1)):
                q = {"id": bid, "a": a, "mi": mi, "x": 17.0, "y": 29.0}
                out = explode.group("G", {"sheets": [[q]], "fail": [], "fail_why": []})["sheets"][0]
                got = sorted(pt for m in out for pt in pts(SHAPES[m["id"]], m))
                self.assertEqual(len(got), len(pts(rings, q)))
                for (x1, y1), (x2, y2) in zip(got, pts(rings, q)):
                    self.assertAlmostEqual(x1, x2, delta=1e-6)
                    self.assertAlmostEqual(y1, y2, delta=1e-6)


class CommonCutTests(unittest.TestCase):
    def run_case(self, motor, mode, d):
        p = {"seconds": 1.5, "gap": 4, "mar": 5, "rot": -1, "cs": 2, "workers": 2, "common": {"mode": mode, "d": d},
             "groups": {"G": {"w": 500, "h": 300, "items": items()}}}
        res = engine.nest_all(p, workers=2, motor=motor)["G"]
        polys = [(m, [[(x + m["x"], y + m["y"]) for x, y in r] for r in nest.transform(SHAPES[m["id"]], m["a"], m["mi"])[0]])
                 for s in res["sheets"] for m in s]
        self.assertEqual(collections.Counter(m["id"] for m, _ in polys), {"T": 25, "R": 9})
        self.assertTrue(any(m.get("blk") for m, _ in polys))
        inside = [poly_dist(a, b) for (ma, a), (mb, b) in itertools.combinations(polys, 2) if ma.get("blk") and ma.get("blk") == mb.get("blk")]
        across = [poly_dist(a, b) for (ma, a), (mb, b) in itertools.combinations(polys, 2) if not (ma.get("blk") and ma.get("blk") == mb.get("blk"))]
        self.assertAlmostEqual(min(inside), d, delta=0.05)
        self.assertGreaterEqual(min(across), 4 - 0.05)

    def check(self, motor):
        for mode, d in (("laser", 0), ("fresa", 6)):
            with self.subTest(mode=mode):
                self.run_case(motor, mode, d)

    def test_python(self):
        self.check("python")

    @unittest.skipUnless(engine.find_motor(), "motor compilado ausente")
    def test_rust(self):
        self.check("rust")


if __name__ == "__main__":
    unittest.main()

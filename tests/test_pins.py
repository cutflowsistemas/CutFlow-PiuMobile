"""Fixar e reencaixar o resto: peças fixadas ficam na chapa e no lugar delas, o resto encaixa
em volta com a folga exata, nos dois motores e com o canto de início trocado."""
import itertools, os, sys, unittest
from pathlib import Path
sys.path.insert(0, os.environ.get("NEST_SRC") or str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine, nest
from test_part_gap import poly_dist

R = [[[0, 0], [60, 0], [60, 40], [0, 40]]]


def pin(sheet, x, y):
    return {"sheet": sheet, "gap": 4, "rings": [[[x + a, y + b] for a, b in r] for r in R],
            "place": {"id": "F", "a": 0, "mi": 0, "x": x, "y": y, "fix": 1}}


class PinTests(unittest.TestCase):
    def run_case(self, motor, start):
        items = [{"id": "r", "rings": R, "area": 2400, "mirror": False, "rot": "0", "gid": ""}] * 20
        p = {"seconds": 1, "gap": 4, "mar": 5, "rot": 0, "cs": 2, "workers": 2, "start": start,
             "groups": {"G": {"w": 300, "h": 200, "items": items, "fixed": [pin(0, 120, 80), pin(2, 10, 10)]}}}
        res = engine.nest_all(p, workers=2, motor=motor)["G"]
        sheets = res["sheets"]
        self.assertGreaterEqual(len(sheets), 3)   # a chapa 2 existe por causa da fixa
        self.assertEqual([(q["x"], q["y"]) for q in sheets[0] if q.get("fix")], [(120, 80)])
        self.assertEqual([(q["x"], q["y"]) for q in sheets[2] if q.get("fix")], [(10, 10)])
        self.assertEqual(sum(1 for s in sheets for q in s if q["id"] == "r"), 20)
        self.assertGreater(sum(1 for q in sheets[1] if q["id"] == "r"), 0)   # chapa do meio usada antes de abrir outra
        for s in sheets:
            polys = [[[(x + q["x"], y + q["y"]) for x, y in r] for r in nest.transform(R, q["a"], q["mi"])[0]] for q in s]
            if len(polys) > 1:
                self.assertGreaterEqual(min(poly_dist(a, b) for a, b in itertools.combinations(polys, 2)), 4 - 0.05)

    def check(self, motor):
        for start in ("bl", "tr"):
            with self.subTest(start=start):
                self.run_case(motor, start)

    def test_python(self):
        self.check("python")

    @unittest.skipUnless(engine.find_motor(), "motor compilado ausente")
    def test_rust(self):
        self.check("rust")


if __name__ == "__main__":
    unittest.main()

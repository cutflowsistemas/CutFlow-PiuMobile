"""Chapa desenhada: contorno em L com recorte. Nos dois motores, nenhuma peça sai do contorno
nem entra no recorte, a distância até eles é a margem e a folga entre peças continua exata,
também com o canto de início trocado."""
import itertools, os, sys, unittest
from pathlib import Path
sys.path.insert(0, os.environ.get("NEST_SRC") or str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine, nest
from test_part_gap import poly_dist

OUT = [[0, 0], [400, 0], [400, 150], [200, 150], [200, 300], [0, 300]]
HOLE = [[60, 60], [100, 60], [100, 100], [60, 100]]
RECT = [[[0, 0], [50, 0], [50, 30], [0, 30]]]


def inside(q, ring):
    c = False
    for i in range(len(ring)):
        a, b = ring[i], ring[(i + 1) % len(ring)]
        if (a[1] > q[1]) != (b[1] > q[1]) and q[0] < a[0] + (q[1] - a[1]) / (b[1] - a[1]) * (b[0] - a[0]):
            c = not c
    return c


class ShapeTests(unittest.TestCase):
    def run_case(self, motor, start, d):
        items = [{"id": "r", "rings": RECT, "area": 1500, "mirror": False, "rot": "free", "gid": ""}] * 40
        payload = {"seconds": 1.5, "gap": 3, "mar": 5, "rot": -1, "cs": 2, "workers": 2, "start": start, "dir": d,
                   "groups": {"G": {"w": 400, "h": 300, "shape": {"outline": OUT, "holes": [HOLE]}, "items": items}}}
        res = engine.nest_all(payload, workers=2, motor=motor)["G"]
        self.assertTrue(res["gap_ok"])
        for sheet in res["sheets"]:
            polys = []
            for q in sheet:
                rings = nest.transform(RECT, q["a"], q["mi"])[0]
                P = [[(x + q["x"], y + q["y"]) for x, y in r] for r in rings]
                for v in P[0]:
                    self.assertTrue(inside(v, OUT) and not inside(v, HOLE), v)
                self.assertGreaterEqual(poly_dist(P, [[tuple(p) for p in OUT]]), 5 - 0.05)
                self.assertGreaterEqual(poly_dist(P, [[tuple(p) for p in HOLE]]), 5 - 0.05)
                polys.append(P)
            if len(polys) > 1:
                self.assertGreaterEqual(min(poly_dist(a, b) for a, b in itertools.combinations(polys, 2)), 3 - 0.05)

    def check(self, motor):
        for start, d in (("bl", "col"), ("tr", "row")):
            with self.subTest(start=start, dir=d):
                self.run_case(motor, start, d)

    def test_python(self):
        self.check("python")

    @unittest.skipUnless(engine.find_motor(), "motor compilado ausente")
    def test_rust(self):
        self.check("rust")


if __name__ == "__main__":
    unittest.main()

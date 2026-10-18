"""Espaço entre peças e margem da chapa por peça, nos dois motores (Rust e Python)."""
import itertools, math, os, sys, unittest
from pathlib import Path
sys.path.insert(0, os.environ.get("NEST_SRC") or str(Path(__file__).resolve().parents[1]))
import engine, nest

RECT = [[[0, 0], [30, 0], [30, 20], [0, 20]]]


def item(i, **kw):
    return dict({"id": "p%d" % i, "rings": RECT, "area": 600, "mirror": False, "rot": "0", "gid": ""}, **kw)


def boxes(res):
    out = {}
    for sheet in res["G"]["sheets"]:
        for q in sheet:
            out.setdefault(q["id"], []).append((q["x"], q["y"], q["x"] + 30, q["y"] + 20))
    return out


def gap(a, b):
    return max(b[0] - a[2], a[0] - b[2], b[1] - a[3], a[1] - b[3])


class PartGapTests(unittest.TestCase):
    def run_engine(self, motor):
        items = [item(0, mar=25), item(1, gap=15), item(1, gap=15)] + [item(k) for k in range(2, 8)]
        payload = {"seconds": 2, "gap": 2, "mar": 3, "rot": 0, "cs": 1, "workers": 1,
                   "groups": {"G": {"w": 400, "h": 120, "items": items}}}
        return boxes(engine.nest_all(payload, workers=1, motor=motor))

    def check(self, b):
        all_boxes = [(k, x) for k, v in b.items() for x in v]
        self.assertEqual(len(all_boxes), 9)
        a = b["p0"][0]
        self.assertGreaterEqual(min(a[0], a[1], 400 - a[2], 120 - a[3]), 25 - 1e-6)        # margem própria
        for k, x in all_boxes:
            self.assertGreaterEqual(min(x[0], x[1], 400 - x[2], 120 - x[3]), 3 - 1e-6)       # margem global
        for i, (k1, x1) in enumerate(all_boxes):
            for k2, x2 in all_boxes[i + 1:]:
                need = 15 if "p1" in (k1, k2) else 2
                self.assertGreaterEqual(gap(x1, x2), need - 1e-6, (k1, k2))

    def test_python(self):
        self.check(self.run_engine("python"))

    @unittest.skipUnless(engine.find_motor(), "motor compilado ausente")
    def test_rust(self):
        self.check(self.run_engine("rust"))


TRAP = [[[0, 0], [60, 0], [50, 40], [10, 40]]]
HOLED = [[[0, 0], [80, 0], [80, 80], [0, 80]], [[20, 20], [60, 20], [60, 60], [20, 60]]]


def contours(res, rings_of):
    out = []
    for sheet in res["G"]["sheets"]:
        for q in sheet:
            rings = nest.transform(rings_of[q["id"]], q["a"], q["mi"])[0]
            out.append([[(x + q["x"], y + q["y"]) for x, y in r] for r in rings])
    return out


def seg_dist(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    l2 = dx * dx + dy * dy
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2)) if l2 else 0.0
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def poly_dist(A, B):
    segs = lambda P: [(r[i], r[(i + 1) % len(r)]) for r in P for i in range(len(r))]
    return min(min(seg_dist(v, a, b) for r in X for v in r for a, b in segs(Y)) for X, Y in ((A, B), (B, A)))


class ExactGapTests(unittest.TestCase):
    """Folga real igual à pedida (não só maior): espaço 0 encosta, 0,5 e 3 mm fora do múltiplo da
    grade, peça girada e peça com furo. Antes a grade somava sempre uma célula e a margem perdia mais."""

    def run_case(self, motor, gap):
        items = ([{"id": "t", "rings": TRAP, "area": 2000, "mirror": False, "rot": "free", "gid": ""}] * 14
                 + [{"id": "h", "rings": HOLED, "area": 4800, "mirror": False, "rot": "0", "gid": ""}] * 2
                 + [{"id": "r", "rings": RECT, "area": 600, "mirror": False, "rot": "0", "gid": ""}] * 4)
        payload = {"seconds": 2, "gap": gap, "mar": 5, "rot": -1, "cs": 2, "workers": 2,
                   "groups": {"G": {"w": 400, "h": 260, "items": items}}}
        res = engine.nest_all(payload, workers=2, motor=motor)
        polys = contours(res, {"t": TRAP, "h": HOLED, "r": RECT})
        self.assertEqual(len(polys), 20)
        near = min(poly_dist(a, b) for a, b in itertools.combinations(polys, 2))
        mar = min(min(x, y, 400 - x, 260 - y) for P in polys for r in P for x, y in r)
        self.assertAlmostEqual(near, gap, delta=0.05)
        self.assertAlmostEqual(mar, 5, delta=0.05)
        self.assertTrue(res["G"]["gap_ok"])
        self.assertAlmostEqual(res["G"]["gap_min"], gap, delta=0.05)

    def test_python(self):
        for gap in (0, 0.5, 3):
            with self.subTest(gap=gap):
                self.run_case("python", gap)

    @unittest.skipUnless(engine.find_motor(), "motor compilado ausente")
    def test_rust(self):
        for gap in (0, 0.5, 3):
            with self.subTest(gap=gap):
                self.run_case("rust", gap)


if __name__ == "__main__":
    unittest.main()

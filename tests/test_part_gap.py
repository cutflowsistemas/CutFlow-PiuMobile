"""Espaço entre peças e margem da chapa por peça, nos dois motores (Rust e Python)."""
import itertools, json, math, os, sys, unittest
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


def _cross(a, b, c, d):
    o = lambda p, q, r: (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return o(a, b, c) * o(a, b, d) < 0 and o(c, d, a) * o(c, d, b) < 0


def _inside(v, P):
    """Par-ímpar sobre todos os anéis: ponto no furo fica fora."""
    n = False
    for r in P:
        for (x0, y0), (x1, y1) in zip(r, r[1:] + r[:1]):
            if (y0 > v[1]) != (y1 > v[1]) and v[0] < x0 + (v[1] - y0) * (x1 - x0) / (y1 - y0):
                n = not n
    return n


def overlaps(A, B):
    """Contornos se cruzam ou um vértice de uma peça está no miolo da outra."""
    segs = lambda P: [(r[i], r[(i + 1) % len(r)]) for r in P for i in range(len(r))]
    if any(_cross(a, b, c, d) for a, b in segs(A) for c, d in segs(B)):
        return True
    return any(_inside(v, B) for r in A for v in r) or any(_inside(v, A) for r in B for v in r)


class OverlapDetectorTests(unittest.TestCase):
    """O detector usado abaixo acusa sobreposição de verdade."""

    def test_detector(self):
        sq = lambda x, y, s: [[(x, y), (x + s, y), (x + s, y + s), (x, y + s)]]
        self.assertTrue(overlaps(sq(0, 0, 10), sq(5, 5, 10)))                 # cruzam
        self.assertTrue(overlaps(sq(0, 0, 30), sq(10, 10, 5)))                # uma dentro da outra
        self.assertFalse(overlaps(sq(0, 0, 10), sq(13, 0, 10)))               # separadas
        holed = [[(0, 0), (80, 0), (80, 80), (0, 80)], [(20, 20), (60, 20), (60, 60), (20, 60)]]
        self.assertFalse(overlaps(holed, sq(30, 30, 10)))                     # dentro do furo
        self.assertTrue(overlaps(holed, sq(5, 5, 10)))                        # no miolo da peça


L_PART = [[[0, 0], [50, 0], [50, 15], [15, 15], [15, 45], [0, 45]]]


class ThicknessSpacingTests(unittest.TestCase):
    """Espaço entre peças = margem da borda = espessura da chapa, sem sobreposição."""

    def run_case(self, motor, esp):
        rings = {"t": TRAP, "h": HOLED, "r": RECT, "l": L_PART}
        items = ([{"id": "t", "rings": TRAP, "area": 2000, "mirror": False, "rot": "free", "gid": ""}] * 10
                 + [{"id": "h", "rings": HOLED, "area": 4800, "mirror": False, "rot": "auto", "gid": ""}] * 2
                 + [{"id": "r", "rings": RECT, "area": 600, "mirror": False, "rot": "auto", "gid": ""}] * 6
                 + [{"id": "l", "rings": L_PART, "area": 1200, "mirror": False, "rot": "auto", "gid": ""}] * 3)
        W, H = 1000, 600
        for it in items:
            it.update(gap=esp, mar=esp)
        payload = {"seconds": 2, "gap": esp, "mar": esp, "rot": -1, "cs": 2, "fill": True, "workers": 2,
                   "groups": {"G": {"w": W, "h": H, "items": items}}}
        res = engine.nest_all(payload, workers=2, motor=motor)
        self.assertEqual(len(res["G"]["sheets"]), 1)
        polys = contours(res, rings)
        self.assertEqual(len(polys), len(items))
        for (i, a), (j, b) in itertools.combinations(enumerate(polys), 2):
            self.assertFalse(overlaps(a, b), (i, j))
            self.assertGreaterEqual(poly_dist(a, b), esp - 0.05, (i, j))
        self.assertGreaterEqual(min(min(x, y, W - x, H - y) for P in polys for r in P for x, y in r), esp - 0.05)
        self.assertTrue(res["G"]["gap_ok"])

    def test_python(self):
        for esp in (0.5, 1, 2, 3.175, 20):
            with self.subTest(esp=esp):
                self.run_case("python", esp)

    @unittest.skipUnless(engine.find_motor(), "motor compilado ausente")
    def test_rust(self):
        for esp in (0.5, 1, 2, 3.175, 20):
            with self.subTest(esp=esp):
                self.run_case("rust", esp)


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
        if gap > 0:   # com espaço 0 encostar é permitido; o cruzamento estrito ainda acusaria invasão
            self.assertFalse(any(overlaps(a, b) for a, b in itertools.combinations(polys, 2)))
        near =min(poly_dist(a, b) for a, b in itertools.combinations(polys, 2))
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


class GridTouchTests(unittest.TestCase):
    """Aresta girada 90° fica 1 ulp além da coordenada da grade. Com espaço 0 o deslize
    tem de parar nessa aresta, não atravessar a peça."""

    TURNED = nest.transform([[[0, 0], [80, 0], [80, 40], [0, 40]]], 90, False)[0]
    MOVER = [[[0, 0], [30, 0], [30, 20], [0, 20]]]

    def test_slide_stops_on_grid(self):
        wall = nest._Body(self.TURNED, 20, 20, 0, 20)
        gx = 20 + math.floor((wall.bb[2] - 20) / 2) * 2
        piece = nest._Body(self.MOVER, gx, 20, 0, 20)
        self.assertLess(nest._slide([wall, piece], 1, 0), 0.01)

    def test_inside_vertex_is_negative(self):
        outer = nest._Body([[[0, 0], [40, 0], [40, 40], [0, 40]]], 0, 0, 0, 0)
        inner = nest._Body([[[10, 10], [20, 10], [20, 20], [10, 20]]], 0, 0, 0, 0)
        self.assertLess(nest._body_dist(outer, inner, 1), 0)

    def _nested(self, motor):
        items = [
            {"id": "w", "rings": self.TURNED, "area": 3200, "mirror": False, "rot": "0", "gid": ""},
            {"id": "m", "rings": self.MOVER, "area": 600, "mirror": False, "rot": "0", "gid": ""},
        ]
        payload = {"seconds": 1, "gap": 0, "mar": 20, "rot": 0, "cs": 2, "workers": 1,
                   "groups": {"G": {"w": 400, "h": 200, "items": items}}}
        res = engine.nest_all(payload, workers=1, motor=motor)
        polys = contours(res, {"w": self.TURNED, "m": self.MOVER})
        self.assertEqual(len(polys), 2)
        bodies = [nest._Body(r, 0, 0, 0, 0) for r in polys]
        for i, a in enumerate(bodies):
            for b in bodies[i + 1:]:
                self.assertFalse(self._buried(a, b) or self._buried(b, a))
        self.assertTrue(res["G"]["gap_ok"])

    @staticmethod
    def _buried(a, b):
        """Vértice no miolo do outro, além da tolerância de 0,01 mm. Encostar na aresta não conta."""
        for v in a.pts:
            if not b.inside(v):
                continue
            pen = min(seg_dist(v, s0, s1) for s0, s1 in b.segs)
            if pen > 0.01:
                return True
        return False

    def test_python(self):
        self._nested("python")

    @unittest.skipUnless(engine.find_motor(), "motor compilado ausente")
    def test_rust(self):
        self._nested("rust")


class RealCornerTests(unittest.TestCase):
    """Peça 1 a 90° tem a aresta de cima na grade. Peça 5 não pode atravessar essa aresta
    com espaço 0 (era uma invasão de 52 mm nas chapas 3 e 4)."""

    @classmethod
    def setUpClass(cls):
        path = Path(__file__).resolve().parent / "corner_parts.json"
        parts = json.loads(path.read_text(encoding="utf-8"))
        cls.r1, cls.r5 = parts["1"], parts["5"]

    def _pair(self, dy):
        wall = nest._Body(nest.transform(self.r1, 90, False)[0], 20, 20, 0, 20)
        piece = nest._Body(nest.transform(self.r5, 90, False)[0], wall.bb[2] - 200, wall.bb[3] + dy, 0, 20)
        return wall, piece

    def test_slide_stops_on_top_edge(self):
        wall, piece = self._pair(2)
        down = nest._slide([wall, piece], 1, 1)
        self.assertLess(down, 3)
        piece.shift(0, -down)
        self.assertFalse(GridTouchTests._buried(piece, wall))
        self.assertFalse(GridTouchTests._buried(wall, piece))

    def _nested(self, motor):
        items = ([{"id": "a", "rings": self.r1, "area": 280000, "mirror": False, "rot": "90", "gid": ""}] * 4
                 + [{"id": "b", "rings": self.r5, "area": 140000, "mirror": False, "rot": "90", "gid": ""}] * 4)
        payload = {"seconds": 3, "gap": 0, "mar": 20, "rot": 90, "cs": 2, "workers": 1,
                   "groups": {"G": {"w": 2750, "h": 1840, "items": items}}}
        res = engine.nest_all(payload, workers=1, motor=motor)
        polys = contours(res, {"a": self.r1, "b": self.r5})
        self.assertEqual(len(polys), 8)
        bodies = [nest._Body(r, 0, 0, 0, 0) for r in polys]
        for i, a in enumerate(bodies):
            for b in bodies[i + 1:]:
                self.assertFalse(GridTouchTests._buried(a, b) or GridTouchTests._buried(b, a))
        self.assertTrue(res["G"]["gap_ok"])

    def test_python(self):
        self._nested("python")

    @unittest.skipUnless(engine.find_motor(), "motor compilado ausente")
    def test_rust(self):
        self._nested("rust")


if __name__ == "__main__":
    unittest.main()

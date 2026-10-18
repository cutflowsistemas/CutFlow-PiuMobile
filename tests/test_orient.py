"""Canto de início, sentido (colunas ou linhas) e peças paralelas, nos dois motores.

O motor sempre encaixa do canto inferior esquerdo; engine.orient espelha e troca os eixos
na entrada e desfaz na saída. Confere: as peças encostam no canto pedido, avançam no sentido
pedido, a folga continua exata, a peça de giro fixo volta sem giro e a peça de giro livre
fica com o lado maior paralelo à chapa."""
import itertools, math, os, sys, unittest
from pathlib import Path
sys.path.insert(0, os.environ.get("NEST_SRC") or str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import engine, nest
from test_part_gap import poly_dist

L = [[[0, 0], [60, 0], [60, 15], [15, 15], [15, 40], [0, 40]]]
TILT = [[list(p) for p in r] for r in nest.transform([[[0, 0], [80, 0], [80, 20], [0, 20]]], 23, False)[0]]
W, H, GAP, MAR = 400, 260, 2, 5


class OrientTests(unittest.TestCase):
    def run_case(self, motor, start, d):
        items = ([{"id": "L", "rings": L, "area": 1500, "mirror": False, "rot": "0", "gid": ""}] * 5
                 + [{"id": "R", "rings": TILT, "area": 1600, "mirror": False, "rot": "free", "gid": ""}] * 5)
        payload = {"seconds": 1, "gap": GAP, "mar": MAR, "rot": -1, "cs": 2, "workers": 2, "start": start, "dir": d,
                   "parallel": True, "groups": {"G": {"w": W, "h": H, "items": items}}}
        res = engine.nest_all(payload, workers=2, motor=motor)["G"]
        self.assertEqual(len(res["sheets"]), 1)
        polys = []
        for q in res["sheets"][0]:
            rings = nest.transform({"L": L, "R": TILT}[q["id"]], q["a"], q["mi"])[0]
            polys.append([[(x + q["x"], y + q["y"]) for x, y in r] for r in rings])
            if q["id"] == "L":
                self.assertAlmostEqual(q["a"], 0.0, places=6)   # giro fixo: volta sem giro
            else:
                self.assertAlmostEqual((q["a"] + 23) % 90, 0.0, delta=1e-6)   # paralela: lado maior deitado ou em pé
        self.assertAlmostEqual(min(poly_dist(a, b) for a, b in itertools.combinations(polys, 2)), GAP, delta=0.05)
        xs = [x for P in polys for r in P for x, _ in r]
        ys = [y for P in polys for r in P for _, y in r]
        # encosta na margem do canto pedido
        self.assertAlmostEqual(W - MAR - max(xs) if start[1] == "r" else min(xs) - MAR, 0, delta=0.05)
        self.assertAlmostEqual(H - MAR - max(ys) if start[0] == "t" else min(ys) - MAR, 0, delta=0.05)
        # colunas ocupam pouco comprimento; linhas, pouca largura
        if d == "col":
            self.assertLess(max(xs) - min(xs), W / 2)
        else:
            self.assertLess(max(ys) - min(ys), H / 2)

    def check(self, motor):
        for start in ("bl", "tl", "br", "tr"):
            for d in ("col", "row"):
                with self.subTest(start=start, dir=d):
                    self.run_case(motor, start, d)

    def test_python(self):
        self.check("python")

    @unittest.skipUnless(engine.find_motor(), "motor compilado ausente")
    def test_rust(self):
        self.check("rust")


class ParallelOwnGapTests(unittest.TestCase):
    """Peças paralelas obedecem o espaço e a margem de cada peça (os do produto quando ela tem)."""

    def run_case(self, motor):
        big = {"id": "B", "rings": TILT, "area": 1600, "mirror": False, "rot": "free", "gid": "", "gap": 15, "mar": 20}
        items = [big] * 3 + [{"id": "R", "rings": TILT, "area": 1600, "mirror": False, "rot": "free", "gid": "", "gap": 3, "mar": 5}] * 6
        res = engine.nest_all({"seconds": 1, "gap": 3, "mar": 5, "rot": -1, "cs": 2, "workers": 2, "parallel": True,
                               "groups": {"G": {"w": W, "h": H, "items": items}}}, workers=2, motor=motor)["G"]
        own = {"B": (15, 20), "R": (3, 5)}
        P = [(q["id"], [[(x + q["x"], y + q["y"]) for x, y in r] for r in nest.transform(TILT, q["a"], q["mi"])[0]]) for s in res["sheets"] for q in s]
        self.assertEqual(len(P), 9)
        for i, a in P:
            xs = [x for r in a for x, _ in r]
            ys = [y for r in a for _, y in r]
            self.assertGreaterEqual(min(min(xs), min(ys), W - max(xs), H - max(ys)), own[i][1] - 0.05)
        for (i, a), (j, b) in itertools.combinations(P, 2):
            self.assertGreaterEqual(poly_dist(a, b), max(own[i][0], own[j][0]) - 0.05)

    def test_python(self):
        self.run_case("python")

    @unittest.skipUnless(engine.find_motor(), "motor compilado ausente")
    def test_rust(self):
        self.run_case("rust")


class JobPreviewTests(unittest.TestCase):
    """A tarefa com prévia (o caminho da tela) passa pela mesma conversão, com e sem opções:
    sem opções, a prévia derrubava o motor compilado e o encaixe caía no nest.py."""

    @unittest.skipUnless(engine.find_motor(), "motor compilado ausente")
    def test_job_keeps_rust_engine(self):
        import time
        items = [{"id": "L", "rings": L, "area": 1500, "mirror": False, "rot": "0", "gid": ""}] * 6
        for extra in ({}, {"start": "tr", "dir": "row"}):
            with self.subTest(**extra):
                job = engine.start(dict({"seconds": 1, "gap": 2, "mar": 5, "rot": 90, "cs": 2,
                                         "groups": {"G": {"w": W, "h": H, "items": items}}}, **extra), workers=2)
                while job.ended is None:
                    time.sleep(0.05)
                st = job.status()
                self.assertNotIn("error", st)
                self.assertEqual(st["engine"], "rust")
                self.assertEqual(sum(len(s) for s in st["result"]["G"]["sheets"]), 6)


if __name__ == "__main__":
    unittest.main()

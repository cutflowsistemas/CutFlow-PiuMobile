"""Fila do encaixe: acima de MAX_RUNNING o job espera a vez (FIFO), até MAX_QUEUED; o motor real não roda."""
import os, sys, threading, time, unittest
from unittest import mock
from pathlib import Path
sys.path.insert(0, os.environ.get("NEST_SRC") or str(Path(__file__).resolve().parents[1]))
import engine


def wait(cond, secs=5.0):
    end = time.time() + secs
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.01)
    return False


class EngineQueueTests(unittest.TestCase):
    def setUp(self):
        self.gates = []  # um Event por encaixe que começou, na ordem em que começaram
        self.mu = threading.Lock()

        self.calls = []   # (workers do payload, pool) de cada encaixe que começou

        def held(payload, pool, workers, stop_file=None):  # segura o encaixe até o teste liberar
            gate = threading.Event()
            with self.mu:
                self.gates.append(gate)
                self.calls.append((payload.get("workers"), pool))
            gate.wait(10)
            return {}

        self.patches = [mock.patch.object(engine, "find_motor", return_value=None),
                        mock.patch.object(engine, "_python", held)]
        for p in self.patches:
            p.start()
        self.jobs = []

    def tearDown(self):
        for job in self.jobs:
            job.stop()
        while True:  # libera também quem começar durante a limpeza
            with self.mu:
                gates = list(self.gates)
            for g in gates:
                g.set()
            if wait(lambda: all(j.ended for j in self.jobs), 0.2):
                break
        for p in self.patches:
            p.stop()
        with engine.JOBS_LOCK:
            engine.QUEUE.clear()
            for job in self.jobs:
                engine.JOBS.pop(job.id, None)

    def new(self):
        job = engine.start({"seconds": 1, "groups": {}})
        self.jobs.append(job)
        return job

    def release(self, n):
        self.assertTrue(wait(lambda: len(self.gates) > n))
        self.gates[n].set()

    def test_third_waits_then_runs_in_order(self):
        a, _b, c, d = self.new(), self.new(), self.new(), self.new()
        self.assertTrue(wait(lambda: len(self.gates) == 2))
        st = c.status()
        self.assertEqual(st["queued"], 1)
        self.assertEqual(st["elapsed"], 0.0)  # tempo de fila não conta
        self.assertFalse(st["done"])
        self.assertEqual(d.status()["queued"], 2)
        self.assertNotIn("queued", a.status())
        self.assertIsNone(c.started)

        self.release(0)  # a termina: c (o primeiro da fila) começa, d sobe para 1
        self.assertTrue(wait(lambda: a.ended and c.started))
        self.assertNotIn("queued", c.status())
        self.assertEqual(d.status()["queued"], 1)
        self.assertIsNone(d.started)

        self.release(1)  # b termina: d começa
        self.assertTrue(wait(lambda: d.started))
        self.assertTrue(wait(lambda: len(self.gates) == 4))
        self.assertLessEqual(c.started, d.started)

    def test_stop_in_queue(self):
        _a, _b, c, d = self.new(), self.new(), self.new(), self.new()
        c.stop()
        st = c.status()
        self.assertTrue(st["done"])
        self.assertIn("fila", st["error"])
        self.assertNotIn("queued", st)
        self.assertNotIn("result", st)
        self.assertEqual(d.status()["queued"], 1)
        self.release(0)  # c saiu da fila: a vaga vai para d
        self.assertTrue(wait(lambda: d.started))
        self.assertIsNone(c.started)

    def test_stop_running_frees_slot(self):
        a, _b, c = self.new(), self.new(), self.new()
        a.stop()  # quem está parando já não ocupa vaga
        self.assertTrue(wait(lambda: c.started))

    def test_second_running_shares_cores(self):
        pool = object()
        for _ in range(3):
            self.jobs.append(engine.start({"seconds": 1, "groups": {}}, pool, 2))
        self.assertTrue(wait(lambda: len(self.calls) == 2))
        # o 1º usa os 2 núcleos e o pool; o 2º divide os núcleos e roda fora do pool (ocupado pelo 1º)
        self.assertEqual(self.calls, [(2, pool), (1, None)])
        self.assertIs(type(self.calls[1][0]), int)   # o motor recebe número inteiro de threads
        self.release(0)   # o 1º termina: o 3º entra com o 2º ainda rodando, então também divide
        self.assertTrue(wait(lambda: len(self.calls) == 3))
        self.assertEqual(self.calls[2], (1, None))
        self.release(1)
        self.release(2)
        self.assertTrue(wait(lambda: all(j.ended for j in self.jobs)))
        self.jobs.append(engine.start({"seconds": 1, "groups": {}}, pool, 2))   # sozinho: volta a usar tudo
        self.assertTrue(wait(lambda: len(self.calls) == 4))
        self.assertEqual(self.calls[3], (2, pool))

    def test_queue_full_is_busy(self):
        for _ in range(engine.MAX_RUNNING + engine.MAX_QUEUED):
            self.new()
        self.assertEqual(len(engine.QUEUE), engine.MAX_QUEUED)
        self.assertEqual(self.jobs[-1].status()["queued"], engine.MAX_QUEUED)
        with self.assertRaises(engine.Busy):
            self.new()


if __name__ == "__main__":
    unittest.main()

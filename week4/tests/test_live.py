import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
from week4.simulation.config import defaults
from week4.simulation.engine import environment
from week4.simulation.live import Live, HISTORY, CHUNK
from week4.console.sessions import Sessions
from week4.simulation.report import compute


class Continuous(unittest.TestCase):
    def test_finite_prefix_and_chunk_boundaries(self):
        for mode in ("segments", "steady", "fixed", "people"):
            c = defaults()
            c.update(
                flow=mode,
                rate=4,
                people=150,
                parallel=50,
                warmup=30,
                duration=25,
                steps=[
                    dict(rate=7, seconds=10),
                    dict(rate=2, seconds=5),
                    dict(rate=4, seconds=10),
                ],
            )
            if mode == "people" and c["router"] == "simulated":
                from week2.switch.policy import BANK
                c.update(router="custom", custom={k: [[0.96] * 10 for _ in v] for k, v in BANK.items()})
            with self.subTest(mode=mode), TemporaryDirectory() as d:
                path = Path(d) / "fixed.zip"
                compute(c, path)
                with ZipFile(path) as z:
                    original = json.loads(z.read("summary"))
                with environment(c):
                    session = Live(c)
                    session.advance(90)
                    page = session.snapshot()
                    self.assertEqual(original["series"], page["series"][:25])
                    self.assertTrue(any(row[2] > 25 for row in page["tasks"]))
                    for t in (120, 150, 180, 210):
                        session.advance(t)
                        new = session.snapshot()
                        self.assertEqual(
                            new["series"][-2 * CHUNK : -CHUNK], page["series"][-CHUNK:]
                        )
                        self.assertEqual(new["series"][-1]["t"], t)
                        self.assertEqual(new["offset"] + len(new["series"]), t)
                        self.assertLessEqual(len(new["series"]), HISTORY)
                        self.assertTrue(
                            set(r[0] for r in new["tasks"])
                            - set(r[0] for r in page["tasks"])
                        )
                        page = new
                    self.assertEqual(len(session.clock.released), 0)
                    completed = [
                        r for r in page["tasks"] if r[3] is not None and r[3] < 210
                    ]
                    target = completed[-1]
                    trace = session.trace(target[0])
                    self.assertEqual(len(trace["steps"]), len(target[8]))
                    self.assertEqual(trace["steps"][-1]["correct"], bool(target[6]))

    def test_mixed_group_and_overload(self):
        for name in ("mixed", "overloaded"):
            c = defaults()
            if name == "mixed":
                c = json.loads(
                    (Path(__file__).parents[1] / "examples/mixed-116.json").read_text()
                )
                c.update(flow="steady", rate=4, duration=15, warmup=0)
            else:
                c.update(
                    total=4,
                    flow="steady",
                    rate=6,
                    duration=15,
                    warmup=0,
                    method="strong",
                )
                for m in "HML":
                    c["pools"][m]["cards"] = 4 if m == "H" else 0
            with self.subTest(name=name), environment(c):
                session = Live(c)
                session.advance(25)
                first = session.snapshot()
                session.advance(55)
                second = session.snapshot()
                self.assertEqual(first["series"], second["series"][:25])
                if name == "overloaded":
                    self.assertGreater(second["series"][24]["H"]["queue"], 0)
                    self.assertGreater(second["series"][25]["H"]["queue"], 0)
                    self.assertTrue(
                        any(
                            e[3] < 25 and (e[4] is None or e[4] > 25)
                            for e in second["events"]
                        )
                    )

    def test_worker_lifecycle(self):
        sessions = Sessions()
        self.addCleanup(sessions.shutdown)
        c = defaults()
        c.update(flow="steady", warmup=0, duration=15, rate=1)
        token = sessions.request(dict(op="open", config=c))["session"]
        worker = sessions.workers[token]
        page = json.loads(sessions.request(dict(op="next", session=token)))
        self.assertEqual(page["series"][-1]["t"], 90)
        sessions.request(dict(op="close", session=token))
        self.assertFalse(worker.proc.is_alive())
        with self.assertRaises(ValueError):
            sessions.request(dict(op="next", session=token))

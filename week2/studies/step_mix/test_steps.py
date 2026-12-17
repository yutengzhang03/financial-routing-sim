import unittest
from collections import Counter
from .run import BANK, engine, near, synthetic, evaluate, hourly


class StepStudyTests(unittest.TestCase):
    def test_composition_and_isolation(self):
        a = synthetic(450, 15, 120, (35, 35, 30))
        b = synthetic(450, 15, 120, (60, 20, 20))
        self.assertTrue(len(a) == len(b) > 25)
        for x, y in zip(a, b):
            self.assertEqual(
                (x.arrival, x.id, str(x.case)), (y.arrival, y.id, str(y.case))
            )
            self.assertEqual(len(x.case.steps), 4)
            for i, (s, t) in enumerate(zip(x.case.steps, y.case.steps)):
                self.assertEqual(s["parents"], t["parents"])
                self.assertTrue(all(k < i for k in s["parents"]))
        for i in range(0, len(a) - 24, 25):
            c = Counter(s["difficulty"] for t in a[i : i + 25] for s in t.case.steps)
            self.assertEqual([c[j] for j in range(3)], [35, 35, 30])

    def test_extreme_mixes_and_replay(self):
        for difficulty in range(3):
            mix = [0, 0, 0]
            mix[difficulty] = 100
            a = synthetic(100, 5, 150, mix)
            b = synthetic(100, 5, 150, mix)
            self.assertEqual([x.case.steps for x in a], [y.case.steps for y in b])
            self.assertTrue(
                all(s["difficulty"] == difficulty for x in a for s in x.case.steps)
            )
        with self.assertRaises(ValueError):
            synthetic(100, 3, 100, [1, 2, 3])

    def test_real_open_clock_and_restore(self):
        ref = (near.workload, near.simulate, engine.BANK, engine.simulate)
        job = (120, (45, 33, 22), 24, 180, 60)
        a = evaluate(job)
        b = hourly(job)
        self.assertEqual({k: b[k] for k in a}, a)
        self.assertEqual(a["easy"] + a["middle"] + a["hard"], 4 * a["tasks"])
        self.assertEqual(
            ref, (near.workload, near.simulate, engine.BANK, engine.simulate)
        )
        self.assertIs(engine.BANK, BANK)
        self.assertAlmostEqual(sum(a["first_" + m] for m in "HML"), 1)
        self.assertAlmostEqual(sum(a["q" + m] for m in "HML"), a["queue"])
        self.assertTrue(all(0 <= a[m] <= 1.000001 for m in "HML"))

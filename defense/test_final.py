"""Small regression tests. The full trace audit is defense.final_stats."""

import unittest
from .e5 import classify, run
from .common import OUT, read
from .e6 import verify


class Final(unittest.TestCase):
    def test_pool_bottleneck_cannot_hide(self):
        def samples(t):
            return [(i, 100, 100, 1000, i * t, 0, 0) for i in range(1, 61)]

        self.assertEqual(classify(samples(0), 100)["pass98"], 1)
        self.assertEqual(classify(samples(2), 100)["pass98"], 1)
        self.assertEqual(classify(samples(2), 100)["pass99"], 0)
        self.assertEqual(classify(samples(3), 100)["pass98"], 0)

    def test_rolling_replay(self):
        rows, trace = run(("cluster", 5, 501, 60))
        self.assertEqual(len(trace), 60)
        self.assertEqual(rows["n"], rows["done"] + rows["censored"])
        self.assertGreater(trace[-1][3], 0)
        self.assertGreater(rows["follow"], 0)
        self.assertEqual(sum(t[1] for t in trace), rows["n"])

    def test_capacity_files(self):
        summary = read(OUT / "capacity_summary.csv")
        self.assertEqual(sum(int(r["seeds"]) for r in summary), 305)
        for r in summary:
            if int(r["censored"]):
                self.assertFalse(r["seconds"] or r["accuracy"] or r["p95"])
            self.assertLessEqual(int(r["pass99"]), int(r["pass98"]))

    def test_holdout(self):
        verify()
        self.assertEqual(len(read(OUT / "all_strategies.csv")), 21)

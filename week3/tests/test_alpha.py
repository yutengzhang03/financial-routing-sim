"""Invariants for the offline dynamic-weight experiment."""

from unittest import skipUnless
from pathlib import Path

import unittest
from week3.alpha.replay import OUT, POLICIES, weight, run
from week3.alpha.summarize import check, load, summary


@skipUnless((Path(__file__).resolve().parents[2] / "week3/alpha/results/expected.csv").is_file(),
            "Requires local week3/alpha/results/expected.csv")
class AlphaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = [r for m in POLICIES for r in load(OUT / f"{m}.csv")]
        cls.grid = check(cls.rows)

    def test_w2_only(self):
        from week3.alpha.single import turns, lengths, predictions
        from week2.baseline.day3 import CASES
        from week2.switch.policy import BANK
        from week3.router import forecast

        self.assertEqual({r["dataset"] for r in self.rows}, {"ConvFinQA", "dialogue"})
        self.assertEqual(len(turns()), 427)
        self.assertEqual({c for c, _, _ in turns().values()}, set(BANK))
        snapshot = set(CASES)
        with lengths():
            for k, (case, j, step) in turns().items():
                self.assertEqual(step["parents"], ())
                for model in "HML":
                    self.assertEqual(CASES[k, model][0], CASES[case, model][j])
                self.assertEqual(
                    predictions("jev", k, 0, step["signal"]),
                    forecast("jev", case, j, step["signal"]),
                )
        self.assertEqual(snapshot, set(CASES))
        with self.assertRaises(ValueError):
            run(("unknown", 15, "jev", 301, "boost"))

    def test_weight_boundaries(self):
        for n, a in ((0, 0), (1, 0), (2, 0.5), (3, 1), (40, 1)):
            self.assertEqual(weight("ramp", n, False, False, False, 0.5), a)
        self.assertEqual(weight("ramp", 32, True, False, False, 1), 0.25)
        self.assertEqual(weight("guard", 1, False, True, False, 0.01), 1)
        self.assertEqual(weight("guard", 6, False, True, True, 0.5), 0)
        for u, a in ((0.5, 2.0), (1.0, 1.0), (1.5, 1.0)):
            self.assertEqual(weight("boost", 5, False, False, False, u), a)
        self.assertEqual(weight("boost", 1, False, False, False, 0.05), 0)

    def test_matched_grid_and_frozen_baselines(self):
        self.assertEqual(len(self.grid), 280)
        self.assertEqual(len(self.rows), 1680)
        for r in self.rows:
            self.assertTrue(0 <= float(r["alpha"]) <= 2)
            self.assertLessEqual(float(r["zero"]) + float(r["one"]), 1 + 1e-12)
            self.assertAlmostEqual(sum(float(r[m]) for m in "HML"), 1)
        for multi, n, wins in ((False, 160, 97), (True, 120, 120)):
            g = [v for k, v in self.grid.items() if (k[0] == "dialogue") == multi]
            self.assertEqual(len(g), n)
            self.assertEqual(summary(g, "cluster")["wins_vs0"], wins)
            self.assertEqual(summary(g, "cluster")["ties_vs1"], n)

    def test_reject_mismatch(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            check(self.rows + [self.rows[0]])
        with self.assertRaisesRegex(ValueError, "unpaired"):
            check(
                [
                    dict(r, stream="mismatch") if r["policy"] == "boost" else r
                    for r in self.rows
                ]
            )

    def test_reproduce_decisions(self):
        for ds, q, m, s, k in [
            ("ConvFinQA", 7.5, "routefm", 301, "ramp"),
            ("ConvFinQA", 15, "joey", 302, "guard"),
            ("dialogue", 450, "jev", 301, "boost"),
        ]:
            new = run((ds, q, m, s, k))
            orig = self.grid[ds, new["rate"], m, s][k]
            for field in (
                "seconds",
                "wait",
                "alpha",
                "accuracy",
                "p95",
                "changed_vs_one",
            ):
                self.assertAlmostEqual(float(orig[field]), new[field])

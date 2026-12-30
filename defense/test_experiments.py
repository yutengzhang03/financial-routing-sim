from unittest import skipUnless
from pathlib import Path
import unittest
from types import SimpleNamespace
from statistics import median
from week3.router import latency
from week3.study import MEASURED
from week3.lab.paired import config
from .common import NAMES, OUT, read
from .e2 import split
from .e3 import timings


class Defense(unittest.TestCase):
    def test_cold_retry_when_cached(self):
        cfg = config(180)
        i = NAMES.index("M/high")
        peers = cfg.limit("M") - 1
        service = SimpleNamespace(load=lambda: 99)
        detail = {
            "M": (service, 0, 32, 200, 100),
            i: (200, 100, 0, 0, 1, 1),
            "effects": {
                i: peers * (1 + 2 * cfg.regenerate) + 0.5 * (1 + cfg.regenerate)
            },
        }
        pre, dec, first = split(cfg, i, detail)
        self.assertAlmostEqual(pre, peers * 1.06)
        self.assertAlmostEqual(dec, 0.515)
        self.assertAlmostEqual(first, peers + 0.5)

    @skipUnless((Path(__file__).resolve().parents[1] / "defense/results/timing_ms.csv").is_file(),
                "Requires local defense/results/timing_ms.csv")
    def test_source_keys(self):
        t = timings()
        self.assertEqual(len(t), 427)
        for name in set(MEASURED) - {"routefm"}:
            self.assertAlmostEqual(
                median(float(x[name]) for x in t.values()),
                latency(name, True),
                delta=0.001,
            )

    @skipUnless((Path(__file__).resolve().parents[1] / "defense/results/e1_runs.csv").is_file(),
                "Requires local defense/results/e1_runs.csv")
    def test_same_choices_same_quality(self):
        fixed = read(OUT / "e1_runs.csv")
        for row in read(OUT / "e1_pool.csv"):
            full = next(
                r
                for r in fixed
                if r["policy"] == row["policy"] and r["stream"] == row["stream"]
            )
            for col in (
                "accuracy",
                "expected_accuracy",
                "tokens",
                "retry_hash",
                "calls",
                "steps",
            ):
                self.assertEqual(row[col], full[col])

    @skipUnless((Path(__file__).resolve().parents[1] / "defense/results/e2_forks.csv").is_file(),
                "Requires local defense/results/e2_forks.csv")
    def test_branch_consistency(self):
        for row in read(OUT / "e2_forks.csv"):
            self.assertAlmostEqual(
                float(row["predicted"]) - float(row["actual"]), float(row["error"])
            )
            if row["waiting"] == "0":
                self.assertEqual(row["actual"], row["including_waiting"])

    @skipUnless((Path(__file__).resolve().parents[1] / "defense/results/e3_keyed.csv").is_file(),
                "Requires local defense/results/e3_keyed.csv")
    def test_source_level_counts(self):
        rows = read(OUT / "e3_keyed.csv")
        self.assertEqual(len(rows), 70)
        self.assertEqual(set(t["router"] for t in rows), set(MEASURED) - {"routefm"})
        self.assertTrue(all(float(t["rate"]) == 15 for t in rows))

from unittest import skipUnless
from pathlib import Path
import unittest
from dataclasses import replace
from week3.lab.queue_fit import (
    fit,
    band,
    WaitMap,
    identity,
    TRAIN,
    SEEDS,
    workload,
    DEFAULT_MIX,
    config,
    simulate,
    options,
)
from week3.lab.queue_summary import index, baseline, WEIGHTS
from week3.lab.queue_study import load_model


class QueueTests(unittest.TestCase):
    def test_bands(self):
        self.assertEqual(band("M", 31, 32), "M/busy")
        self.assertEqual(band("M", 32, 32), "M/0")
        self.assertEqual(band("M", 34, 32), "M/1")
        self.assertNotEqual(band("M", 35, 32), band("M", 34, 32))
        self.assertFalse(set(TRAIN) & set(SEEDS))

    def test_fit_and_fallback(self):
        f = WaitMap(fit([{"H/0": [50, 100, 200], "M/light": [50, 0, 1]}]))
        self.assertAlmostEqual(f("H", 24, 24, 2), 3)
        self.assertAlmostEqual(f("M", 2, 32, 0), 0.01)
        self.assertEqual(f("M", 0, 32, 0), 0)
        self.assertEqual(f("L", 60, 48, 2), 2)

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/fixtures/router.json").is_file(),
                "Requires local week3/fixtures/router.json")
    def test_prediction_only_does_not_change_clock(self):
        tasks = workload(450, 303, 3, DEFAULT_MIX)
        opt = options("luna", "combined")

        def replay(fn):
            return simulate(
                tasks, 303, replace(opt, wait_predictor=fn), config(3), finish_all=True
            )

        a, _, _ = replay(None)
        b, _, calls = replay(identity)
        self.assertEqual(a, b)
        self.assertTrue(all((c.wait_snapshot is None) == bool(c.retry) for c in calls))
        with self.assertRaises(ValueError):
            replay(lambda *args: -1)

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/lab/results/queue_fit.json").is_file(),
                "Requires local week3/lab/results/queue_fit.json")
    def test_paired_outputs(self):
        load_model()
        old = baseline()
        new = index("queue_runs.csv", WEIGHTS)
        shadow = index("queue_shadow.csv", [1.0])
        for k, r in new.items():
            self.assertEqual(r["stream"], old[k]["stream"])
            a = shadow[(*k[:3], 1.0)]
            for key in ("steps", "calls", "n"):
                self.assertEqual(r[key], a[key])
        for k, r in shadow.items():
            for field in ("seconds", "accuracy", "wait"):
                self.assertAlmostEqual(float(r[field]), float(old[k][field]))

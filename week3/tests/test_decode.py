from unittest import skipUnless
from pathlib import Path
from dataclasses import replace
import unittest
from week3.lab.decode_fit import (
    fit,
    DecodeMap,
    timing_key,
    length_key,
    identity,
    TRAIN,
    WAIT_TRAIN,
    SEEDS,
)
from week3.lab.decode_study import model, EXPERIMENTS
from week3.lab.queue_summary import index, WEIGHTS
from week3.lab.queue_fit import workload, DEFAULT_MIX, simulate, config, options


class DecodeTests(unittest.TestCase):
    def test_scale_and_sparse_cells(self):
        k = timing_key(0, 4)
        c = fit([{k: [100, 10.0, 12.0], length_key("x", 0, 100): [100, 200, 300]}])
        f = DecodeMap("x", c)
        self.assertAlmostEqual(f(0, 4, 101, 100, 10), 12.375)
        self.assertAlmostEqual(f(0, 4, 101, 0, 10), 11)
        self.assertEqual(f(0, 8, 101, 0, 10), 10)
        self.assertFalse(set(TRAIN) & (set(WAIT_TRAIN) | set(SEEDS)))

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/lab/results/decode_fit.json").is_file(),
                "Requires local week3/lab/results/decode_fit.json")
    def test_ablation(self):
        for mode in ("length", "timing"):
            cells = model("luna", mode).cells
            self.assertTrue(cells)
            self.assertTrue(
                all((k.count("/") == 1) == (mode == "timing") for k in cells)
            )

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/fixtures/router.json").is_file(),
                "Requires local week3/fixtures/router.json")
    def test_no_execution_leakage(self):
        tasks = workload(800, 301, 5, DEFAULT_MIX)

        def replay(fn):
            opt = replace(options("luna", "combined"), decode_predictor=fn)
            return simulate(tasks, 301, opt, config(5))

        a, _, _ = replay(None)
        b, _, calls = replay(identity)
        self.assertEqual(a, b)
        self.assertTrue(any(c.peer_prefill_s > 0 for c in calls))
        for c in calls:
            self.assertEqual(c.decode_snapshot is None, c.retry)
            self.assertTrue(0 <= c.peer_prefill_s <= c.end - c.first + 1e-9)
        with self.assertRaises(ValueError):
            replay(lambda *args: float("nan"))

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/lab/results/queue_runs.csv").is_file(),
                "Requires local week3/lab/results/queue_runs.csv")
    def test_streams_and_accounting(self):
        old = index("queue_runs.csv", WEIGHTS)
        for mode, weights in EXPERIMENTS.items():
            for k, r in index("decode_" + mode + ".csv", weights).items():
                for key in ("stream", "steps", "calls", "n"):
                    self.assertEqual(old[k][key], r[key])
                self.assertAlmostEqual(
                    float(r["seconds"]),
                    sum(float(r[j]) for j in ("first", "decode", "dispatch", "wait")),
                )
                self.assertAlmostEqual(
                    float(r["actual"]) - float(r["raw"]),
                    sum(
                        float(r[j]) for j in ("length_bias", "batch_bias", "peer_bias")
                    ),
                )
                if mode == "shadow":
                    for key in ("seconds", "wait", "accuracy"):
                        self.assertAlmostEqual(float(r[key]), float(old[k][key]))

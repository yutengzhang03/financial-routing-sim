from unittest import skipUnless
from pathlib import Path
import csv
import gzip
import json
from copy import deepcopy
import unittest
from unittest.mock import patch
from week2.predict.engine import Options, simulate
from week2.predict.solver import HIGH_ACTIONS
from week3.demo.web import generate
from week2.switch.mix import CARDS, DEFAULT_MIX, workload
from week2.switch.policy import Config, BANK
from week3.demo.server import FILES
from week3.router import EXPANDED, load, forecast, latency, validate
from week3.prepare import partition, report
from week3.study import OUT, SEEDS


class RouterTests(unittest.TestCase):
    @skipUnless((Path(__file__).resolve().parents[2] / "week3/fixtures/router.json").is_file(),
                "Requires local week3/fixtures/router.json")
    def test_complete_and_aligned(self):
        data = load()
        self.assertEqual(len(data["cases"]), 120)
        self.assertEqual(sum(map(len, data["cases"].values())), 427)
        self.assertEqual(
            data["split"],
            dict(test=[79, 120, 427], calibration=[17, 40, 135], profile=[26, 53, 196]),
        )
        part = partition()
        prof, cal = [
            {report(k) for k, v in part.items() if v == split}
            for split in ("profile", "calibration")
        ]
        self.assertFalse(prof & cal)
        self.assertFalse((prof | cal) & set(map(report, BANK)))
        for k, steps in BANK.items():
            for t, s in enumerate(steps):
                for name in ("keyword", "jev", "routefm", *EXPANDED):
                    probs, scores = forecast(name, k, t, s["signal"])
                    self.assertAlmostEqual(sum(probs), 1)
                    self.assertEqual(scores is not None, name == "routefm")

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/fixtures/router.json").is_file(),
                "Requires local week3/fixtures/router.json")
    def test_reject_misaligned_data(self):
        for field in ("actions", "quality", "cases"):
            data = deepcopy(load())
            if field == "cases":
                data[field].popitem()
            else:
                data[field].reverse()
            with self.assertRaises(ValueError):
                validate(data)
        with self.assertRaises(ValueError):
            forecast("jev", "missing", 0, "lookup")
        with self.assertRaises(ValueError):
            latency("unknown", False)

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/fixtures/router.json").is_file(),
                "Requires local week3/fixtures/router.json")
    def test_real_predictors_never_use_simulated_observer(self):
        cfg = Config(
            cards=CARDS,
            styles=True,
            regenerate=0.03,
            revised=True,
            tuned=True,
            refined=True,
            optimized=True,
            local=True,
            horizon=90,
        )
        tasks = workload(60, 101, 90, DEFAULT_MIX)
        with patch(
            "week2.predict.engine.posterior",
            side_effect=AssertionError("used oracle sensor"),
        ):
            for model in ["jev", "routefm", "keyword", *EXPANDED]:
                stats, _, calls = simulate(
                    tasks,
                    101,
                    Options(router=model, target=0.94, router_ms=latency(model, True)),
                    cfg,
                    details=True,
                )
                self.assertEqual(stats["complete"], len(tasks))
                self.assertGreater(stats["retries"], 0)
                for c in calls:
                    self.assertAlmostEqual(
                        c.routing_s, 0.008 if c.retry else latency(model, True) / 1000
                    )
                    if c.retry:
                        continue
                    case = tasks[c.task].case
                    belief, scores = forecast(
                        model, case, c.turn, BANK[case][c.turn]["signal"]
                    )
                    d = c.decision
                    self.assertIsNone(c.observed)
                    for i, (a, row) in enumerate(zip(HIGH_ACTIONS, d["candidates"])):
                        q = (
                            scores[i]
                            if scores
                            else sum(p * x for p, x in zip(belief, a.success))
                        )
                        self.assertAlmostEqual(row["p_first"], q)
                    best = max(r["p_first"] for r in d["candidates"])
                    self.assertEqual(
                        d["expected_s"],
                        min(
                            r["expected_s"]
                            for r in d["candidates"]
                            if r["p_first"] + 1e-12 >= min(0.94, best)
                        ),
                    )

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/fixtures/router.json").is_file(),
                "Requires local week3/fixtures/router.json")
    def test_cache_and_modes(self):
        base = dict(
            users=60,
            policy="predict",
            target=94,
            cards=list(CARDS),
            input=None,
            visible=None,
            horizon=90,
            gap=1,
            cache=True,
            synthetic=False,
            seed=101,
            tuned=True,
            refined=True,
            optimized=True,
        )

        def fetch(**extra):
            return json.loads(gzip.decompress(generate({**base, **extra})))

        j = fetch(router="jev")
        r = fetch(router="routefm")
        self.assertEqual(j["cases"], r["cases"])
        self.assertNotEqual(j["calls"], r["calls"])
        self.assertEqual(fetch(router="jev"), j)
        self.assertEqual(
            fetch(router="routefm", historical=True, fixed=True)["router_ms"],
            latency("routefm", True),
        )
        for bad in (
            dict(synthetic=True),
            dict(optimized=False),
            dict(policy="ideal"),
            dict(historical="1"),
        ):
            with self.assertRaises(ValueError):
                fetch(router="routefm", **bad)

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/results/runs.csv").is_file(),
                "Requires local week3/results/runs.csv")
    def test_paired_coverage(self):
        for name in ("routers", "overhead", "thresholds", "window", "diagnostics"):
            self.assertTrue(FILES["/" + name + ".png"][1].is_file())
        with (OUT / "runs.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 235 + 65 * len(EXPANDED))
        self.assertEqual(
            len(
                {
                    tuple(
                        r[k]
                        for k in ("method", "per_min", "target", "historical", "seed")
                    )
                    for r in rows
                }
            ),
            235 + 65 * len(EXPANDED),
        )
        for rate in (450, 650, 800, 900):
            for seed in SEEDS:
                group = [
                    r
                    for r in rows
                    if (int(r["per_min"]), int(r["seed"])) == (rate, seed)
                ]
                self.assertEqual(
                    len({(r["stream_sha256"], r["steps"], r["calls"]) for r in group}),
                    1,
                )
                self.assertTrue(all(int(r["unique_cases"]) == 120 for r in group))
        with (OUT / "window.csv").open() as f:
            self.assertEqual(len(list(csv.DictReader(f))), 15 + 5 * len(EXPANDED))

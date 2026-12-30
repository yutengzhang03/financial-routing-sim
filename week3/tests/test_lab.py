from unittest import skipUnless
from pathlib import Path
from collections import defaultdict
from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch
import gzip, json
from week2.predict.engine import simulate
from week3.demo.web import generate
from week2.switch.policy import BANK
from week2.switch.mix import workload, CARDS, DEFAULT_MIX
from week3.lab.calibrate import calibrated, fit, fold_map, report
from week3.lab.external import impact
from week3.lab.paired import config, options, MODES, MEASURED
from week3.lab.people import HumanClock, PACES
from week3.lab.summarize import read


class LabTests(TestCase):
    @skipUnless((Path(__file__).resolve().parents[2] / "week3/lab/results/fits.json").is_file(),
                "Requires local week3/lab/results/fits.json")
    def test_independent_folds_and_reliability(self):
        folds = fold_map()
        self.assertEqual(len(folds), 79)
        self.assertEqual(set(folds.values()), set(range(5)))
        self.assertEqual(set(folds), set(map(report, BANK)))
        for m in MEASURED:
            for k in BANK:
                for t in range(len(BANK[k])):
                    p = calibrated(m, k, t)
                    self.assertTrue(len(p) == 10 and all(0 <= x <= 1 for x in p))
        self.assertGreaterEqual(fit([-2, 0, 2], [1, 0.5, 0])[1], 0)

    def test_externality_has_units_of_seconds(self):
        victim = SimpleNamespace(
            estimated_tokens=20, generated=10, end=None, prompt=120
        )
        r = SimpleNamespace(active=[], waiting=[])

        def effect():
            return impact("H", r, 24, prompt=130, new_tokens=100, prefill=0.12)

        self.assertEqual(effect(), 0)
        r.active.append(victim)
        with patch(
            "week3.lab.external.decode_time", side_effect=lambda m, b, c: 0.01 * b
        ):
            self.assertAlmostEqual(effect(), 0.12 + 10 * 0.01)
            victim.end = 9.0
            self.assertEqual(effect(), 0)

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/fixtures/router.json").is_file(),
                "Requires local week3/fixtures/router.json")
    def test_decision_uses_feasible_set(self):
        cfg = config(75)
        tasks = workload(200, 11, 75, DEFAULT_MIX)
        opts = options("luna", "combined")
        stats, h, calls = simulate(tasks, 11, opts, cfg, details=True)
        self.assertGreater(stats["changed_now"], 0)
        for c in calls:
            if c.retry:
                continue
            d = c.decision
            eligible = [
                r for r in d["candidates"] if r["p_first"] + 1e-12 >= opts.target
            ]
            if eligible:
                self.assertEqual(
                    d["objective_s"], min(r["objective_s"] for r in eligible)
                )
            self.assertAlmostEqual(d["objective_s"], d["expected_s"] + d["external_s"])
            self.assertAlmostEqual(
                d["p_first"],
                calibrated("luna", tasks[c.task].case, c.turn)[c.action_id],
            )
        _, _, base = simulate(tasks, 11, replace(opts, external_weight=0), cfg)
        self.assertEqual(len(calls), len(base))

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/fixtures/router.json").is_file(),
                "Requires local week3/fixtures/router.json")
    def test_users_wait_and_clock_ages(self):
        def run(pace):
            c = HumanClock(
                config(900),
                options("decider12", "combined"),
                401,
                PACES[pace],
                240,
                900,
            )
            return c, c.experiment(110)

        clock, row = run("normal")
        self.assertGreater(row["dialogue"], row["machine"])
        self.assertGreater(row["call_rate"], row["rate"])
        self.assertGreater(run("fast")[1]["rate"], run("careful")[1]["rate"])
        sessions = defaultdict(list)
        for c in clock.released:
            sessions[c.task % 65536].append(c)
            if c.next and c.next.start - c.end > 30:
                self.assertEqual(c.next.cached, 0)
        for seq in sessions.values():
            for left, right in zip(seq, seq[1:]):
                self.assertGreater(right.arrival, left.end)

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/fixtures/router.json").is_file(),
                "Requires local week3/fixtures/router.json")
    def test_api_and_no_double_counting(self):
        base = dict(
            users=100,
            seed=101,
            cards=list(CARDS),
            gap=1,
            policy="predict",
            router="decider12",
            target=95,
            synthetic=False,
            local=True,
            optimized=True,
            refined=True,
            tuned=True,
            warmup=300,
            horizon=90,
            input=None,
            visible=None,
            cache=True,
        )
        for mode in MODES:
            raw = json.loads(
                gzip.decompress(generate(dict(base, pace="normal", variant=mode)))
            )
            self.assertEqual(len(raw["machine_s"]), len(raw["arrivals"]))
            self.assertEqual(
                sum(300e6 <= t < 390e6 for t in raw["arrivals"]), raw["stats"]["n"]
            )
            self.assertAlmostEqual(raw["rate"], raw["stats"]["n"] / 90)
            for c in raw["calls"]:
                if c[7] is not None and c[8]:
                    self.assertLessEqual(
                        raw["machine_s"][c[0]],
                        (c[7] - raw["arrivals"][c[0]]) / 1e6 + 0.00001,
                    )
        for extra in [
            dict(pace="slow"),
            dict(pace="fast", fixed=True),
            dict(pace="fast", synthetic=True),
            dict(variant="bad"),
            dict(variant="combined", local=False),
        ]:
            with self.assertRaises(ValueError):
                generate({**base, **extra})

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/lab/results/paired.csv").is_file(),
                "Requires local week3/lab/results/paired.csv")
    def test_archives(self):
        self.assertEqual(len(read("paired.csv")), 480)
        self.assertEqual(len(read("sensitivity.csv")), 200)
        self.assertEqual(len(read("people.csv")), 84)
        for r in read("people.csv"):
            self.assertAlmostEqual(
                float(r["cycle"]) * float(r["rate"]), float(r["users"])
            )
        self.assertTrue(all(float(r["fallback"]) == 0 for r in read("paired.csv")))

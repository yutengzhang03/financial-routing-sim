from unittest import skipUnless
import unittest
from pathlib import Path
from math import isclose

from week2.predict.engine import Options, available_actions, simulate
from week2.predict.solver import ACTIONS, choices, choose, posterior
from week2.switch.policy import Config, stream
from week2.switch.engine import simulate as baseline


class PredictiveRoutingTests(unittest.TestCase):
    def test_ten_actions_and_exact_ensemble_probability(self):
        ids = available_actions(Config().cards, False)
        self.assertEqual(len(ids), 10)
        self.assertEqual(len(available_actions(Config().cards, True)), 6)
        self.assertEqual(len({a.name for a in ACTIONS}), 10)
        # With a perfect detector and independent attempts, success is p + (1-p)*q.
        plans, viable = choices((0.0, 0.0, 1.0), 0.0, 1.0, 0.0, 0.0, ids, 0.95)
        self.assertEqual(len(plans), 100)
        for plan in plans:
            p = ACTIONS[plan.first].success[2]
            if plan.backup is None:
                self.assertEqual(plan.p_final, p)
            else:
                q = ACTIONS[plan.backup].success[2]
                self.assertAlmostEqual(plan.p_final, p + (1 - p) * q)
                self.assertAlmostEqual(plan.trigger, 1 - p)
        costs = [i + 0.1 for i in ids]
        retry = [costs for _ in ids]
        picked = choose(viable, costs, retry)
        self.assertAlmostEqual(
            picked.expected(costs, retry),
            min(p.expected(costs, retry) for p in plans if p.p_final >= 0.95 - 1e-12),
        )

    def test_false_alarm_and_correlated_retry(self):
        ids = tuple(range(10))
        plans, _ = choices((0.0, 1.0, 0.0), 0.0, 0.8, 0.05, 1.0, ids, 0.95)
        for plan in plans:
            if plan.backup is None:
                continue
            p = plan.p_first
            q = ACTIONS[plan.backup].success[1]
            expected = 0.95 * p + 0.05 * min(p, q) + 0.8 * max(q - p, 0)
            self.assertAlmostEqual(plan.p_final, expected)
        all_plans, fallback = choices((0.0, 1.0, 0.0), 1.0, 0.8, 0.05, 0.5, ids, 0.99)
        self.assertLess(max(p.p_final for p in all_plans), 0.99)
        self.assertTrue(all(isclose(p.p_final, max(q.p_final for q in all_plans)) for p in fallback))

    def test_causality_cache_and_no_future_sampling(self):
        tasks = stream(60, 101, 90)
        r, hist, calls = simulate(tasks, 101, details=True)
        self.assertEqual(r["complete"], len(tasks))
        self.assertTrue(any(c.switch for c in calls))
        self.assertTrue(any(c.cached for c in calls))
        self.assertTrue(any(c.retry for c in calls))
        for task, cs in hist:
            when = task.arrival
            for i, c in enumerate(cs):
                self.assertAlmostEqual(c.arrival, when + c.transfer + 0.008)
                self.assertGreaterEqual(c.start, c.arrival)
                if c.switch:
                    self.assertEqual(c.cached, 0)
                if c.retry:
                    self.assertFalse(cs[i - 1].retry)
                    self.assertEqual(cs[i - 1].decision["backup"], ACTIONS[c.action_id].name)
                else:
                    d = c.decision
                    self.assertEqual(len(d["candidates"]), 10)
                    self.assertEqual(d["options"], 100)
                    self.assertAlmostEqual(d["expected_s"], d["first_s"] + d["trigger"] * d["backup_s"])
                    eligible = [p for p in d["candidates"] if p["p_final"] >= d["target"] - 1e-12]
                    if eligible:
                        self.assertAlmostEqual(d["expected_s"], min(p["expected_s"] for p in eligible))
                when = c.end
        # Adding later arrivals cannot change the first decision.
        first = simulate(tasks[:1], 101, details=True)[1][0][1][0].decision
        self.assertEqual(first, hist[0][1][0].decision)
        self.assertAlmostEqual(sum(posterior("math", 0, 0.8)), 1)

    @skipUnless((Path(__file__).resolve().parents[2] / "week2/switch/results/runs.csv").is_file(),
                "Requires local week2/switch/results/runs.csv")
    def test_same_inputs_and_frozen_rule_results(self):
        import csv

        root = Path(__file__).parents[1]
        with (root / "switch/results/runs.csv").open() as f:
            ref = next(
                r
                for r in csv.DictReader(f)
                if r["users"] == "300" and r["seed"] == "101" and r["policy"] == "joint"
            )
        tasks = stream(300, 101)
        result = baseline(tasks, 101, Config("joint"), finish_all=True)
        self.assertEqual(result["mean_s"], float(ref["mean_s"]))
        self.assertEqual(result["correct"], int(ref["correct"]))
        with (root / "predict/results/runs.csv").open() as f:
            rows = [
                r
                for r in csv.DictReader(f)
                if r["users"] == "300" and r["seed"] == "101" and r["target"] == "0.95"
            ]
        for name in ("predict", "ideal"):
            result = simulate(tasks, 101, Options(ideal=name == "ideal"))[0]
            row = next(r for r in rows if r["mode"] == name)
            self.assertEqual(result["mean_s"], float(row["mean_s"]))
            self.assertEqual(result["correct"], int(row["correct"]))
            self.assertEqual(ref["stream_hash"], row["stream_hash"])

    def test_single_pool_and_cutoff(self):
        cfg = Config(cards=(0, 48, 0), horizon=90)
        r, _, calls = simulate(stream(60, 101, 90), 101, cfg=cfg, details=True, finish_all=False)
        self.assertTrue(all(c.model == "M" for c in calls))
        self.assertTrue(all(c.decision["options"] == 16 for c in calls if not c.retry))
        self.assertTrue(all(c.end is None or c.end <= 90 for c in calls))
        self.assertLessEqual(r["complete"], r["tasks"])

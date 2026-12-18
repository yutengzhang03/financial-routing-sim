"""Invariants for the matched model/effort baselines."""

import csv
from types import SimpleNamespace
from unittest import TestCase

from week3.lab.baselines import HIGH, MEASURED, summarize, METRICS
from week3.lab.ideal import IdealClock
from week2.predict.solver import HIGH_ACTIONS
from week3.lab.calibrate import OUT


def read(name):
    with (OUT / (name + ".csv")).open() as f:
        return list(csv.DictReader(f))


class BaselineTests(TestCase):
    def test_selector_ignores_model_scores_and_costs(self):
        choices = tuple(SimpleNamespace(first=i) for i in range(10))
        c = IdealClock("all10", 301)
        self.assertEqual(c.opt.target, 0.0)
        picked = set()
        for i in range(100):
            state = SimpleNamespace(task=SimpleNamespace(id=i), status=[])
            picked.add(c.select(state, None, choices, None, None, None).first)
        self.assertEqual(picked, set(range(10)))
        with self.assertRaises(ValueError):
            c.select(state, None, choices[:-1], None, None, None)
        with self.assertRaises(ValueError):
            IdealClock("all10", 301, router="luna")
        f = IdealClock("feasible10", 301)
        self.assertGreater(f.opt.target, 0)
        self.assertEqual(f.select(state, None, choices[7:8], None, None, None).first, 7)

    def test_matched_results(self):
        rows = read("baseline_runs")
        for v in rows:
            for key in ("rate", "seed"):
                v[key] = int(v[key])
            for key in METRICS:
                v[key] = float(v[key])
            self.assertEqual(sum(int(v[a.name]) for a in HIGH_ACTIONS), int(v["steps"]))
            self.assertAlmostEqual(sum(v[m + "_wait"] for m in "HML"), v["wait"])
        self.assertEqual(len(rows), 400)
        self.assertEqual(len(summarize(rows)), 87)
        with self.assertRaises(ValueError):
            summarize(rows[:-1])
        for x, y in zip(summarize(rows), read("baseline_summary"), strict=True):
            for k in METRICS:
                self.assertAlmostEqual(x[k], float(y[k]))
        self.assertTrue(all(v["below"] == 0 for v in rows if v["router"] == "ideal"))
        self.assertTrue(all(v["below"] > 0 for v in rows if v["router"] == "none"))

    def test_pilot_reference(self):
        summaries = read("baseline_summary")
        for method, acc, seconds in (
            ("all10", 0.68569, 59.92774),
            ("feasible10", 0.92600, 151.96940),
            ("wait", 0.88466, 26.04295),
        ):
            r = next(
                x
                for x in summaries
                if x["method"] == method
                and x["router"] in ("none", "ideal")
                and int(x["rate"]) == HIGH
            )
            self.assertAlmostEqual(float(r["accuracy"]), acc, delta=0.00001)
            self.assertAlmostEqual(float(r["seconds"]), seconds, delta=0.00001)

    def test_prior_series(self):
        ideal = {(x["method"], x["rate"], x["seed"]): x for x in read("ideal_runs")}
        measured = {
            (x["mode"], x["router"], x["seed"]): x
            for x in read("paired")
            if int(x["rate"]) == HIGH
        }
        for x in read("baseline_runs"):
            m, r = x["method"], x["router"]
            if r == "ideal" and m in ("random", "queue", "load", "expected", "cluster"):
                ref = ideal[m, x["rate"], x["seed"]]
            elif r in MEASURED and m in ("expected", "cluster"):
                ref = measured["original" if m == "expected" else m, r, x["seed"]]
            else:
                continue
            self.assertEqual(x["stream"], ref["stream"])
            for k in ("accuracy", "seconds", "wait", "tokens"):
                self.assertAlmostEqual(float(x[k]), float(ref[k]))

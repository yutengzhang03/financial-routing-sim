"""Verify interactive regeneration and retain the archived reference behavior."""

from unittest import skipUnless

import gzip
import json
import unittest
from pathlib import Path

from week2.demo.review import controls, generate, paired
from week2.demo.verification import rates
from week2.predict.web import generate as predict
from week2.switch.web import generate as rules
from week2.switch.policy import Config, stream
from week2.predict.engine import simulate


def rows(**overrides):
    return json.loads(
        gzip.decompress(generate({**controls(), "styles": True, **overrides}))
    )


class ReviewTests(unittest.TestCase):
    @skipUnless((Path(__file__).resolve().parents[2] / "week2/predict/results/examples.json").is_file(),
                "Requires local week2/predict/results/examples.json")
    def test_reproduce_original_examples(self):
        saved = Path(__file__).parents[1] / "predict/results/examples.json"
        baseline = json.loads(saved.read_text())
        cases = json.loads(gzip.decompress(paired(Config(), 0.95)))
        self.assertEqual(len(cases), 6)
        for item in cases:
            for name in ("predict", "ideal"):
                self.assertEqual(item["scenarios"][name], baseline[item["id"]][name])

    def test_decision_math_and_winner(self):
        for item in rows(regenerate=3, target=96):
            for name in ("predict", "ideal"):
                for call in item["scenarios"][name]["calls"]:
                    if call["retry"]:
                        continue
                    d = call["decision"]
                    self.assertEqual(d["options"], 10)
                    options = d["candidates"]
                    self.assertEqual(len(options), 10)
                    good = [x for x in options if x["p_first"] + 1e-12 >= d["target"]]
                    if good:
                        self.assertAlmostEqual(
                            d["expected_s"], min(x["expected_s"] for x in good)
                        )
                        self.assertGreaterEqual(d["p_first"] + 1e-12, d["target"])
                    else:
                        self.assertEqual(
                            d["p_first"], max(x["p_first"] for x in options)
                        )
                    for x in options:
                        self.assertEqual(x["trigger"], 0.03)
                        self.assertEqual(x["action"], x["backup"])
                        self.assertEqual(x["p_first"], x["p_final"])
                        self.assertAlmostEqual(
                            x["expected_s"], x["first_s"] + 0.03 * x["backup_s"]
                        )

    def test_zero_probability(self):
        for item in rows(regenerate=0, target=99):
            for scenario in item["scenarios"].values():
                for call in scenario["calls"]:
                    self.assertFalse(call["retry"])
                    if call.get("decision"):
                        d = call["decision"]
                        self.assertEqual(d["trigger"], 0)
                        self.assertEqual(d["expected_s"], d["first_s"])

    def test_same_model_effort_and_history(self):
        seen = 0
        for item in rows(regenerate=10):
            for scenario in item["scenarios"].values():
                calls = scenario["calls"]
                for i, c in enumerate(calls):
                    if c["retry"]:
                        seen += 1
                        prev = calls[i - 1]
                        self.assertFalse(prev["retry"])
                        self.assertFalse(c["switch"])
                        self.assertGreaterEqual(c["arrival"], prev["done"])
                        for key in ("turn", "model", "effort", "input", "inherited"):
                            self.assertEqual(prev[key], c[key])
        self.assertGreater(seen, 0)

    def test_regeneration_never_consults_correctness(self):
        tasks = stream(80, 101)

        def clicked(cfg):
            _, hist, _ = simulate(tasks, 101, cfg=cfg)
            return {(t.id, c.turn) for t, calls in hist for c in calls if c.retry}

        a = clicked(Config(regenerate=0.1, detection=0, false_alarm=0))
        b = clicked(Config(regenerate=0.1, detection=1, false_alarm=1))
        self.assertTrue(a)
        self.assertEqual(a, b)

    def test_default_and_custom_rate(self):
        self.assertEqual(controls(), dict(regenerate=3, target=94, local=True, tuned=True, refined=True))
        common = dict(
            users=60,
            cards=[36, 10, 2],
            horizon=90,
            input=None,
            visible=None,
            gap=1,
            cache=True,
        )
        for api, extras in [
            (predict, dict(policy="predict", target=95)),
            (rules, dict(policy="joint")),
        ]:

            def run(**params):
                return json.loads(gzip.decompress(api({**common, **extras, **params})))[
                    "calls"
                ]

            self.assertEqual(run(), run(regenerate=3))
            self.assertFalse(any(c[10] for c in run(regenerate=0)))
            self.assertTrue(any(c[10] for c in run(regenerate=10)))
            with self.assertRaises(ValueError):
                run(detection=80, false_alarm=5)

    def test_bad_parameters(self):
        for v in (-1, 11, 3.1, True, "3", None):
            with self.assertRaises(ValueError):
                rates({"regenerate": v})
        with self.assertRaises(ValueError):
            generate({**controls(), "target": 199})

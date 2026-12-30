from unittest import skipUnless
from pathlib import Path
import csv
import unittest
from decimal import Decimal
from week3.openai_decisions import answer_map, usage_cost
from week3.study import OUT


class LunaTests(unittest.TestCase):
    def test_token_subsets(self):
        usage = dict(
            input_tokens=100,
            output_tokens=9,
            input_tokens_details=dict(cached_tokens=10, cache_write_tokens=25),
        )
        self.assertEqual(usage_cost(usage), Decimal("0.000009725"))
        with self.assertRaises(ValueError):
            usage_cost(dict(usage, input_tokens=5))

    def test_order_and_refusal(self):
        questions = [
            dict(name=name, choices=[dict(value="a"), dict(value="b")])
            for name in ("route", "difficulty")
        ]
        answers = [
            dict(
                type="choice",
                name=q["name"],
                choice="a",
                confidence=0.5,
                probabilities=[
                    dict(value="b", probability=0.1),
                    dict(value="a", probability=0.9),
                ],
            )
            for q in questions
        ]
        self.assertEqual(answer_map(answers, questions)["route"][1]["b"], 0.1)
        answers[0]["type"] = "refusal"
        with self.assertRaises(ValueError):
            answer_map(answers, questions)

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/results/luna_usage.csv").is_file(),
                "Requires local week3/results/luna_usage.csv")
    def test_ledger(self):
        with (OUT / "luna_usage.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([int(r["index"]) for r in rows], list(range(427)))
        with (OUT / "api_summary.csv").open() as f:
            agg = next(r for r in csv.DictReader(f) if r["model"] == "luna")
        self.assertEqual(
            sum(int(x["input_tokens"]) for x in rows), int(agg["input_tokens"])
        )
        total = sum(Decimal(r["usd"]) for r in rows)
        self.assertEqual(total, Decimal(agg["usd"]))
        self.assertLessEqual(total, Decimal(".20"))

from unittest import skipUnless
from pathlib import Path
import csv
import unittest
from copy import deepcopy
from decimal import Decimal

from week3.pilot import load as pilot
from week3.router import (
    full_menu,
    EXPANDED,
    expanded,
    validate_expanded,
    forecast,
    latency,
)
from week3.study import OUT, run
from week2.switch.policy import BANK


class ExpansionTests(unittest.TestCase):
    @skipUnless((Path(__file__).resolve().parents[2] / "week3/fixtures/expanded.json").is_file(),
                "Requires local week3/fixtures/expanded.json")
    def test_matched_subset_and_timing(self):
        for m in EXPANDED:
            self.assertEqual(latency(m, False), 8)
            self.assertEqual(latency(m, True), expanded()[m]["ms"])
            self.assertEqual(sum(map(len, expanded()[m]["cases"].values())), 427)
            if m == "luna":
                self.assertTrue(expanded()[m]["version"].startswith("gpt-6-luna"))
                continue
            if m in ("decider12", "flash12"):
                self.assertIn("v1.2-", expanded()[m]["version"])
                continue
            for case in pilot()["cases"]:
                for t, step in enumerate(BANK[case]):
                    self.assertEqual(
                        forecast("pilot-" + m, case, t, step["signal"]),
                        forecast(m, case, t, step["signal"]),
                    )
        self.assertEqual(set(full_menu()), {"jev", "routefm", *EXPANDED})
        for m in ("lingdt", "flash", "decider", "pilot-unknown"):
            with self.assertRaises(ValueError):
                latency(m, True)

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/fixtures/expanded.json").is_file(),
                "Requires local week3/fixtures/expanded.json")
    def test_strict_coverage(self):
        a = deepcopy(expanded())
        a["drex"]["cases"].popitem()
        with self.assertRaises(ValueError):
            validate_expanded(a)
        b = deepcopy(expanded())
        b["joey"]["cases"][next(iter(BANK))][0] = [0, 0, 0]
        with self.assertRaises(ValueError):
            validate_expanded(b)

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/results/api_summary.csv").is_file(),
                "Requires local week3/results/api_summary.csv")
    def test_report(self):
        with (OUT / "api_summary.csv").open() as f:
            records = list(csv.DictReader(f))
        self.assertEqual({r["model"] for r in records}, set(EXPANDED))
        self.assertEqual(
            sum(Decimal(r["usd"]) for r in records if r["model"] in ("drex", "joey")),
            Decimal("0.04468471"),
        )
        self.assertLessEqual(
            sum(
                Decimal(r["usd"])
                for r in records
                if r["model"] in ("nemotron", "decider12", "flash12")
            ),
            Decimal(".12"),
        )
        for r in records:
            self.assertEqual(int(r["turns"]), 427)
            self.assertEqual(
                sum(int(r[k + "_hits"]) for k in ["lookup", "single", "multi"]),
                int(r["hits"]),
            )
            self.assertEqual(
                sum(int(r["pred_" + k]) for k in ["lookup", "single", "multi"]), 427
            )
        with (OUT / "runs.csv").open() as f:
            rows = [r for r in csv.DictReader(f) if r["method"] in EXPANDED]
        self.assertEqual(len(rows), len(EXPANDED) * 65)
        for method in EXPANDED:
            fresh = run((450, 101, method, 94, False))
            ref = next(
                r
                for r in rows
                if r["method"] == method
                and r["per_min"] == "450"
                and r["seed"] == "101"
                and r["historical"] == "0"
            )
            self.assertEqual(ref["stream_sha256"], fresh["stream_sha256"])
            self.assertEqual(float(ref["mean_s"]), fresh["mean_s"])
            self.assertEqual(int(ref["correct"]), fresh["correct"])

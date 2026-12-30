from unittest import skipUnless
from pathlib import Path
import unittest
import csv, json, gzip
from copy import deepcopy
from collections import Counter
from week3.demo.server import FILES
from week3.demo.web import generate
from week2.switch.policy import BANK
from week3.router import forecast, latency
from week3.pilot import load, validate, menu, workload
from week3.study import OUT


class PilotTests(unittest.TestCase):
    @skipUnless((Path(__file__).resolve().parents[2] / "week3/fixtures/pilot.json").is_file(),
                "Requires local week3/fixtures/pilot.json")
    def test_coverage(self):
        d = load()
        self.assertEqual(
            Counter(s["difficulty"] for k in d["cases"] for s in BANK[k]),
            {0: 4, 1: 4, 2: 4},
        )
        self.assertEqual(
            len(set(x.split("_", 1)[1].rsplit("/", 1)[0] for x in d["cases"])), 4
        )
        for m in menu():
            self.assertEqual(latency(m, False), 8)
            self.assertGreater(latency(m, True), 0)
            for k in d["cases"]:
                for t, s in enumerate(BANK[k]):
                    probs, actions = forecast(m, k, t, s["signal"])
                    self.assertAlmostEqual(sum(probs), 1)
                    if m in ("pilot-jev", "pilot-routefm"):
                        self.assertEqual(
                            (probs, actions), forecast(m[6:], k, t, s["signal"])
                        )
                    else:
                        self.assertIsNone(actions)
            other = next(k for k in BANK if k not in d["cases"])
            with self.assertRaises(ValueError):
                forecast(m, other, 0, "math")
        broken = deepcopy(d)
        broken["models"]["pilot-jev"]["turns"][d["cases"][0]].pop()
        with self.assertRaises(ValueError):
            validate(broken)

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/fixtures/pilot.json").is_file(),
                "Requires local week3/fixtures/pilot.json")
    def test_paired_workload(self):
        cases = load()["cases"]
        tasks = workload(450, 101, 90)
        self.assertTrue(
            all(
                {t.case for t in tasks[i : i + 4]} == set(cases)
                for i in range(0, len(tasks) - 3, 4)
            )
        )
        for fixed in (True, False):
            base = dict(
                seed=101,
                policy="predict",
                target=94,
                synthetic=False,
                users=60,
                cards=[36, 10, 2],
                warmup=0,
                horizon=90,
                cache=True,
                gap=1,
                input=None,
                visible=None,
                optimized=True,
                refined=True,
                tuned=True,
                historical=True,
                fixed=fixed,
            )
            # Archived pilot data remains auditable but cannot drive a full replay.
            for m in menu():
                with self.assertRaises(ValueError):
                    generate(dict(base, router=m))
            for m in (
                "jev",
                "routefm",
                "joey",
                "drex",
                "decider12",
                "flash12",
                "nemotron",
                "luna",
            ):
                data = json.loads(gzip.decompress(generate(dict(base, router=m))))
                self.assertEqual(data["router"], m)
                self.assertEqual(data["router_ms"], latency(m, True))
                self.assertTrue(set(data["cases"]) - set(cases))
                self.assertTrue(set(data["cases"]) <= set(BANK))
                with self.assertRaises(ValueError):
                    generate(dict(base, router=m, synthetic=True))

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/results/pilot_runs.csv").is_file(),
                "Requires local week3/results/pilot_runs.csv")
    def test_report(self):
        self.assertNotIn("/pilot.png", FILES)
        with (OUT / "pilot_runs.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), len(menu()) * 10)
        for seed in range(101, 106):
            group = [r for r in rows if int(r["seed"]) == seed]
            self.assertEqual(len({(r["stream"], r["calls"]) for r in group}), 1)
            self.assertEqual({r["model"] for r in group}, set(menu()))
            self.assertTrue(all(int(r["steps"]) == int(r["tasks"]) * 3 for r in group))

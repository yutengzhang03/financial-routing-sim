import unittest
from decimal import Decimal
from week3.cross.measured import MEASURED, local, api, grid, job
from week3.cross.common import read


class MeasuredCrossTests(unittest.TestCase):
    def test_version_coverage_and_usage(self):
        ids = {
            r["id"]
            for r in read("items.csv")
            if r["dataset"] != "ConvFinQA" and r["part"] == "eval"
        }
        self.assertEqual(set(local()), ids)
        self.assertTrue(
            all(
                len(score) == 10 and all(0 <= x <= 1 for x in score)
                for score in local().values()
            )
        )
        self.assertEqual(
            set(api()), {(m, i) for m in MEASURED if m != "routefm" for i in ids}
        )
        rows = read("api.csv")
        self.assertEqual(len({r["request_sha256"] for r in rows}), 4200)
        for name in set(MEASURED) - {"routefm"}:
            self.assertEqual(
                len({r["version"] for r in rows if r["router"] == name}), 1
            )
        total = sum(Decimal(r["usd"]) for r in rows)
        self.assertEqual(total, sum(Decimal(r["usd"]) for r in read("usage.csv")))
        self.assertLessEqual(total, Decimal("0.50"))

    def test_replay_pairs(self):
        rows = read("measured_api.csv") + read("measured_cached.csv")
        expected = {
            (d, m, float(q), z, p) for d, m, q, z, p in grid("cached") + grid("api")
        }
        self.assertEqual(len(rows), len(expected))
        base = {
            (r["dataset"], float(r["rate"]), int(r["seed"])): r
            for r in read("runs.csv")
            if r["scenario"] == "natural" and r["method"] == "expected"
        }
        for r in rows:
            key = (
                r["dataset"],
                r["router"],
                float(r["rate"]),
                int(r["seed"]),
                r["method"],
            )
            expected.remove(key)
            ref = base[key[0], key[2], key[3]]
            self.assertEqual((ref["stream"], ref["calls"]), (r["stream"], r["calls"]))
        self.assertFalse(expected)
        for d, m in (("FinQA", "decider12"), ("TAT-QA", "routefm")):
            out, _ = job((d, m, 15, 301, "cluster"))
            ref = next(
                r
                for r in rows
                if (
                    r["dataset"],
                    r["router"],
                    float(r["rate"]),
                    int(r["seed"]),
                    r["method"],
                )
                == (d, m, 15, 301, "cluster")
            )
            self.assertAlmostEqual(float(ref["seconds"]), out["seconds"])
            self.assertAlmostEqual(float(ref["accuracy"]), out["accuracy"])

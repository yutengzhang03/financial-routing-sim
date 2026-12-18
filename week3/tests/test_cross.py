import unittest
from week3.cross.common import DATASETS, read
from week3.cross.experiment import stream, lengths, validate, key, CASES, run
from week3.cross.prepare import arithmetic, company, partition, BANK, SHARED
from week2.baseline.day3 import CASES as reference


class CrossTests(unittest.TestCase):
    def test_no_overlap(self):
        rows = read("items.csv")
        self.assertEqual(len(rows), len({r["id"] for r in rows}))
        evals = {
            d: [r for r in rows if r["dataset"] == d and r["part"] == "eval"]
            for d in DATASETS
        }
        blocked = {company(i) for i in set(BANK) | set(partition())}
        self.assertEqual([len(v) for v in evals.values()], [427, 300, 300])
        for ds in DATASETS[1:]:
            self.assertEqual(
                sum(r["part"] == "reserve" and r["dataset"] == ds for r in rows), 60
            )
            self.assertFalse(
                any(r["issuer"] in blocked | SHARED for r in rows if r["dataset"] == ds)
            )
            for field in (
                "issuer",
                "report",
                "question_hash",
                "table_hash",
                "prompt_hash",
            ):
                selected = {r[field] for r in evals[ds]}
                others = {
                    r[field]
                    for r in rows
                    if r["dataset"] != ds or r["part"] == "reserve"
                }
                self.assertFalse(selected & others)
            self.assertEqual(len(set(r["prompt_hash"] for r in evals[ds])), 300)
        for r in evals["ConvFinQA"]:
            case, turn = r["id"].rsplit("@", 1)
            for m in "HML":
                self.assertEqual(
                    int(r[m + "_prompt"]),
                    int(reference[case, m][int(turn) - 1]["input"]),
                )

    def test_numbers(self):
        self.assertEqual(arithmetic("(-1,021.4 - -212) / 22 * 100"), 3)
        self.assertEqual(arithmetic("($1,402-$276)"), 1)
        self.assertIsNone(arithmetic("foo(7)"))
        self.assertIsNone(arithmetic("8%"))

    def test_replay_integrity(self):
        rows = read("runs.csv")
        for r in rows:
            for k in ("n", "calls", "seed"):
                r[k] = int(r[k])
            r["rate"] = float(r["rate"])
            self.assertGreaterEqual(float(r["seconds"]), float(r["wait"]))
        validate(rows)
        with self.assertRaises(ValueError):
            validate(rows[:-1])
        for d in DATASETS:
            actual, _ = run((d, "natural", 15, 301, "cluster"))
            stored = next(
                r
                for r in rows
                if r["dataset"] == d
                and r["rate"] == 15
                and r["scenario"] == "natural"
                and r["seed"] == 301
                and r["method"] == "cluster"
            )
            for k in ("seconds", "accuracy", "wait", "wait_p95", "p95"):
                self.assertAlmostEqual(actual[k], float(stored[k]))
            self.assertEqual(actual["stream"], stored["stream"])

    def test_no_cross_task_leakage(self):
        rows = [r for r in read("items.csv") if r["dataset"] == "FinQA"]
        with self.assertRaises(ValueError):
            stream(rows, "natural", 15, 301)
        item = rows[0]
        with self.assertRaises(ValueError):
            with lengths([item, item]):
                pass
        self.assertNotIn((key(item), "H"), CASES)
        with lengths([item]):
            self.assertEqual(CASES[key(item), "M"][0]["input"], int(item["M_prompt"]))
        self.assertNotIn((key(item), "M"), CASES)

    def test_budget(self):
        g = [r for r in read("budget.csv") if r["part"] == "eval"]
        self.assertEqual(sum(int(r["calls"]) for r in g), 4200)
        self.assertTrue(all(float(r["usd"]) > 0 for r in g))

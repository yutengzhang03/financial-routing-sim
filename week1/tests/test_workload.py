"""Statistical and information-boundary checks for workload proxies."""
import math
import statistics
import unittest
from unittest.mock import patch

from week1.workload import generate, make_reference_jobs, median_input, TASKS, MIXES, OUTPUT_MEANS, INPUT_CAP


class WorkloadTests(unittest.TestCase):
    def test_reproducible_and_has_no_quality_or_real_company_content(self):
        rows = generate("production", 10, .5, n=100)
        self.assertEqual(rows, generate("production", 10, .5, n=100))
        self.assertEqual(len({r["id"] for r in rows}), 100)
        self.assertTrue(all(a["arrival"] < b["arrival"] for a, b in zip(rows, rows[1:])))
        self.assertTrue(all(not ({"correct", "quality", "difficulty", "company", "prompt"} & set(r)) for r in rows))
        self.assertTrue(all(r["output_tokens"] <= r["output_budget"] for r in rows))

    def test_rate_change_does_not_change_job_content(self):
        slow = generate("production", 7, .5, n=100)
        fast = generate("production", 7, 2.0, n=100)
        for a,b in zip(slow,fast):
            self.assertEqual({k:v for k,v in a.items() if k!="arrival"}, {k:v for k,v in b.items() if k!="arrival"})
            self.assertAlmostEqual(a["arrival"], b["arrival"]*4)

    def test_output_sensitivity_preserves_inputs_and_arrivals(self):
        base = generate("doc_heavy", 12, .3, n=100)
        long = generate("doc_heavy", 12, .3, n=100, output_scale=4, output_budget=32768)
        for a,b in zip(base,long):
            for key in ("id","arrival","task","input_tokens","raw_input_tokens"):
                self.assertEqual(a[key], b[key])
            self.assertLessEqual(abs(4*a["raw_output_tokens"]-b["raw_output_tokens"]),2)

    def test_source_means_are_not_used_as_lognormal_medians(self):
        rows = generate("production", 22, 1.0, n=30000, output_budget=1000000)
        # Independent check: a lognormal with correct mean adjustment should
        # recover each source mean, despite median falling below that mean.
        for task, target in TASKS.items():
            values=[r["raw_input_tokens"] for r in rows if r["task"]==task]
            self.assertLess(abs(statistics.mean(values)/target-1),.07)
            self.assertLess(statistics.median(values),target)

    def test_clipping_is_auditable_and_does_not_drop_requests(self):
        rows=generate("doc_heavy",31,1.0,n=500,tail_sigma=2.0,output_scale=100,output_budget=32)
        self.assertEqual(len(rows),500)
        self.assertTrue(any(r["truncated_input"] for r in rows))
        self.assertTrue(any(r["capped_output"] for r in rows))
        for row in rows:
            self.assertEqual(row["truncated_input"], row["raw_input_tokens"]>INPUT_CAP)
            self.assertEqual(row["capped_output"], row["raw_output_tokens"]>32)

    def test_reference_and_synthetic_median(self):
        rows=make_reference_jobs(n=32)
        self.assertTrue(all(r["arrival"]==0 for r in rows))
        self.assertEqual(median_input("short"),median_input("short"))
        self.assertLess(median_input("short"),median_input("doc_heavy"))
        self.assertEqual(sum(MIXES["production"].values()),1.0)

    def test_invalid_controls_fail(self):
        for kwargs in ({"rate_rps":0},{"rate_rps":float('nan')},{"n":0},{"n":True},{"tail_sigma":-1},{"output_scale":0},{"output_budget":8},{"deadline_s":-1}):
            values={"mix":"short","seed":1,"rate_rps":1.0,**kwargs}
            with self.assertRaises(ValueError):generate(**values)


if __name__=="__main__":unittest.main()

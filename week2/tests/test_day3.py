"""Checks for the D3 comparison's budget and observation denominators."""
from collections import Counter
import unittest

from week2.baseline.day3 import CASES, SETTINGS, Task, describe, shuffled_schedule, split_cases


class Day3Tests(unittest.TestCase):
    def test_offline_shuffle_matches_the_entire_budget_for_each_task(self):
        _, evaluation = split_cases()
        tasks = [Task(str(i), case, model, 0) for model in "HML"
                 for i, case in enumerate(evaluation[:12], start="HML".index(model)*12)]
        selector = shuffled_schedule(tasks, 101)
        for task in tasks:
            turns = CASES[task.case,task.model]
            rules = SETTINGS["models"][task.model]["roles"]
            expected = Counter(rules[t["role"]] for t in turns)
            actual = Counter(selector(task, i) for i in range(len(turns)))
            self.assertEqual(actual, expected)

    def test_mature_denominator_includes_late_and_unfinished(self):
        def task(deadline, finish):
            return dict(deadline_s=deadline,completed_s=finish,latency_s=finish,turns=[],
                        status="complete" if finish is not None else "in_progress")
        traces = [task(50,20),task(65,80),task(100,None),task(120,90),task(140,None)]
        summary = describe(traces, horizon=100)
        self.assertEqual(summary["mature"],3)
        self.assertEqual(summary["on_time_rate"],1/3)
        self.assertEqual(summary["coverage"],3/5)

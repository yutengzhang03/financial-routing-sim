import unittest
from dataclasses import replace

from week2.baseline.day4 import PREFIXES
from week2.baseline.day3 import CASES
from week2.baseline.replay import Task
from week2.switch.engine import simulate
from week2.switch.policy import BANK, Config, chain, stream
from week2.switch.web import generate

MRO = "Single_MRO/2009/page_139.pdf-1"


class SwitchingTests(unittest.TestCase):
    def test_the_four_policies_share_the_first_model(self):
        for case in BANK:
            task = Task(1, case, "H", 0)
            models = []
            for name in ("entry", "entry_step", "model", "joint"):
                cfg = Config(name, retry=False)
                calls = chain(task, 5, cfg, cfg.layout)
                models.append(calls[0].model)
                if name in ("entry", "entry_step"):
                    self.assertEqual(len({c.model for c in calls}), 1)
                if name in ("entry", "model"):
                    self.assertFalse(any(c.high for c in calls))
            self.assertEqual(len(set(models)), 1)

    def test_target_tokenizer_and_transfer_before_queue(self):
        task = Task(0, MRO, "M", 0.0)
        cfg = Config(retry=False)
        result, _, calls = simulate([task], 1, cfg, trace=True)
        self.assertEqual([c.model for c in calls], list("LLMH"))
        self.assertEqual(result["switches"], 2)
        self.assertEqual(calls[1].cached, PREFIXES["L", MRO, 2] // 16 * 16)
        self.assertEqual(result["complete"], 1)
        for a, b in zip(calls, calls[1:]):
            self.assertAlmostEqual(b.arrival, a.end + b.transfer)
            self.assertLessEqual(b.arrival, b.start)
            if b.switch:
                self.assertEqual(b.cached, 0)
                self.assertEqual(b.prompt, b.processed)
                self.assertGreater(b.transfer, 0)
        old = CASES[MRO, "H"]
        self.assertEqual(int(old[3]["input"]), 1014)
        expanded = sum(c.visible-int(r["reference"]) for c,r in zip(calls[:3],old[:3]))
        self.assertEqual(calls[-1].prompt, 1014 + expanded)
        partial, _, released = simulate([task], 1, replace(cfg, horizon=calls[1].end + 0.001), trace=True)
        self.assertEqual(len(released), 2)
        self.assertEqual(partial["pending"], 1)

    def test_false_alarm_and_correction_after_inherited_error(self):
        # The first MRO instance in seed 101 misses an upstream subtraction error.
        t = Task(184, MRO, "H", 0)
        cfg = Config()
        calls = chain(t, 101, cfg, cfg.layout)
        self.assertFalse(calls[2].correct)
        self.assertTrue(calls[3].inherited)
        self.assertTrue(calls[4].retry and calls[4].correct)
        self.assertEqual(len(calls), 5)
        cfg = replace(cfg, false_alarm=1.0, detection=1.0)
        forced = chain(t, 101, cfg, cfg.layout)
        self.assertEqual(len(forced), 8)
        self.assertEqual(sum(c.retry for c in forced), 4)

    def test_censoring_and_sampling(self):
        tasks = stream(600, 101, 90)
        result, plans, calls = simulate(tasks, 101, Config(horizon=90), trace=True)
        full, cohort, _ = simulate(tasks, 101, Config(horizon=90), trace=True, finish_all=True)
        self.assertEqual(full["pending"], 0)
        self.assertEqual(full["complete"], len(tasks))
        self.assertEqual(full["accuracy"], result["offered_accuracy"])
        self.assertAlmostEqual(full["mean_s"], sum(cs[-1].end - t.arrival for t, cs in cohort) / len(tasks))
        self.assertTrue(any(cs[-1].end > 90 for _, cs in cohort))
        self.assertEqual(Config().layout, {"H": 9, "M": 9, "L": 3})
        self.assertEqual(result["complete"] + result["pending"], len(tasks))
        self.assertEqual(sum(c.generated for c in calls), result["generated"])
        self.assertFalse(any(c.end is not None and c.end > 90 for c in calls))

    def test_zero_pool(self):
        cfg = Config(cards=(0, 0, 48), horizon=90)
        _, _, calls = simulate(stream(60, 101, 90), 101, cfg, trace=True)
        self.assertTrue(all(c.model == "L" and c.replica < 48 for c in calls))
        with self.assertRaises(ValueError):
            generate(
                dict(
                    policy="H",
                    users=60,
                    cards=[0, 0, 48],
                    input=None,
                    visible=None,
                    horizon=90,
                    gap=1,
                    cache=True,
                )
            )

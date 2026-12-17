"""Check workload mix, paired arrivals, routing and model assumptions."""

from collections import Counter
import gzip
import json
import unittest
from week2.switch.mix import CLASS, DEFAULT_MIX, GROUPS, CARDS, workload, validate
from week2.switch.policy import Config, stream, probability, SETTINGS
from week2.predict.solver import REVISED_ACTIONS
from week2.predict.web import generate as predict
from week2.switch.web import generate as rule


class TaskMixTests(unittest.TestCase):
    def test_whole_dialogues_and_unchanged_arrivals(self):
        self.assertEqual(tuple(map(len, GROUPS)), (47, 39, 34))
        base = stream(450, 101)
        for mix in (DEFAULT_MIX, (0, 100, 0), (97, 1, 2), (0, 0, 100), (100, 0, 0)):
            group = workload(450, 101, 180, mix)
            self.assertEqual([t.arrival for t in group], [t.arrival for t in base])
            self.assertEqual(group, workload(450, 101, 180, mix))
            counts = Counter(CLASS[t.case] for t in group)
            for i, v in enumerate(mix):
                self.assertLess(abs(counts[i] - len(base) * v / 100), 1)
                if not v:
                    self.assertEqual(counts[i], 0)

    def test_same_tasks_across_methods_and_cache_keys(self):
        args = dict(
            users=60,
            cards=list(CARDS),
            gap=1,
            input=None,
            visible=None,
            horizon=90,
            cache=True,
        )
        for mix in ([10, 20, 70], [100, 0, 0], [0, 0, 100]):
            test = dict(args, mix=mix)
            p = json.loads(
                gzip.decompress(predict(dict(test, policy="predict", target=95)))
            )
            r = json.loads(gzip.decompress(rule(dict(test, policy="joint"))))
            self.assertEqual(p["cases"], r["cases"])
            self.assertEqual(p["task_counts"], r["task_counts"])
            self.assertTrue(all(mix[CLASS[case]] for case in p["cases"]))

    def test_invalid_mix_and_no_model_preference(self):
        for bad in (
            None,
            [40, 30],
            [0, 0, 101],
            [-1, 100, 1],
            [True, 49, 50],
            [0, 99, 1.0],
        ):
            with self.assertRaises(ValueError):
                validate(bad)
        with self.assertRaises(ValueError):
            predict(
                dict(
                    users=60,
                    cards=list(CARDS),
                    gap=1,
                    input=None,
                    visible=None,
                    horizon=90,
                    cache=True,
                    policy="small",
                    target=95,
                )
            )

    def test_same_probabilities_in_rules_and_optimizer(self):
        shared = 0
        for a in REVISED_ACTIONS:
            roles = SETTINGS["models"][a.model]["roles"]
            if a.level in (roles["light"], roles["review"]):
                shared += 1
                for i, v in enumerate(a.success):
                    self.assertAlmostEqual(
                        v, probability(a.model, a.level == roles["review"], i, 1, True)
                    )
        self.assertEqual(shared, 6)


class PressureTests(unittest.TestCase):
    def test_fixed_replenishes_whole_tasks_only(self):
        for method, policy in ((predict, "predict"), (rule, "joint")):
            params = dict(
                users=150,
                policy=policy,
                cards=list(CARDS),
                input=None,
                visible=None,
                horizon=180,
                cache=True,
                gap=1,
                fixed=True,
                mix=[100, 0, 0],
            )
            if method is predict:
                params["target"] = 95
            view = json.loads(gzip.decompress(method(params)))
            self.assertIsNone(view["rate"])
            self.assertEqual(view["stats"]["pending"], 150)
            self.assertEqual(view["task_counts"][1:], [0, 0])
            submitted = view["arrivals"]
            self.assertEqual(submitted, sorted(submitted))
            ends = sorted(e[7] for e in view["calls"] if e[7] is not None and e[8])
            for t in (30, 45, 75, 89, 179):
                self.assertEqual(
                    sum(a <= t * 10**6 for a in submitted)
                    - sum(a <= t * 10**6 for a in ends),
                    150,
                )
            self.assertGreater(len(ends), 150)
            self.assertEqual(len(ends), len(submitted) - 150)
            self.assertTrue(all(t in set(submitted) for t in ends))

    def test_modes_reject_malformed_control(self):
        with self.assertRaises(ValueError):
            predict(
                dict(
                    users=80,
                    policy="predict",
                    cards=list(CARDS),
                    input=None,
                    visible=None,
                    horizon=90,
                    cache=True,
                    gap=1,
                    fixed=1,
                    target=95,
                )
            )

    def test_stratified_blocks(self):
        from week2.switch.pressure import case_source

        cases = case_source(42, (60, 25, 15))
        for _ in range(10):
            self.assertEqual(
                Counter(CLASS[next(cases)] for _ in range(100)), {0: 60, 1: 25, 2: 15}
            )

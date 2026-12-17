"""Replays of the pre-change matrices must remain independent of the new default."""

import unittest
from week2.demo.distribution import assumptions
from week2.demo.review import controls
from week2.demo.verification import rates
from week2.predict.engine import Options, simulate
from week2.predict.solver import action_table, posterior
from week2.switch.mix import CARDS, DEFAULT_MIX, workload
from week2.switch.policy import Config, probability, SETTINGS


class RefinementTests(unittest.TestCase):
    def test_shapes_and_only_four_affected_actions(self):
        old = action_table(True, True)
        new = action_table(True, True, True)
        shown = assumptions(True, True)
        self.assertEqual(len(new), 10)
        self.assertEqual(
            [a.name for a, b in zip(old, new) if a.success != b.success],
            ["L/on_short", "L/on_long", "M/low", "M/high"],
        )
        for a, b, s in zip(old, new, shown):
            self.assertEqual(b.success, s["success"])
            self.assertTrue(
                all(0 <= y - x < 0.046 for x, y in zip(a.success, b.success))
            )
            self.assertTrue(1 >= b.success[0] >= b.success[1] >= b.success[2] >= 0)
            roles = SETTINGS["models"][b.model]["roles"]
            if b.level in (roles["light"], roles["review"]):
                for d, rate in enumerate(b.success):
                    self.assertAlmostEqual(
                        rate,
                        probability(
                            b.model, b.level == roles["review"], d, 1, True, True, True
                        ),
                    )

    def test_eligibility_and_cached_profiles(self):
        tasks = workload(450, 101, 90, DEFAULT_MIX)
        self.assertEqual(controls()["target"], 94)
        self.assertTrue(controls()["refined"])
        runs = []
        for profile in (False, True, False):
            cfg = Config(
                cards=CARDS,
                styles=True,
                revised=True,
                tuned=True,
                local=True,
                regenerate=0.03,
                refined=profile,
                horizon=90,
            )
            _, _, calls = simulate(tasks, 101, Options(target=0.94), cfg, details=True)
            table = action_table(True, True, profile)
            runs.append([c.action_id for c in calls if not c.retry])
            for c in calls:
                if c.retry:
                    continue
                d = c.decision
                for row, a in zip(d["candidates"], table):
                    self.assertAlmostEqual(
                        row["p_first"],
                        sum(q * w for w, q in zip(a.success, d["difficulty_weights"])),
                    )
                self.assertEqual(
                    d["expected_s"],
                    min(
                        row["expected_s"]
                        for row in d["candidates"]
                        if row["p_first"] + 1e-12 >= 0.94
                    ),
                )
        self.assertEqual(runs[0], runs[2])
        self.assertNotEqual(runs[0], runs[1])

    def test_bad_profiles(self):
        for v in (0, 1, None, "true"):
            with self.assertRaises(ValueError):
                rates({"refined": v})
        with self.assertRaises(ValueError):
            rates({"refined": True, "tuned": False})

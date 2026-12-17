"""The router, simulator and displayed quality table must use identical assumptions."""

from dataclasses import replace
import unittest
from week2.demo.distribution import assumptions
from week2.demo.verification import rates
from week2.predict.solver import action_table
from week2.predict.engine import simulate, Options
from week2.switch.policy import Config, SETTINGS, probability, stream
from week2.switch.mix import CARDS


class TuningTests(unittest.TestCase):
    def test_profiles(self):
        for tuned in (True, False):
            table = action_table(True, tuned)
            self.assertEqual(len(table), 10)
            shown = assumptions(tuned)
            last = {}
            for row, a in zip(shown, table):
                self.assertEqual(
                    (row["model"], row["level"], row["success"]),
                    (a.model, a.level, a.success),
                )
                self.assertTrue(1 >= a.success[0] >= a.success[1] >= a.success[2] >= 0)
                self.assertTrue(
                    all(x <= y for x, y in zip(last.get(a.model, (0, 0, 0)), a.success))
                )
                last[a.model] = a.success
                roles = SETTINGS["models"][a.model]["roles"]
                if a.level in (roles["light"], roles["review"]):
                    for d, q in enumerate(a.success):
                        self.assertAlmostEqual(
                            q,
                            probability(
                                a.model, a.level == roles["review"], d, 1, True, tuned
                            ),
                        )
        self.assertEqual(assumptions(True)[-3:], assumptions(False)[-3:])
        self.assertNotEqual(assumptions(True)[0], assumptions(False)[0])

    def test_local_threshold_is_not_an_oracle(self):
        tasks = stream(100, 101, 120)
        cfg = Config(
            cards=CARDS, regenerate=0.03, revised=True, styles=True, horizon=120
        )
        for tuned, local in [
            (True, True),
            (False, False),
            (False, True),
            (True, False),
        ]:
            _, _, calls = simulate(
                tasks,
                101,
                Options(target=0.94),
                replace(cfg, tuned=tuned, local=local),
                details=True,
            )
            table = action_table(True, tuned)
            self.assertTrue(any(c.inherited for c in calls))
            self.assertTrue(all(not c.correct for c in calls if c.inherited))
            self.assertEqual(
                any(c.decision["inherited_risk"] > 0 for c in calls if not c.retry),
                not local,
            )
            for call in calls:
                if call.retry:
                    continue
                d = call.decision
                for candidate, a in zip(d["candidates"], table):
                    expected = sum(
                        w * q for w, q in zip(d["difficulty_weights"], a.success)
                    )
                    self.assertAlmostEqual(
                        candidate["p_first"], (1 - d["inherited_risk"]) * expected
                    )
                feasible = [x for x in d["candidates"] if x["p_first"] + 1e-12 >= 0.94]
                if feasible:
                    self.assertEqual(
                        d["expected_s"], min(x["expected_s"] for x in feasible)
                    )

    def test_flags_must_be_boolean(self):
        for k in ["local", "tuned"]:
            for v in [0, 1, None, "true"]:
                with self.assertRaises(ValueError):
                    rates({k: v})

"""The new scenario keeps the quality constraint and historical simulations intact."""

import gzip
import json
import unittest

from week2.demo.distribution import assumptions
from week2.lengths import budget_key, forecast, sample
from week2.predict.engine import simulate, Options
from week2.predict.solver import HIGH_ACTIONS, REFINED_ACTIONS
from week2.predict.web import generate as predict
from week2.switch.web import generate as rule
from week2.switch.policy import Config, steps_for, probability
from week2.switch.conversation import incoming, MIX, RELIABILITY
from week2.switch.mix import CARDS


class EffortTests(unittest.TestCase):
    def test_matrix(self):
        changed = {
            "L/on_short": (186, 140),
            "L/on_long": (620, 280),
            "M/high": (360, 280),
        }
        for before, after, row in zip(
            REFINED_ACTIONS, HIGH_ACTIONS, assumptions(True, True, True)
        ):
            self.assertEqual(before.name, after.name)
            self.assertEqual(after.success, row["success"])
            if after.name in changed:
                self.assertEqual(
                    (before.single_operation_center, after.single_operation_center),
                    changed[after.name],
                )
            elif after.name != "M/xhigh":
                self.assertEqual(before, after)
            if after.name in ("M/high", "L/on_short", "L/on_long"):
                for d, q in enumerate(after.success):
                    self.assertAlmostEqual(
                        q,
                        probability(
                            after.model,
                            after.level != "on_short",
                            d,
                            1,
                            True,
                            True,
                            True,
                            True,
                        ),
                    )
            for opt, a in ((False, before), (True, after)):
                key = budget_key(Config(optimized=opt), a.model, a.level)
                self.assertEqual(
                    forecast(key, (0, 1, 0), 200)[1], a.single_operation_center
                )

    def test_shorter_budget_used_for_prediction_and_execution(self):
        seed = 101
        cfg = Config(
            cards=CARDS,
            styles=True,
            synthetic=True,
            extended=True,
            regenerate=0.03,
            revised=True,
            refined=True,
            optimized=True,
            tuned=True,
            local=True,
            horizon=90,
        )
        tasks = incoming(450, seed, 90, MIX, True)
        _, _, calls = simulate(
            tasks,
            seed,
            Options(target=0.94, reliability=RELIABILITY),
            cfg,
            details=True,
        )
        seen = set()
        for c in calls:
            a = HIGH_ACTIONS[c.action_id]
            d = steps_for(tasks[c.task])[c.turn]["difficulty"]
            key = budget_key(cfg, a.model, a.level)
            self.assertEqual(
                c.thinking,
                sample(seed, c.task, c.turn, c.retry, key, d, None, True, True)[1],
            )
            if c.retry:
                continue
            seen.add(a.name)
            decision = c.decision
            times = []
            for row, option in zip(decision["candidates"], HIGH_ACTIONS):
                weights = decision["difficulty_weights"]
                self.assertAlmostEqual(
                    row["p_first"], sum(w * q for w, q in zip(weights, option.success))
                )
                self.assertEqual(
                    row["predicted_thinking"],
                    forecast(budget_key(cfg, option.model, option.level), weights, 200)[
                        1
                    ],
                )
                if row["p_first"] + 1e-12 >= 0.94:
                    times.append(row["expected_s"])
            self.assertEqual(decision["expected_s"], min(times))
        self.assertTrue({"M/high", "L/on_long"} <= seen)

    def test_display_window(self):
        base = dict(
            cards=list(CARDS),
            users=60,
            horizon=90,
            seed=101,
            cache=True,
            input=None,
            visible=None,
            gap=1,
            synthetic=True,
            tuned=True,
            refined=True,
            optimized=True,
        )
        for run, policy in [
            (predict, dict(policy="predict", target=94)),
            (rule, dict(policy="joint")),
        ]:
            for w, duration in ((300, 30), (0, 30), (300, 60), (300, 90), (0, 90)):
                base["horizon"] = duration
                payload = json.loads(
                    gzip.decompress(run(dict(base, **policy, warmup=w)))
                )
                self.assertEqual((payload["warmup"], payload["horizon"]), (w, duration))
                self.assertEqual(any(c[5] < w * 1e6 for c in payload["calls"]), bool(w))
                count = sum(
                    sum(counts)
                    for kinds in payload["distribution"].values()
                    for counts in kinds
                )
                self.assertEqual(count, sum(c[5] >= w * 1e6 for c in payload["calls"]))
            for invalid in [
                dict(warmup=-2),
                dict(warmup=True),
                dict(optimized="yes"),
                dict(refined=False),
            ]:
                with self.assertRaises(ValueError):
                    run({**base, **policy, **invalid})

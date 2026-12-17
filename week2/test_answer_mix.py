"""Guards for independent visible length and minimum expected time."""

import unittest
from week2.lengths import STYLES, sample, expected_answer, style
from week2.switch.policy import Config, stream
from week2.predict.engine import Options, simulate


class AnswerTests(unittest.TestCase):
    def test_format_is_independent_and_retries_keep_format(self):
        cfg = Config(styles=True)
        seen = set()
        for i in range(150):
            group = STYLES[style(101, i, 2)]
            seen.add(group)
            self.assertEqual(expected_answer(cfg, 101, i, 2), sum(group) / len(group))
            for retry in (False, True):
                outputs = {
                    sample(101, i, 2, retry, level, difficulty, None, True)[0]
                    for level in ("off", "high")
                    for difficulty in range(3)
                }
                self.assertEqual(len(outputs), 1)
                self.assertIn(outputs.pop(), group)
            self.assertEqual(sample(101, i, 2, False, "off", 0, 150, True), (150, 0))
        self.assertEqual(len(seen), 3)

    def test_fastest_eligible_action_is_chosen(self):
        tasks = stream(60, 101, 90)
        cfg = Config(horizon=90, styles=True, revised=True)
        _, _, calls = simulate(tasks, 101, cfg=cfg, details=True)
        for c in calls:
            if c.retry:
                continue
            d = c.decision
            valid = [r for r in d["candidates"] if r["p_final"] + 1e-12 >= d["target"]]
            if not valid:
                self.assertEqual(
                    d["p_final"], max(r["p_final"] for r in d["candidates"])
                )
                continue
            self.assertEqual(d["expected_s"], min(r["expected_s"] for r in valid))

    def test_no_target_match_and_no_small_pool(self):
        cfg = Config(
            cards=(36, 12, 0), styles=True, revised=True, detection=0, false_alarm=0
        )
        _, _, calls = simulate(
            stream(60, 101), 101, Options(target=1), cfg, details=True
        )
        self.assertTrue(all(c.model != "L" for c in calls))
        for c in calls:
            d = c.decision
            self.assertEqual(d["p_final"], max(r["p_final"] for r in d["candidates"]))

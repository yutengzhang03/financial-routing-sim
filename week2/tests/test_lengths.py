import unittest
from week2.lengths import BASE, VISIBLE_SAMPLES, distribution, sample, forecast
from week2.predict.engine import simulate
from week2.switch.policy import chain, Config, stream
from week2.baseline.day3 import CASES


class OutputLengthTests(unittest.TestCase):
    def test_off_has_an_answer(self):
        for difficulty in range(3):
            for task in range(10):
                v, t = sample(101, task, 0, False, "off", difficulty, None)
                self.assertIn(v, VISIBLE_SAMPLES[difficulty])
                self.assertGreater(v, 20)
                self.assertEqual(t, 0)
                self.assertEqual(
                    sample(101, task, 0, False, "off", difficulty, 128), (128, 0)
                )

    def test_same_quantile_stronger_effort_and_harder_work(self):
        for q in range(5):
            for d in range(3):
                amounts = [
                    distribution(level, d)[q]
                    for level in ("off", "low", "high", "xhigh")
                ]
                self.assertEqual(sorted(set(amounts)), amounts)
            for level in BASE:
                if level != "off":
                    self.assertLess(
                        distribution(level, 0)[q], distribution(level, 2)[q]
                    )
        self.assertEqual(forecast("high", (0, 1, 0), None), (67, 360))
        self.assertGreater(len(set(distribution("high", 2))), 1)

    def test_only_accepted_answers_in_history(self):
        cfg = Config(detection=1, false_alarm=1)
        tasks = stream(60, 101, 8)
        _, plans, _ = simulate(tasks, 101, cfg=cfg, details=True)
        for task, calls in plans + [(t, chain(t, 101, cfg, cfg.layout)) for t in tasks]:
            accepted = []
            for c in calls:
                old = CASES[task.case, c.model]
                base = int(old[c.turn]["input"]) - sum(
                    int(r["reference"]) for r in old[: c.turn]
                )
                self.assertEqual(c.history_tokens, sum(accepted))
                self.assertEqual(c.prompt, base + sum(accepted) + 16 * c.retry)
                self.assertEqual(c.output, c.visible + c.thinking)
                if not c.next or not c.next.retry:
                    accepted.append(c.visible)
                if getattr(c, "decision", None):
                    self.assertEqual(
                        c.estimated_tokens,
                        c.decision["predicted_visible"]
                        + c.decision["predicted_thinking"],
                    )

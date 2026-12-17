import unittest
from week2.batching import (
    DEFAULT_CAPS,
    memory_limit,
    decode_time,
    REFERENCE_CONTEXT,
    STEP_SECONDS,
)
from week2.switch.policy import Call, Config, stream
from week2.switch.engine import Clock
from week2.predict.engine import simulate
from week2.demo.custom import model_table


class BatchLimits(unittest.TestCase):
    def test_limits_and_web_are_consistent(self):
        cfg = Config()
        self.assertEqual(DEFAULT_CAPS, (24, 32, 48))
        for tier, item in zip("HML", model_table(cfg.layout)):
            self.assertEqual(item["limit"], cfg.limit(tier))
            self.assertLessEqual(cfg.limit(tier), memory_limit(tier))
            self.assertLessEqual(
                decode_time(tier, cfg.limit(tier), REFERENCE_CONTEXT), STEP_SECONDS
            )
            self.assertEqual(
                item["decode"][1],
                round(
                    cfg.limit(tier)
                    / decode_time(tier, cfg.limit(tier), REFERENCE_CONTEXT)
                ),
            )
        for caps in (0, (1, 2), (16, 0, 48), (8, 32, 4096)):
            with self.assertRaises(ValueError):
                Config(concurrency=caps).check_limits()

    def test_saturated_replica_admits_exact_cap_then_refills(self):
        for m in "HML":
            clock = Clock(Config(), 64, True)
            replica = clock.pools[m][0]
            limit = clock.cfg.limit(m)
            calls = [
                Call(i, 0, m, False, False, True, False, 16, 64, 0, 0, False, 0)
                for i in range(limit + 2)
            ]
            for c in calls:
                clock.submit(0, replica, c)
            # Complete first prefill; the next iteration admits waiting sequences.
            clock.finish(replica, replica.phase["tick"])
            self.assertEqual(len(replica.active), limit)
            self.assertEqual(len(replica.waiting), 2)
            clock.run([])
            self.assertTrue(all(c.end is not None for c in calls))
            self.assertGreaterEqual(calls[-1].start, calls[0].end)

    def test_old_scalar_setting_and_matching_tuple(self):
        tasks = stream(450, 101, 15)
        a = simulate(tasks, 101, cfg=Config(concurrency=16))[0]
        b = simulate(tasks, 101, cfg=Config(concurrency=(16, 16, 16)))[0]
        self.assertEqual(a, b)

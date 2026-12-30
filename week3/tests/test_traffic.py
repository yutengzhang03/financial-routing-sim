"""Scheduled traffic must use a single simulation and keep the original controls."""

from unittest import skipUnless
from pathlib import Path

import gzip
import json
import unittest
from week3.demo.traffic import dialogue_stream, offline_time, stages
from week3.demo.web import generate, rules
from week3.lab.paired import config, DEFAULT_MIX
from week2.switch.conversation import incoming


class TestTraffic(unittest.TestCase):
    def test_stream(self):
        from dataclasses import replace

        for synthetic in [False, True]:
            cfg = replace(config(540), synthetic=synthetic)
            tasks = dialogue_stream(945, 301, cfg, DEFAULT_MIX, 300, True)
            regular = dialogue_stream(945, 301, cfg, DEFAULT_MIX, 300, False)
            self.assertEqual(
                regular, incoming(945, 301, cfg.horizon, DEFAULT_MIX, synthetic)
            )
            self.assertEqual([t.id for t in tasks], list(range(len(tasks))))
            times = [t.arrival for t in tasks]
            self.assertEqual(times, sorted(times))
            self.assertLess(times[-1], cfg.horizon)
            for p in stages(True, False, 240):
                count = sum(300 + p["start"] <= t < 300 + p["end"] for t in times)
                self.assertAlmostEqual(
                    count / (p["end"] - p["start"]), p["count"] / 60, delta=1.2
                )

    def test_people_pause(self):
        def when(uid, start, ready):
            return ready + offline_time(uid, start, ready, 300, 540)

        self.assertEqual(when(799, 370, 390), 390)
        self.assertEqual(when(800, 370, 390), 450)
        self.assertEqual(when(3199, 410, 415), 445)
        self.assertEqual(when(3200, 370, 390), 550)
        self.assertEqual(when(800, 440, 450), 450)

    def test_short_phases(self):
        for length, ends in [
            (40, [13, 23, 40]),
            (60, [20, 35, 60]),
            (90, [30, 52, 90]),
            (120, [40, 70, 120]),
            (180, [60, 105, 180]),
            (240, [80, 140, 240]),
        ]:
            for people in (False, True):
                profile = stages(True, people, length)
                self.assertEqual([p["start"] for p in profile], [0, *ends[:2]])
                self.assertEqual([p["end"] for p in profile], ends)
            # Same boundaries for UI labels and users returning after a break.
            self.assertEqual(
                offline_time(800, 0, ends[0], 0, length), ends[1] - ends[0]
            )

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/fixtures/router.json").is_file(),
                "Requires local week3/fixtures/router.json")
    def test_short_demo_horizons(self):
        args = dict(
            users=60,
            cards=[36, 10, 2],
            gap=1,
            cache=True,
            seed=301,
            input=None,
            visible=None,
            warmup=0,
            optimized=True,
            refined=True,
        )
        for fixed in (False, True):
            for f, policy in [
                (rules, dict(policy="joint")),
                (generate, dict(policy="predict", target=95, alpha_mode="boost")),
            ]:
                x = json.loads(
                    gzip.decompress(f(dict(args, **policy, horizon=30, fixed=fixed)))
                )
                self.assertEqual((x["horizon"], x["fixed"]), (30, fixed))
                self.assertTrue(x["calls"])
                self.assertLessEqual(max(c[5] for c in x["calls"]), 30e6)
        for pace in [None, "normal"]:
            x = json.loads(
                gzip.decompress(
                    generate(
                        dict(
                            args,
                            policy="predict",
                            router="luna",
                            alpha_mode="boost",
                            target=95,
                            pace=pace,
                            wave=True,
                            horizon=40,
                        )
                    )
                )
            )
            self.assertEqual(x["horizon"], 40)
            self.assertEqual([p["end"] for p in x["phases"]], [13, 23, 40])
            self.assertLessEqual(max(c[5] for c in x["calls"]), 40e6)

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/fixtures/router.json").is_file(),
                "Requires local week3/fixtures/router.json")
    def test_presets_and_pairing(self):
        args = dict(
            users=945,
            policy="predict",
            cards=[36, 10, 2],
            gap=1,
            cache=True,
            synthetic=False,
            seed=302,
            horizon=180,
            refined=True,
            tuned=True,
            optimized=True,
            visible=None,
            input=None,
            wave=True,
            warmup=0,
            local=True,
            regenerate=3,
            mix=[39, 33, 28],
        )

        def unpack(body):
            return json.loads(gzip.decompress(body))

        base = unpack(rules(dict(args, policy="joint")))
        args.update(router="luna", target=95)
        adaptive = unpack(generate(dict(args, alpha_mode="boost")))
        fixed = unpack(generate(dict(args, alpha_mode="fixed", alpha=1)))
        for row in [base, fixed]:
            for field in ["arrivals", "phases", "cases"]:
                self.assertEqual(row[field], adaptive[field])
        self.assertTrue(adaptive["alpha_trace"])
        for bad in [dict(fixed=True), dict(wave=1)]:
            with self.assertRaises(ValueError):
                generate(dict(args, **bad))
        self.assertEqual(stages(False, False, 180), [])
        self.assertEqual(
            [x["count"] for x in stages(True, True, 240)], [4000, 800, 3200]
        )

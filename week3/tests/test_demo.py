"""W2 and W3 own separate players and prediction endpoints."""

from unittest import skipUnless

import unittest
from pathlib import Path

from week2.demo import __main__ as w2
from week3.demo import server as w3


class DemoIsolationTest(unittest.TestCase):
    def test_separate_assets(self):
        base = Path(__file__).resolve().parents[2]
        for label, server in (("week2", w2), ("week3", w3)):
            root = base / label / "demo" / "static"
            with self.subTest(label=label):
                for url in (
                    "/",
                    "/cluster.js",
                    "/replay.js",
                    "/style.css",
                    "/distribution.js",
                    "/return-flow.js",
                ):
                    path = server.FILES[url][1].resolve()
                    self.assertEqual(path.parent, root)
                    self.assertTrue(path.is_file())
                html = server.FILES["/"][1].read_text()
                self.assertEqual('id="router"' in html, server is w3)
                self.assertNotIn('id="variant"', html)
                self.assertEqual('id="alpha-mode"' in html, server is w3)
                self.assertEqual('id="alpha-slider"' in html, server is w3)
                self.assertEqual("/impact.png" in server.FILES, server is w3)
                self.assertEqual("/effort.png" in server.FILES, server is w2)

    def test_predictors(self):
        self.assertEqual(w2.predict.__module__, "week2.predict.web")
        self.assertEqual(w3.predict.__module__, "week3.demo.web")
        with self.assertRaises(ValueError):
            w2.predict(
                dict(
                    users=60,
                    policy="predict",
                    target=94,
                    cards=[36, 10, 2],
                    input=None,
                    visible=None,
                    horizon=90,
                    gap=1,
                    cache=True,
                    router="luna",
                    variant="combined",
                )
            )


class AlphaReplayTest(unittest.TestCase):
    def test_simulated_replay_without_archives(self):
        result = self.replay(router="simulated", alpha_mode="boost")
        self.assertEqual(result["router"], "simulated")
        self.assertTrue(result["calls"])

    def replay(self, **options):
        import gzip, json

        base = dict(
            users=180,
            policy="predict",
            target=95,
            cards=[36, 10, 2],
            input=None,
            visible=None,
            horizon=90,
            gap=1,
            cache=True,
            synthetic=False,
            router="luna",
            seed=301,
            tuned=True,
            refined=True,
            optimized=True,
        )
        return json.loads(gzip.decompress(w3.predict({**base, **options})))

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/fixtures/router.json").is_file(),
                "Requires local week3/fixtures/router.json")
    def test_short_warmup(self):
        for settings in ({}, {"fixed": True}, {"pace": "normal"}):
            with self.subTest(settings=settings):
                data = self.replay(warmup=180, horizon=180, alpha_mode="boost", **settings)
                self.assertEqual((data["warmup"], data["horizon"]), (180, 180))
                arrivals = [c[5] for c in data["calls"]]
                self.assertTrue(min(arrivals) < 180e6 < max(arrivals) <= 360e6)

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/fixtures/router.json").is_file(),
                "Requires local week3/fixtures/router.json")
    def test_fixed_and_validation(self):
        base = self.replay(alpha_mode="fixed", alpha=0)
        self.assertEqual(base["calls"], self.replay(variant="original")["calls"])
        self.assertEqual(
            self.replay(alpha_mode="fixed", alpha=1)["calls"],
            self.replay(variant="cluster")["calls"],
        )
        changed = self.replay(alpha_mode="fixed", alpha=1.35)
        self.assertEqual(changed["alpha"], 1.35)
        self.assertEqual(changed["arrivals"], base["arrivals"])
        self.assertNotEqual(changed["calls"], base["calls"])
        for value in (-0.1, 2.01, True, float("nan"), "1"):
            with self.assertRaises(ValueError):
                self.replay(alpha=value)
        for kwargs in (
            dict(alpha_mode="bad"),
            dict(alpha_mode="boost", alpha=0.2),
            dict(variant="combined", alpha_mode="fixed"),
        ):
            with self.assertRaises(ValueError):
                self.replay(**kwargs)

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/fixtures/router.json").is_file(),
                "Requires local week3/fixtures/router.json")
    def test_decisions_cover_all_traffic_modes(self):
        for mode in ("boost", "guard", "ramp"):
            for traffic in ({}, {"fixed": True}, {"pace": "fast", "warmup": 300}):
                with self.subTest(mode=mode, traffic=traffic):
                    x = self.replay(alpha_mode=mode, regenerate=10, **traffic)
                    trace = x["alpha_trace"]
                    self.assertTrue(trace)
                    self.assertTrue(all(0 <= a <= 2 for _, a in trace))
                    times = [t for t, _ in trace]
                    self.assertEqual(times, sorted(times))
                    self.assertLessEqual(times[-1], (x["horizon"] + x["warmup"]) * 1e6)
                    self.assertEqual(times[0], x["arrivals"][0])
                    first = [c for c in x["calls"] if not c[10]]
                    self.assertLessEqual(len(first), len(trace))
                    self.assertLess(len(trace), len(x["calls"]))
                    self.assertTrue(len(set(v for _, v in trace)) > 1)
                    if not traffic:
                        self.assertEqual(
                            [c[5] - 8000 for c in first if c[1] == 1],
                            x["arrivals"][: sum(c[1] == 1 for c in first)],
                        )

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/fixtures/router.json").is_file(),
                "Requires local week3/fixtures/router.json")
    def test_dynamic_policy_matches_offline_scheduler(self):
        from week3.alpha.replay import Adaptive
        from week3.demo.live import TrafficReplay
        from week3.lab.ideal import workload, DEFAULT_MIX

        for mode in ("boost", "ramp", "guard"):
            ref = Adaptive(mode, 301, "luna")
            demo = TrafficReplay(ref.cfg, ref.opt, 301, False, True, mode=mode)
            tasks = workload(800, 301, 15, DEFAULT_MIX)
            for t in tasks:
                demo.begin(t)
            for clock in (ref, demo):
                clock.run([(t, [t]) for t in tasks])

            def decisions(clock):
                return [(c.action_id, c.arrival, c.end) for c in clock.released]

            self.assertEqual(decisions(ref), decisions(demo))
            self.assertEqual(len(demo.trace), ref.total)
            self.assertAlmostEqual(sum(a for _, a in demo.trace), ref.alpha_sum)

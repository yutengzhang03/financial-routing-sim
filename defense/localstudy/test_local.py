from unittest import skipUnless
from pathlib import Path
import unittest, math
from .replay import Replay, load, ROUTERS
from .report import read


class TestRouterStudy(unittest.TestCase):
    @skipUnless((Path(__file__).resolve().parents[2] / "defense/localstudy/results/word.json").is_file(),
                "Requires local defense/localstudy/results/word.json")
    def test_complete(self):
        for k in ROUTERS:
            self.assertEqual(len(load(k)), 427)

    @skipUnless((Path(__file__).resolve().parents[2] / "defense/localstudy/results/forest.json").is_file(),
                "Requires local defense/localstudy/results/forest.json")
    def test_state_boundaries(self):
        for method in ["direct", "expected", "boost", "cluster", "queue", "wait"]:
            o = Replay(900, 301, method, "forest").opt
            self.assertEqual(o.predict_queue, method != "direct")
            self.assertEqual(o.predict_cache, method != "direct")
            self.assertEqual(bool(o.external_weight), method in ("boost", "cluster"))
            self.assertEqual(o.target, 0.95)

    @skipUnless((Path(__file__).resolve().parents[2] / "defense/localstudy/results/gain.csv").is_file(),
                "Requires local defense/localstudy/results/gain.csv")
    def test_pairs(self):
        g = read("gain.csv")
        self.assertEqual(len(g), 8 * 3 * 5 * 5)
        self.assertEqual(
            len({(r["router"], r["rate"], r["seed"], r["baseline"]) for r in g}), len(g)
        )

    @skipUnless((Path(__file__).resolve().parents[2] / "defense/localstudy/results/run1.csv").is_file(),
                "Requires local defense/localstudy/results/run1.csv")
    def test_timing(self):
        for f in ("run1.csv", "run2.csv", "run3.csv"):
            for r in read(f):
                self.assertLessEqual(float(r["ttft"]), float(r["ttlt"]))
                self.assertTrue(
                    math.isclose(
                        int(r["calls"]) * float(r["ttlt"]),
                        int(r["n"]) * float(r["seconds"]),
                        rel_tol=1e-9,
                    )
                )
                self.assertTrue(math.isclose(sum(float(r[k]) for k in "HML"), 1.0))

    @skipUnless((Path(__file__).resolve().parents[2] / "defense/localstudy/results/stability.csv").is_file(),
                "Requires local defense/localstudy/results/stability.csv")
    def test_capacity_adjacent_failure(self):
        for p in ("direct", "expected", "boost"):
            g = {
                float(r["qps"]): int(r["pass98"])
                for r in read("stability.csv")
                if r["policy"] == p
            }
            x = max(q for q, n in g.items() if n == 5)
            self.assertLess(g[x + 0.5], 5)


if __name__ == "__main__":
    unittest.main()

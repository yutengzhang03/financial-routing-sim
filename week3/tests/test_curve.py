from unittest import skipUnless
from pathlib import Path
from unittest import TestCase
from week3.lab.router_curve import (
    SIM,
    LEVELS,
    SEEDS,
    observation,
    sensor,
    CurveClock,
    run,
    validate,
)
from week3.lab.curve_summary import load, read


class CurveTests(TestCase):
    def test_paired_errors(self):
        for d in range(3):
            for task in range(100):
                z = observation(301, task, 2)
                ok = [sensor(d, level, *z) == d for level in LEVELS]
                self.assertEqual(ok, sorted(ok))
                self.assertTrue(ok[-1])

    def test_fixed_policy(self):
        for m in (*SIM, "jev", "routefm"):
            opt = CurveClock(m, 301, "native").opt
            self.assertEqual(opt.router_ms, 8)
            self.assertFalse(
                opt.external_weight
                or opt.calibrate
                or opt.wait_predictor
                or opt.decode_predictor
            )
        with self.assertRaises(ValueError):
            CurveClock("routefm", 301, "hard")

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/lab/results/curve_native.csv").is_file(),
                "Requires local week3/lab/results/curve_native.csv")
    def test_pairing_and_reference(self):
        data = load()
        self.assertEqual(len(data), 360)
        for mode in ("native", "hard"):
            rows = [
                dict(
                    r,
                    rate=k[2],
                    seed=k[3],
                    **{y: float(r[y]) for y in ("wait", "accuracy", "seconds")}
                )
                for k, r in data.items()
                if k[0] == mode
            ]
            validate(rows, mode)
        for (mode, m, rate, seed), r in data.items():
            if m == "routefm":
                self.assertEqual(r["hit"], "")
            else:
                self.assertAlmostEqual(
                    sum(float(r[k]) for k in ("hit", "over", "under")), 1.0
                )
            self.assertAlmostEqual(sum(float(r[k]) for k in "HML"), 1.0)
            self.assertGreaterEqual(float(r["seconds"]), float(r["wait"]))
        for s in SEEDS:
            hit = [float(data["native", m, 900, s]["hit"]) for m in SIM]
            self.assertEqual(hit, sorted(hit))

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/lab/results/curve_native.csv").is_file(),
                "Requires local week3/lab/results/curve_native.csv")
    def test_reproduce_and_pool_accounting(self):
        data = load()
        job = ("native", "sim95", 900, 301)
        result = run(job)
        self.assertEqual({k: str(v) for k, v in result.items()}, data[job])
        pools = read("pools")
        for key, r in data.items():
            mode, m, rate, seed = key
            if mode != "native" or rate != 900:
                continue
            g = [p for p in pools if p["router"] == m and int(p["seed"]) == seed]
            self.assertEqual({p["pool"] for p in g}, set("HML"))
            self.assertAlmostEqual(sum(float(p["wait"]) for p in g), float(r["wait"]))
            self.assertEqual(
                sum(int(p[k]) for p in g for k in ("easy", "medium", "hard")),
                int(r["steps"]),
            )

from unittest import skipUnless
import csv
import json
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from week2.batching import decode_time
from week2.switch.policy import BANK
from week3.lab.ideal import HORIZON
from week3.study import MEASURED
from week4.simulation.config import defaults, validate, METHODS
from week4.simulation.engine import environment, execute, adjusted_decode, stream
from week4.simulation.report import compute
from week4.console import server


class Console(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.file = Path(self.temp.name) / "trace.zip"
        self.c = defaults()
        self.c.update(flow="steady", duration=12, warmup=0, rate=5)

    def run_config(self, **updates):
        c = {**self.c, **updates}
        compute(c, self.file)
        with ZipFile(self.file) as z:
            self.sample = json.loads(z.read("traces/0"))["0"]
            return json.loads(z.read("summary"))

    def test_memory_and_size(self):
        c = self.c
        self.assertEqual(validate(c).layout, dict(H=9, M=10, L=2))
        c.update(total=32, gpu="H200 SXM", memory=141)
        with self.assertRaises(ValueError):
            validate(c)
        for m, v in zip("HML", (24, 6, 2)):
            c["pools"][m]["cards"] = v
        self.assertEqual(validate(c).layout, dict(H=6, M=6, L=2))
        c["pools"]["H"]["size"] = 5
        with self.assertRaises(ValueError):
            validate(c)
        c["pools"]["H"]["size"] = 4
        c["pools"]["H"]["kv"] = 1
        with self.assertRaisesRegex(ValueError, "KV"):
            validate(c)

    def test_simulation_without_local_predictions(self):
        from unittest.mock import patch
        with patch(defaults.__module__ + ".full_menu", return_value={}):
            self.assertEqual(defaults()["router"], "simulated")
            validate(defaults())

    def test_limits(self):
        for k, v in [
            ("method", "invalid"),
            ("total", 0),
            ("alpha", -1),
            ("rate", float("nan")),
            ("mix", [10, 31, 48]),
            ("steps", []),
            ("source", "invalid"),
            ("enabled", []),
            ("inputBands", [[5, 12, 66]]),
            ("gpu", "unknown"),
            ("memory", 32),
            ("router", "custom"),
        ]:
            with self.subTest(k=k), self.assertRaises(ValueError):
                validate({**self.c, k: v})

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/fixtures/router.json").is_file(),
                "Requires local week3/fixtures/router.json")
    def test_w3_reference(self):
        r = self.run_config(warmup=0, duration=HORIZON, rate=7.5)
        k = r["kpi"]
        self.assertEqual((k["n"], k["calls"]), (1368, 5009))
        self.assertAlmostEqual(k["time"], 11.337957060142884)
        self.assertAlmostEqual(k["wait"], 0.01852172016296044)
        self.assertAlmostEqual(k["accuracy"], 0.8530701754385014, places=6)

    def test_routing_matrix(self):
        for m in METHODS:
            with self.subTest(m=m):
                r = self.run_config(method=m)
                self.assertEqual(r["kpi"]["n"], len(r["tasks"]))
                if m == "strong":
                    self.assertEqual(r["kpi"]["H"], 1.0)

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/lab/results/fits.json").is_file(),
                "Requires local router calibration")
    def test_calibrated_routers(self):
        for router in MEASURED:
            with self.subTest(router=router):
                data = self.run_config(router=router, calibrate=True)
                self.assertGreater(data["kpi"]["calls"], 0)

    def test_archives(self):
        r = self.run_config()
        self.assertEqual(sum(row[7] + row[9] for row in r["tasks"]), r["kpi"]["calls"])
        self.assertEqual(sum(row[11] for row in r["tasks"]), r["kpi"]["tokens"])
        for call in self.sample["steps"]:
            self.assertAlmostEqual(
                sum(
                    call[k] for k in ["router", "transfer", "wait", "prefill", "decode"]
                ),
                call["elapsed"],
                delta=0.004,
            )
            if call["retry"]:
                continue
            dec = call["decision"]
            rows = [v for v in dec["options"] if v[2]]
            best = min(rows, key=lambda row: row[5])
            self.assertEqual(call["action"], server.metadata()["actions"][best[0]])
            self.assertAlmostEqual(
                best[3] + best[4] * dec["alpha"], best[5], delta=0.001
            )
        for key in "HML":
            for row in r["series"]:
                t = row["t"]
                self.assertGreaterEqual(row[key]["queue"], 0)
                self.assertEqual(
                    row[key]["active"],
                    sum("HML"[e[1]] == key and e[4] < t <= e[5] for e in r["events"]),
                )

    def test_matched(self):
        a = self.run_config(rate=7.5)
        b = self.run_config(rate=7.5, method="expected")
        self.assertEqual(a["stream"], b["stream"])
        self.assertNotEqual(a["stream"], self.run_config(rate=7.5, seed=333)["stream"])
        self.assertEqual(a["tasks"], self.run_config(rate=7.5)["tasks"])

    def test_no_leakage(self):
        import week2.predict.engine as pe

        f = pe.decode_time
        self.c["pools"]["M"]["decode"] = 5
        with self.assertRaises(RuntimeError):
            with environment(self.c):
                self.assertAlmostEqual(pe.decode_time("M", 1, 2048), 0.2)
                raise RuntimeError
        self.assertIs(pe.decode_time, f)

    def test_performance_affects_decision_and_execution(self):
        self.c.update(visible=88, prompt=1000, thinking=0, method="strong")
        a = self.run_config()
        first = self.sample["steps"][0]
        self.c["pools"]["H"].update(prefill=3000, decode=50)
        b = self.run_config()
        other = self.sample["steps"][0]
        self.assertEqual(a["stream"], b["stream"])
        self.assertGreater(other["elapsed"], first["elapsed"])
        self.assertGreater(
            other["decision"]["options"][-1][3], first["decision"]["options"][-1][3]
        )

    def test_curves(self):
        p = self.c["pools"]["H"]
        p["curve"] = [[1, 100], [9, 450], [24, 960]]
        f = adjusted_decode("H", p)
        self.assertAlmostEqual(f(1, 2048), 0.01)
        self.assertAlmostEqual(f(5, 2048), 0.015)
        self.assertAlmostEqual(f(24, 2048), 0.025)
        self.run_config()
        p["curve"].pop()
        with self.assertRaises(ValueError):
            validate(self.c)

    def test_flow_sources(self):
        for settings in [
            dict(flow="segments"),
            dict(flow="fixed", parallel=30),
            dict(flow="people", people=300, warmup=60),
            dict(flow="steady", source="synthetic", router="simulated"),
        ]:
            if settings["flow"] == "people" and self.c["router"] == "simulated":
                settings.update(router="custom", custom={k: [[0.96] * 10 for _ in v] for k, v in BANK.items()})
            with self.subTest(flow=settings["flow"]):
                data = self.run_config(**settings)
                self.assertGreater(data["kpi"]["calls"], 0)
                self.assertEqual(
                    data["kpi"]["n"], sum(s["arrivals"] for s in data["series"])
                )
                self.assertTrue(all(t[3] >= t[2] for t in data["tasks"]))

    def test_disabled(self):
        self.c["pools"]["M"]["cards"] = 0
        r = self.run_config(total=38, enabled=["L/on_long", "H/max"])
        self.assertEqual(r["kpi"]["M"], 0)
        self.assertTrue(all(t[6] in (2, 9) for t in r["events"]))

    def test_samples_and_custom(self):
        custom = {k: [[1] + [0] * 9 for _ in v] for k, v in BANK.items()}
        r = self.run_config(
            router="custom",
            custom=custom,
            inputBands=[[500, 600, 100]],
            answerBands=[[55, 55, 100]],
        )
        self.assertEqual(r["kpi"]["L"], 1)
        for x in self.sample["steps"]:
            self.assertTrue(500 <= x["prompt"] <= 600)
            self.assertEqual(x["visible"], 55)

    def test_fixed_validation(self):
        with self.assertRaises(ValueError):
            self.run_config(prompt=512, inputBands=[[100, 200, 100]])
        self.c["pools"]["H"]["source"] = ""
        with self.assertRaises(ValueError):
            validate(self.c)

    @skipUnless((Path(__file__).resolve().parents[2] / "week4/results/grid.csv").is_file(),
                "Requires local week4/results/grid.csv")
    def test_grid(self):
        with (Path(__file__).parents[1] / "results/grid.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 90)
        self.assertEqual(len(set(r["stream"] for r in rows)), 15)
        self.assertTrue(
            all(
                len({r["scenario"] for r in rows if r["stream"] == k}) == 6
                for k in set(r["stream"] for r in rows)
            )
        )

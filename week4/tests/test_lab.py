from unittest import skipUnless
import json
import unittest
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from pathlib import Path

from week4.simulation.config import validate, defaults, NAMES
from week4.lab.dataset import build, score, queries, coverage
from week4.lab.pipeline import read, as_features, run_eval, to_console, lab_request
from week4.lab.router import fit, decision, evaluate
from week4.lab.hardware import summary, simulated, convert, base_profile, config
from week4.lab.local import service, collect, endpoint, request_plan
from week2.switch.policy import BANK

ROOT = Path(__file__).resolve().parents[1] / "lab"


class Dataset(unittest.TestCase):
    def setUp(self):
        self.data = read(ROOT / "examples/tasks.json")

    def test_finance_units(self):
        ref = dict(kind="number", unit="万元", value="10000", atol=0.01)
        self.assertTrue(score("1亿元", ref))
        self.assertTrue(score("10,000.009 万元", ref))
        self.assertFalse(score("10000美元", ref))
        self.assertFalse(score("参考为10000，另一数为0", ref))
        self.assertTrue(score("0.25%", dict(kind="number", value=25, unit="bp")))
        self.assertFalse(score("0.25倍", dict(kind="number", value=25, unit="bp")))
        self.assertTrue(score("CNY", dict(value="人民币", aliases=["cny"])))
        self.assertIsNone(score("任意答案", dict(kind="review")))

    def test_split_and_blind(self):
        row = self.data["tasks"][0]
        row["answer"] = "secret"
        row["messages"][0]["answer"] = "secret"
        self.assertNotIn("secret", str(queries(self.data)))
        other = self.data["tasks"][-1]
        old = other["group"]
        other["group"] = row["group"]
        with self.assertRaises(ValueError):
            build(self.data)
        other["group"] = old
        other["messages"] = row["messages"]
        with self.assertRaises(ValueError):
            build(self.data)

    def test_history(self):
        self.data["tasks"][0]["messages"].append(
            dict(role="assistant", content="later")
        )
        with self.assertRaises(ValueError):
            build(self.data)

    def test_automatic_grouping(self):
        for r in self.data["tasks"]:
            r.pop("split")
            r["group"] = "same"
        self.assertEqual(len({r["split"] for r in queries(self.data).values()}), 1)

    def test_bad_coverage(self):
        d = self.data
        d["observations"][16]["status"] = "truncated"
        d["observations"][18]["status"] = "timeout"
        del d["observations"][20]
        built = build(d)
        for i in [8, 9, 10]:
            self.assertIsNone(built[i]["labels"]["S"]["correct"])
        t = evaluate(built, {}, "validation")
        self.assertEqual((t["n"], t["excluded"]), (1, 3))
        d["observations"].append(d["observations"][-1])
        with self.assertRaises(ValueError):
            build(d)

    def test_manual(self):
        x = self.data["observations"][0]
        x.update(correct=False, judge="manual")
        self.assertFalse(build(self.data)[0]["labels"]["S"]["correct"])
        x["judge"] = "unknown"
        with self.assertRaises(ValueError):
            build(self.data)

    def test_eval_labels_cannot_affect_fit(self):
        before = as_features(self.data)
        for r in self.data["observations"][16:]:
            r["answer"] = "not the answer"
        after = as_features(self.data)
        self.assertEqual(fit(before), fit(after))
        a, b = [run_eval(x, "validation", 0.8) for x in [before, after]]
        self.assertEqual(a["scores"], b["scores"])
        self.assertEqual(b["report"]["all_wrong"], 4)
        self.assertIsNone(b["report"]["results"][-1]["optimal"])

    def test_imported_prediction(self):
        d = self.data
        built = build(d)
        scores = d["predictions"]
        out = evaluate(built, scores, "validation", 0.8, dict(S=1, H=10))
        self.assertEqual(out["results"][-1]["hits"], 4)
        self.assertEqual(out["results"][-1]["optimal"], 0.75)
        scores["示例规则"]["task-09"]["S"] = 1.05
        with self.assertRaises(ValueError):
            evaluate(built, scores, "validation")

    def test_threshold(self):
        self.assertEqual(decision(dict(S=0.81, H=0.92), dict(S=1, H=5), 0.8), "S")
        self.assertEqual(decision(dict(S=0.81, H=0.92), {}, 0.8), "H")
        self.assertEqual(decision(dict(S=0.81, H=0.92), dict(S=1, H=5), 0.99), "H")

    def test_console_adapter(self):
        rows = [
            dict(id=k + str(i), group=k, turn=i + 1)
            for k, v in BANK.items()
            for i in range(len(v))
        ]
        scores = {r["id"]: dict.fromkeys(NAMES, 0.8) for r in rows}
        obj = to_console(rows, scores)
        validate(dict(defaults(), router="custom", custom=obj))
        with self.assertRaises(ValueError):
            to_console(rows[:-1], scores)
        with self.assertRaises(ValueError):
            to_console(rows + rows[:1], scores)

    @skipUnless((Path(__file__).resolve().parents[2] / "week4/lab/results/paired.json").is_file(),
                "Requires local week4/lab/results/paired.json")
    def test_true_history(self):
        pairs = read(ROOT / "results/paired.json")
        counts = Counter(
            tuple(t["labels"][k]["correct"] for k in ("Luna", "Qwen Flash"))
            for t in pairs
        )
        self.assertEqual(
            counts,
            {
                (True, True): 174,
                (False, True): 25,
                (True, False): 8,
                (False, False): 33,
            },
        )
        self.assertFalse(any("messages" in r for r in pairs))
        r = lab_request(dict(action="archive"))["report"]
        self.assertEqual(r["coverage"]["splits"], dict(train=180, validation=60))
        self.assertEqual([i.get("hits") for i in r["results"]], [44, 47, None, 49, 44])
        self.assertEqual(r["n"], 60)
        self.assertTrue(0 <= r["results"][-1]["brier"] <= 1)
        self.assertEqual(sum(r["results"][-1]["allocation"].values()), 60)


class Hardware(unittest.TestCase):
    def setUp(self):
        self.plan = read(ROOT / "examples/gpu.json")
        self.raw = simulated(config(self.plan))

    def test_plans(self):
        from week4.lab.hardware import plans

        items = plans(base_profile())
        self.assertEqual(set(items), set("HML"))
        self.assertEqual(items["H"]["size"], 4)
        self.assertEqual(items["M"]["batches"], [1, 8, 32])
        self.assertEqual(items["L"]["batches"], [1, 8, 48])

    def test_matrix(self):
        self.assertEqual(len(self.raw["rows"]), 36)
        self.assertEqual(len(summary(self.raw)["points"]), 9)
        x = self.raw["rows"][0]
        x["prefill_ms"] = 10000
        self.assertAlmostEqual(
            summary(self.raw)["points"][0]["prefill_tps"], 58715.59633, 3
        )
        self.raw["rows"].append(x)
        with self.assertRaises(ValueError):
            summary(self.raw)

    def test_export(self):
        h, t = convert(self.raw)
        self.assertEqual(h["pools"]["H"], defaults()["pools"]["H"])
        self.assertIn("未实测", h["pools"]["L"]["source"])
        self.assertAlmostEqual(t["other_context_mape"], 0.0)
        pt = next(p for p in t["points"] if p["context"] == 2048 and p["batch"] == 8)
        self.assertAlmostEqual(pt["sequence_tps"] * 8, pt["decode_tps"])
        for key, value in [
            ("memory", 141),
            ("gpu", "H200 SXM"),
            ("model", "bad"),
            ("precision", "FP32"),
            ("size", 2),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                convert(dict(self.raw, plan=dict(self.plan, **{key: value})))
        with self.assertRaises(ValueError):
            convert(dict(self.raw, kind="cpu-smoke"))

    def test_missing_or_failed(self):
        i = next(i for i, p in enumerate(self.raw["rows"]) if p["context"] == 2048)
        self.raw["rows"][i]["status"] = "oom"
        with self.assertRaises(ValueError):
            convert(self.raw)
        del self.raw["rows"][i]
        with self.assertRaises(ValueError):
            convert(self.raw)

    def test_wall_only(self):
        raw = dict(
            self.raw,
            kind="service",
            rows=[
                dict(x, tpot_ms=2, e2e_ms=120, output_tps=16) for x in self.raw["rows"]
            ],
        )
        self.assertNotIn("prefill_tps", summary(raw)["points"][0])
        self.assertIsNone(lab_request(dict(action="gpu", data=raw))["hardware"])

    def test_local_only(self):
        for url in [
            "https://example.com",
            "http://127.0.0.1:80/x",
            "http://user@127.0.0.1:80",
            "http://0.0.0.0:1000",
        ]:
            with self.assertRaises(ValueError):
                endpoint(url)
        self.assertEqual(endpoint("http://127.0.0.1:8000/v1"), ("127.0.0.1", 8000))

    def test_local_server(self):
        received = []

        class Local(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                received.append(body)
                self.send_response(200)
                self.end_headers()
                usage = dict(
                    prompt_tokens=5,
                    completion_tokens=2,
                    prompt_tokens_details={"cached_tokens": 1},
                )
                if "messages" in body:
                    self.wfile.write(
                        json.dumps(
                            dict(
                                usage=usage,
                                choices=[
                                    dict(
                                        message={"content": "25%"}, finish_reason="stop"
                                    )
                                ],
                            )
                        ).encode()
                    )
                else:
                    usage["prompt_tokens"] = len(body["prompt"])
                    usage["completion_tokens"] = body["max_tokens"]
                    usage["prompt_tokens_details"]["cached_tokens"] = 0
                    for word in ("a", "b"):
                        self.wfile.write(
                            b"data: "
                            + json.dumps(dict(choices=[dict(text=word)])).encode()
                            + b"\n\n"
                        )
                    self.wfile.write(
                        b"data: "
                        + json.dumps(dict(choices=[], usage=usage)).encode()
                        + b"\n\ndata: [DONE]\n\n"
                    )

        with ThreadingHTTPServer(("127.0.0.1", 0), Local) as server:
            t = Thread(target=server.serve_forever, daemon=True)
            t.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/v1"
                d = read(ROOT / "examples/tasks.json")
                cfg = {
                    k: dict(
                        url=url,
                        model="localhost",
                        max_tokens=10,
                        input_per_m=1,
                        output_per_m=3,
                        cache_per_m=0.5,
                    )
                    for k in d["candidates"]
                }
                self.assertEqual(request_plan(d, cfg), [])
                del d["observations"]
                row, key = request_plan(d, cfg)[0]
                res = collect(row, key, cfg[key])
                self.assertEqual(res["answer"], "25%")
                self.assertAlmostEqual(res["cost_usd"], 10.5e-6)
                self.assertNotIn("references", received[0])
                raw = service(dict(self.plan, contexts=[5], batches=[2], tokens=2), url)
                self.assertTrue(summary(raw)["points"][0]["valid"])
                self.assertEqual(len(received), 9)
                from week4.lab.local import mixed_service
                from week4.lab.hardware import validate_mixed

                mixed = mixed_service(
                    dict(self.plan, contexts=[5, 8], batches=[2], tokens=4), url
                )
                report = validate_mixed(mixed, base_profile())
                self.assertEqual(report["n"], 6)
                self.assertGreater(report["e2e"]["mae_ms"], 0)
                self.assertTrue(
                    all(
                        r["estimate_ms"] > r["estimate_ttft_ms"] for r in report["rows"]
                    )
                )
                mixed["rows"][1]["requests"][0]["status"] = "error"
                with self.assertRaises(ValueError):
                    validate_mixed(mixed, base_profile())
            finally:
                server.shutdown()
                t.join()

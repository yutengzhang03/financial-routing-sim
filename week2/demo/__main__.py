"""Serve the W3 router replay and its verified local datasets on loopback."""

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from week3.lab.paired import LAB_TARGET
from .custom import model_table
from week2.lengths import guide
from . import distribution
from .verification import defaults as model_defaults, DEFAULT_TARGET
from week2.predict.web import generate as predict
from week2.switch.policy import Config
from week2.switch.mix import CARDS
from week2.switch.web import generate, defaults

ROOT = Path(__file__).parent
PREDICT = ROOT.parent / "predict/results"
W3_RESULTS = ROOT.parents[1] / "week3/results"
FILES = {
    **{
        f"/{key}.png": (
            "image/png",
            ROOT.parents[1] / "week3/lab/results" / f"{key}.png",
        )
        for key in ("paired", "impact", "people", "rhythm", "calibration")
    },
    **{
        f"/{key}.png": ("image/png", W3_RESULTS / f"{key}.png")
        for key in ("routers", "overhead", "thresholds", "window", "diagnostics")
    },
    "/effort.png": ("image/png", ROOT / "results/effort.png"),
    "/dialogues.png": ("image/png", ROOT / "results/dialogues.png"),
    "/refinement.png": ("image/png", ROOT / "results/refinement.png"),
    "/tuning.png": ("image/png", ROOT / "results/tuning.png"),
    "/mix.png": (
        "image/png",
        ROOT.parent / "studies/answer_mix/results/comparison.png",
    ),
    "/prediction.png": ("image/png", PREDICT / "prediction.png"),
    "/frontier.png": ("image/png", PREDICT / "frontier.png"),
    "/combined.pdf": ("application/pdf", PREDICT / "week2.pdf"),
    "/": ("text/html; charset=utf-8", ROOT / "static/index.html"),
    "/style.css": ("text/css; charset=utf-8", ROOT / "static/style.css"),
    "/replay.js": ("text/javascript; charset=utf-8", ROOT / "static/replay.js"),
    "/return-flow.js": (
        "text/javascript; charset=utf-8",
        ROOT / "static/return-flow.js",
    ),
    "/distribution.js": (
        "text/javascript; charset=utf-8",
        ROOT / "static/distribution.js",
    ),
    "/cluster.js": ("text/javascript; charset=utf-8", ROOT / "static/cluster.js"),
    "/users.png": ("image/png", ROOT.parent / "switch/results/users.png"),
    "/tradeoff.png": ("image/png", ROOT.parent / "switch/results/tradeoff.png"),
    "/brief.pdf": ("application/pdf", ROOT.parent / "switch/results/brief.pdf"),
}


class ReplayHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        handlers = {
            "/simulate": generate,
            "/predict": predict,
        }
        if self.path not in handlers:
            self.send_error(404)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if (
                self.headers.get_content_type() != "application/json"
                or not 0 < size <= 2048
            ):
                raise ValueError("参数格式错误。")
            run = handlers[self.path]
            body = run(json.loads(self.rfile.read(size)))
        except ValueError as e:
            self.reply("text/plain; charset=utf-8", str(e).encode(), status=400)
            return
        self.reply("application/json", body, compressed=True)

    def do_GET(self):
        if self.path == "/luna-summary.json":
            from week3.diagnostics import luna_summary

            self.reply("application/json", json.dumps(luna_summary()).encode())
            return
        if self.path == "/router-menu.json":
            from week3.router import full_menu

            self.reply("application/json", json.dumps(full_menu()).encode())
            return
        if self.path == "/quality-high.json":
            self.reply(
                "application/json",
                json.dumps(distribution.assumptions(True, True, True)).encode(),
            )
            return
        if self.path in ("/high-lengths.json", "/high-extended-lengths.json"):
            self.reply(
                "application/json",
                json.dumps(
                    guide(styles=True, extended="extended" in self.path, optimized=True)
                ).encode(),
            )
            return
        if self.path == "/quality-refined.json":
            self.reply(
                "application/json",
                json.dumps(distribution.assumptions(True, True)).encode(),
            )
            return
        if self.path == "/quality-previous.json":
            self.reply(
                "application/json", json.dumps(distribution.assumptions(False)).encode()
            )
            return
        if self.path == "/quality.json":
            self.reply(
                "application/json", json.dumps(distribution.assumptions()).encode()
            )
            return
        if self.path in ("/controls.json", "/verification.json"):
            self.reply(
                "application/json",
                json.dumps(
                    dict(
                        **model_defaults(),
                        target=(
                            LAB_TARGET
                            if self.path == "/controls.json"
                            else DEFAULT_TARGET
                        ),
                        optimized=True,
                    )
                ).encode(),
            )
            return
        if self.path == "/defaults.json":
            self.reply("application/json", json.dumps(defaults()).encode())
            return
        if self.path == "/extended-lengths.json":
            self.reply(
                "application/json",
                json.dumps(guide(styles=True, extended=True)).encode(),
            )
            return
        if self.path == "/lengths.json":
            self.reply("application/json", json.dumps(guide(styles=True)).encode())
            return
        if self.path == "/models.json":
            self.reply(
                "application/json",
                json.dumps(model_table(Config(cards=CARDS).layout)).encode(),
            )
            return
        resource = FILES.get(urlsplit(self.path).path)
        if not resource or not resource[1].is_file():
            self.send_error(404)
            return
        mime, file = resource
        self.reply(mime, file.read_bytes(), compressed=file.suffix == ".gz")

    def reply(self, mime, body, compressed=False, status=200):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        if compressed:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8954)
    with ThreadingHTTPServer(
        ("127.0.0.1", parser.parse_args().port), ReplayHandler
    ) as server:
        print(
            f"Finroute Studio · W3   http://127.0.0.1:{server.server_port}", flush=True
        )
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

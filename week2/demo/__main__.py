"""Serve the W2 replay and its verified local datasets on loopback."""

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from .custom import model_table
from week2.predict.web import generate as predict
from week2.switch.policy import Config
from week2.switch.web import generate, defaults, examples

ROOT = Path(__file__).parent
PREDICT = ROOT.parent / "predict/results"
FILES = {
    "/decisions.json": ("application/json", PREDICT / "examples.json"),
    "/prediction.png": ("image/png", PREDICT / "prediction.png"),
    "/frontier.png": ("image/png", PREDICT / "frontier.png"),
    "/combined.pdf": ("application/pdf", PREDICT / "week2.pdf"),
    "/": ("text/html; charset=utf-8", ROOT / "static/index.html"),
    "/style.css": ("text/css; charset=utf-8", ROOT / "static/style.css"),
    "/replay.js": ("text/javascript; charset=utf-8", ROOT / "static/replay.js"),
    "/cases.js": ("text/javascript; charset=utf-8", ROOT / "static/cases.js"),
    "/cluster.js": ("text/javascript; charset=utf-8", ROOT / "static/cluster.js"),
    "/users.png": ("image/png", ROOT.parent / "switch/results/users.png"),
    "/tradeoff.png": ("image/png", ROOT.parent / "switch/results/tradeoff.png"),
    "/brief.pdf": ("application/pdf", ROOT.parent / "switch/results/brief.pdf"),
    "/trace.json": ("application/json", ROOT.parent / "d5/trace.json"),
}
for path in (ROOT / "data").glob("*.json.gz"):
    FILES["/" + path.stem] = ("application/json", path)


class ReplayHandler(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path not in ("/simulate", "/predict"):
            self.send_error(404)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if self.headers.get_content_type() != "application/json" or not 0 < size <= 2048:
                raise ValueError("参数格式错误。")
            run = predict if self.path == "/predict" else generate
            body = run(json.loads(self.rfile.read(size)))
        except ValueError as e:
            self.reply("text/plain; charset=utf-8", str(e).encode(), status=400)
            return
        self.reply("application/json", body, compressed=True)

    def do_GET(self):
        if self.path == "/examples.json":
            self.reply("application/json", json.dumps(examples()).encode())
            return
        if self.path == "/defaults.json":
            self.reply("application/json", json.dumps(defaults()).encode())
            return
        if self.path == "/models.json":
            self.reply("application/json", json.dumps(model_table(Config().layout)).encode())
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8952)
    with ThreadingHTTPServer(("127.0.0.1", parser.parse_args().port), ReplayHandler) as server:
        print(f"Finroute Studio · W2   http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

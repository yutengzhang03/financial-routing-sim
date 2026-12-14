"""Serve the W2 replay and its verified local datasets on loopback."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).parent
FILES = {
    "/": ("text/html; charset=utf-8", ROOT / "static/index.html"),
    "/style.css": ("text/css; charset=utf-8", ROOT / "static/style.css"),
    "/replay.js": ("text/javascript; charset=utf-8", ROOT / "static/replay.js"),
    "/cluster.js": ("text/javascript; charset=utf-8", ROOT / "static/cluster.js"),
    "/trace.json": ("application/json", ROOT.parent / "d5/trace.json"),
}
for path in (ROOT / "data").glob("*.json.gz"):
    FILES["/" + path.stem] = ("application/json", path)


class ReplayHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        resource = FILES.get(urlsplit(self.path).path)
        if not resource or not resource[1].is_file():
            self.send_error(404)
            return
        mime, file = resource
        body = file.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", mime)
        if file.suffix == ".gz":
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8950)
    with ThreadingHTTPServer(("127.0.0.1", parser.parse_args().port), ReplayHandler) as server:
        print(f"Finroute Studio · W2   http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

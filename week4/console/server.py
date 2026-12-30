import csv, argparse, gzip, json, os, re, subprocess, sys, tempfile, threading, traceback
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZipFile
from ..simulation.config import metadata, validate, capacity, check, groups
from ..simulation.report import encode
from .sessions import Sessions

from week2.switch.policy import BANK

LIVE = Sessions()

ROOT = Path(__file__).resolve().parents[1]
STATIC = Path(__file__).resolve().parent / "static"
CACHE = Path(os.environ.get("FINROUTE_CACHE", ROOT.parent / "runs" / "week4")).resolve()
SLOTS = threading.BoundedSemaphore(2)
FILES = {
    "/": "index.html",
    "/app.js": "app.js",
    "/style.css": "style.css",
    "/icons.js": "icons.js",
    "/charts.js": "charts.js",
    "/lab.js": "lab.js",
}


def version():
    # Include upstream engine and frozen prediction changes when invalidating cache.
    digest = sha256()
    for d in [ROOT, *(ROOT.parent / ("week" + str(i)) for i in (1, 2, 3))]:
        for path in sorted(d.rglob("*")):
            if path.suffix not in (".py", ".json", ".csv") or "tests" in path.parts:
                continue
            if "results" in path.parts and not path.name in (
                "calibration.csv",
                "fits.json",
            ):
                continue
            digest.update(str(path.relative_to(ROOT.parent)).encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


BUILD = version()


def ensure_run(c):
    validate(c)
    key = sha256((BUILD + json.dumps(c, sort_keys=True)).encode()).hexdigest()[:20]
    path = CACHE / (key + ".zip")
    if not path.exists():
        with SLOTS:
            if not path.exists():
                CACHE.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryDirectory(dir=CACHE) as d:
                    tmp = Path(d) / "run.zip"
                    res = subprocess.run(
                        [
                            sys.executable,
                            "-B",
                            "-m",
                            "week4.simulation.report",
                            str(tmp.resolve()),
                        ],
                        input=encode(c),
                        capture_output=True,
                        timeout=150,
                        cwd=ROOT.parent,
                    )
                    if res.returncode:
                        err = res.stderr.decode(errors="replace").strip()
                        if "Traceback" in err:
                            print(err, file=sys.stderr)
                            raise ValueError("计算未完成，请检查配置或降低负载")
                        raise ValueError(err[:240] or "仿真工作进程退出，请缩小场景")
                    tmp.replace(path)
    with ZipFile(path) as z:
        return dict(id=key, **json.loads(z.read("meta")))


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, data, mime="application/json; charset=utf-8"):
        if not isinstance(data, bytes):
            data = encode(data)
        self.send_response(code)
        if len(data) > 4000 and "gzip" in self.headers.get("Accept-Encoding", ""):
            data = gzip.compress(data, compresslevel=1)
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Type", mime)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except (ConnectionResetError, BrokenPipeError):
            pass

    def do_GET(self):
        path = urlsplit(self.path).path
        if path in FILES:
            f = STATIC / FILES[path]
            return self.reply(
                200,
                f.read_bytes(),
                {".html": "text/html", ".css": "text/css", ".js": "text/javascript"}[
                    f.suffix
                ]
                + "; charset=utf-8",
            )
        if path in (
            "/api/lab/tasks",
            "/api/lab/gpu",
            "/api/lab/plan",
            "/api/lab/paired",
        ):
            name = {
                "tasks": "examples/tasks.json",
                "gpu": "examples/gpu-simulation.json",
                "plan": "examples/gpu.json",
                "paired": "results/paired.json",
            }[path.rsplit("/", 1)[1]]
            if not (ROOT / "lab" / name).is_file():
                return self.reply(404, {"error": "本机未导入该评测档案"})
            return self.reply(200, (ROOT / "lab" / name).read_bytes())
        if path == "/api/meta":
            return self.reply(200, dict(metadata(), hasArchive=(ROOT / "lab/results/paired.json").is_file()))
        if path == "/api/grid":
            if not (ROOT / "results/grid.csv").is_file():
                return self.reply(200, [])
            with (ROOT / "results/grid.csv").open() as f:
                return self.reply(200, list(csv.DictReader(f)))
        if path == "/api/template":
            return self.reply(
                200, {k: [[None] * 10 for _ in v] for k, v in BANK.items()}
            )
        m = re.fullmatch("/api/run/([a-f0-9]{20})(?:/([0-9]{1,8}))?", path)
        if m:
            try:
                with ZipFile(CACHE / (m[1] + ".zip")) as z:
                    if m[2] is None:
                        return self.reply(200, z.read("summary"))
                    return self.reply(
                        200, json.loads(z.read("traces/" + str(int(m[2]) // 32)))[m[2]]
                    )
            except (KeyError, FileNotFoundError):
                pass
        self.reply(404, dict(error="找不到回放记录，请按保存的配置重新运行"))

    def do_POST(self):
        try:
            if self.path not in ("/api/run", "/api/check", "/api/lab", "/api/live"):
                return self.reply(404, dict(error="接口不存在"))
            if self.headers.get("Origin") and self.headers[
                "Origin"
            ] != "http://" + self.headers.get("Host", ""):
                return self.reply(403, dict(error="请从本机控制台操作"))
            n = int(self.headers.get("Content-Length", "0"))
            check(
                self.headers.get_content_type() == "application/json"
                and 0 < n <= (8_000_000 if self.path == "/api/lab" else 512000),
                "请提交有效的 JSON，实验数据上限 8 MB，仿真配置上限 500 KB",
            )
            c = json.loads(self.rfile.read(n))
            if self.path == "/api/live":
                return self.reply(200, LIVE.request(c))
            if self.path == "/api/lab":
                from ..lab.pipeline import lab_request

                try:
                    return self.reply(200, lab_request(c))
                except (KeyError, IndexError, AttributeError, ArithmeticError) as exc:
                    raise ValueError("数据格式错误，请检查字段和单位") from exc
            if self.path == "/api/check":
                cfg = validate(c)
                return self.reply(
                    200,
                    dict(
                        capacity=capacity(cfg, c),
                        groupCaps=[
                            capacity(cfg, c, i) for i, _ in enumerate(groups(c))
                        ],
                        layout=cfg.layout,
                    ),
                )
            self.reply(200, ensure_run(c))
        except (ValueError, TypeError, OverflowError, RecursionError) as e:
            self.reply(400, dict(error=str(e)))
        except subprocess.TimeoutExpired:
            self.reply(408, dict(error="仿真超时，请缩短时长或减小负载"))
        except Exception:
            traceback.print_exc()
            self.reply(500, dict(error="无法生成回放，请查看本地日志"))


def main():
    parser = argparse.ArgumentParser(prog="finroute", description="Finroute · 路由控制台")
    parser.add_argument("--port", default=8956, type=int, help="本机端口，默认 8956")
    port = parser.parse_args().port
    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        print("Finroute · 路由控制台   http://127.0.0.1:" + str(server.server_port), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            LIVE.shutdown()

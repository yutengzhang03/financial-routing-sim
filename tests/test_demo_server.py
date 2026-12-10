import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("serve_demo", ROOT / "scripts/serve_demo.py")
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class BrokenClient:
    def __init__(self):
        self.close_connection = False
        self.wfile = self

    def write(self, body):
        raise BrokenPipeError(32, "Broken pipe")

    def send_response(self, status):
        pass

    def send_header(self, name, value):
        pass

    def end_headers(self):
        pass


def test_disconnected_client_does_not_raise():
    client = BrokenClient()
    MODULE.DemoHandler._json(client, {"ok": True})
    assert client.close_connection is True

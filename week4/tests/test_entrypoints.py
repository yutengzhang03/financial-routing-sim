"""Exercise the web bundle and the independent report worker after package moves."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from week4.console import server
from week4.simulation.config import defaults


class Entrypoints(unittest.TestCase):
    def test_console_commands(self):
        for module in ("finroute", "week4"):
            with self.subTest(module=module):
                result = subprocess.run(
                    [sys.executable, "-B", "-m", module, "--help"],
                    cwd=server.ROOT.parent,
                    capture_output=True,
                    check=True,
                    timeout=20,
                )
                self.assertIn(b"--port", result.stdout)

    def test_web_bundle(self):
        for route, filename in server.FILES.items():
            with self.subTest(route=route):
                self.assertTrue((server.STATIC / filename).is_file())
        self.assertTrue((server.ROOT / "lab/results/paired.json").is_file())
        self.assertTrue((server.ROOT / "results/grid.csv").is_file())

    def test_worker_and_cache(self):
        config = dict(defaults(), flow="steady", rate=2, warmup=0, duration=12)
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            server, "CACHE", Path(tmp)
        ):
            run = server.ensure_run(config)
            with ZipFile(server.CACHE / (run["id"] + ".zip")) as archive:
                summary = json.loads(archive.read("summary"))
                self.assertEqual(summary["kpi"], run["kpi"])
                self.assertTrue(summary["tasks"])
            with patch.object(server.subprocess, "run") as worker:
                self.assertEqual(server.ensure_run(config), run)
                worker.assert_not_called()

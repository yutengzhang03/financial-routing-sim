"""W2 and W3 own separate players and prediction endpoints."""

import unittest
from pathlib import Path

from week2.demo import __main__ as w2
from week3.demo import server as w3


class DemoIsolationTest(unittest.TestCase):
    def test_separate_assets(self):
        base = Path(__file__).resolve().parents[2]
        for label, server in (("week2", w2), ("week3", w3)):
            root = base / label / "demo" / "static"
            with self.subTest(label=label):
                for url in (
                    "/",
                    "/cluster.js",
                    "/replay.js",
                    "/style.css",
                    "/distribution.js",
                    "/return-flow.js",
                ):
                    path = server.FILES[url][1].resolve()
                    self.assertEqual(path.parent, root)
                    self.assertTrue(path.is_file())
                html = server.FILES["/"][1].read_text()
                self.assertEqual('id="router"' in html, server is w3)
                self.assertEqual('id="variant"' in html, server is w3)
                self.assertEqual("/impact.png" in server.FILES, server is w3)
                self.assertEqual("/effort.png" in server.FILES, server is w2)

    def test_predictors(self):
        self.assertEqual(w2.predict.__module__, "week2.predict.web")
        self.assertEqual(w3.predict.__module__, "week3.demo.web")
        with self.assertRaises(ValueError):
            w2.predict(
                dict(
                    users=60,
                    policy="predict",
                    target=94,
                    cards=[36, 10, 2],
                    input=None,
                    visible=None,
                    horizon=90,
                    gap=1,
                    cache=True,
                    router="luna",
                    variant="combined",
                )
            )

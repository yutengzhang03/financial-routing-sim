"""Recompute the RouteFM score matrix under W3's frozen protocol in a scratch directory."""

import json, tempfile, os
from pathlib import Path
from week3 import prepare
from week3.router import PATH


def refresh():
    old = json.loads(PATH.read_text())
    with tempfile.TemporaryDirectory() as tmp:
        here = prepare.HERE
        d = Path(tmp)
        (d / "week3/fixtures").mkdir(parents=True)
        (d / "week2/benchmark").mkdir(parents=True)
        (d / "week2/benchmark/summary.json").write_bytes(
            (here.parent / "week2/benchmark/summary.json").read_bytes()
        )
        try:
            prepare.HERE = d / "week3"
            runs = Path(os.environ.get("CF_RUNS", here.parents[1] / "gf/runs"))
            prepare.build(runs, Path(os.environ.get("CF_ARCHIVE", "data.zip")))
        finally:
            prepare.HERE = here
        new = json.loads((d / "week3/fixtures/router.json").read_text())
        assert old["sha256"] == new["sha256"]
        errs = [
            abs(a - b)
            for k in old["cases"]
            for i, t in enumerate(old["cases"][k])
            for a, b in zip(t[1], new["cases"][k][i][1], strict=True)
        ]
        assert len(errs) == 4270 and max(errs) < 1e-5
        print("427 x 10 scores, max absolute difference", max(errs))


if __name__ == "__main__":
    refresh()

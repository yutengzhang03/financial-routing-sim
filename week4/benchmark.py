"""Reproduce the paired W4 acceptance grid, using local router fixtures only."""

import argparse, csv
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from .simulation.config import defaults
import week3
from .simulation.report import compute

SETUPS = ("expected", "cluster", "double", "boost", "alt-cards", "alt-speed")


def run(job):
    rate, seed, k = job
    c = defaults()
    c.update(
        seed=seed,
        duration=180,
        warmup=0,
        rate=rate,
        flow="steady",
        method="expected" if k == "expected" else "cluster",
        dynamic=k in ("boost", "alt-cards", "alt-speed"),
        alpha=2 if k == "double" else 1,
    )
    if k == "alt-cards":
        for key, n in zip("HML", (32, 12, 4)):
            c["pools"][key]["cards"] = n
    if k == "alt-speed":
        c["pools"]["H"].update(prefill=36000, source="敏感性假设 +20%")
    with TemporaryDirectory() as d:
        m = compute(c, Path(d) / "result.zip")
    return dict(rate=rate, seed=seed, scenario=k, stream=m["stream"], **m["kpi"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("runs/week4/grid.csv"))
    parser.add_argument("--workers", type=int, default=4)
    a = parser.parse_args()
    jobs = list(product([7.5, 800 / 60, 15], range(301, 306), SETUPS))
    refs = {}
    # Only compare to archived Luna runs when the matching local fixtures exist.
    compare = defaults()["router"] == "luna" and (Path(week3.__file__).parent / "alpha/results").is_dir()
    for k in SETUPS[:4] if compare else ():
        with (Path(week3.__file__).parent / "alpha/results" / (k + ".csv")).open() as f:
            for row in csv.DictReader(f):
                if row["dataset"] == "dialogue" and row["router"] == "luna":
                    refs[float(row["rate"]), int(row["seed"]), k] = row
    if compare and len(refs) != 60:
        raise ValueError("W3 reference grid incomplete")
    rows = []
    with ProcessPoolExecutor(a.workers) as pool:
        for j, r in zip(jobs, pool.map(run, jobs)):
            if j in refs:
                for key, m in [
                    ("time", "seconds"),
                    ("accuracy", "accuracy"),
                    ("wait", "wait"),
                    ("p95", "p95"),
                    ("calls", "calls"),
                ]:
                    if abs(float(refs[j][m]) - r[key]) > 1e-7:
                        raise RuntimeError((j, key, r[key], refs[j][m]))
            rows.append(r)
            if len(rows) % 6 == 0:
                if len(set(x["stream"] for x in rows[-6:])) != 1:
                    raise ValueError("Unpaired arrivals")
                print(len(rows), "/", len(jobs), flush=True)
    a.output.parent.mkdir(exist_ok=True, parents=True)
    with a.output.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()

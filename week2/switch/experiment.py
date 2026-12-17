"""Paired latency and accuracy comparisons for the configured W2 deployment."""

from pathlib import Path
import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, astuple
from itertools import product
from statistics import mean

from week2.baseline.day3 import SEEDS, csv_write, digest
from week2.baseline.day3_report import interval
from week2.baseline.replay import CONFIG, SOURCE
from .engine import simulate
from .policy import Config, POLICIES, ROOT, QUALITY, stream

OUT = ROOT / "results"
USERS = (60, 300, 450, 600, 750, 900, 1050, 1200, 1500, 1800, 2400)
BASELINE = "H"
ROUTES = ("joint", "model", "entry_step", "task", "cascade", "random")
METHODS = (BASELINE, *ROUTES)
METRICS = ("mean_s", "accuracy")


def run(job):
    users, seed, policy = job
    cfg = Config(policy)
    tasks = stream(users, seed, cfg.horizon)
    result = simulate(tasks, seed, cfg, finish_all=True)
    return dict(
        users=users,
        seed=seed,
        policy=policy,
        cards="/".join(map(str, cfg.cards)),
        stream_hash=digest([astuple(t) for t in tasks]),
        tasks=len(tasks),
        complete=result["complete"],
        correct=result["correct"],
        mean_s=result["mean_s"],
        accuracy=result["accuracy"],
    )


def summarize(rows):
    index = {(r["users"], r["policy"], r["seed"]): r for r in rows}
    assert len(index) == len(rows) == len(USERS) * len(METHODS) * len(SEEDS)
    summaries, pairs = [], []
    for users, policy in product(USERS, METHODS):
        batch = [index[users, policy, s] for s in SEEDS]
        references = [index[users, BASELINE, s] for s in SEEDS]
        for row, reference in zip(batch, references, strict=True):
            assert row["stream_hash"] == reference["stream_hash"]
            assert row["tasks"] == row["complete"] == reference["tasks"]
            assert row["cards"] == "/".join(map(str,Config().cards))
        header = dict(users=users, policy=policy, cards=batch[0]["cards"])
        summary = dict(**header, tasks=sum(r["tasks"] for r in batch))
        for key in METRICS:
            avg, lo, hi = interval([r[key] for r in batch])
            summary.update({key: avg, key + "_lo95": lo, key + "_hi95": hi})
            if policy != BASELINE:
                diffs = [r[key] - ref[key] for r, ref in zip(batch, references, strict=True)]
                diff, low, high = interval(diffs)
                pairs.append(dict(**header, metric=key, mean=diff, lo95=low, hi95=high))
        summary["time_saved_fraction"] = 1 - summary["mean_s"] / mean(r["mean_s"] for r in references)
        summaries.append(summary)
    csv_write(OUT / "summary.csv", summaries)
    csv_write(OUT / "paired.csv", pairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    work = list(product(USERS, SEEDS, METHODS))
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows = []
        for i, row in enumerate(pool.map(run, work), 1):
            rows.append(row)
            if i % 50 == 0:
                print(i, "/", len(work), flush=True)
    csv_write(OUT / "runs.csv", rows)
    summarize(rows)
    config = dict(
        users=USERS,
        seeds=SEEDS,
        baseline=BASELINE,
        policies={key: POLICIES[key] for key in METHODS},
        quality=QUALITY,
        defaults=asdict(Config(BASELINE)),
        finish_all=True,
        length_model=hashlib.sha256((Path(__file__).parents[1]/"lengths/__init__.py").read_bytes()).hexdigest(),
        hashes={
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (ROOT / "cases.json", CONFIG, SOURCE, ROOT.parent / "baseline/d4/prefixes.csv")
        },
    )
    (OUT / "config.json").write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n")
    print("Verified", len(rows), "paired runs")


if __name__ == "__main__":
    main()

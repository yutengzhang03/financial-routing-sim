"""Run paired predictive routing on the original fixed-rule task streams."""

import argparse
import csv
import json
import hashlib
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, astuple
from itertools import product
from pathlib import Path
from statistics import mean

from week2.baseline.day3 import SEEDS, csv_write, digest
from week2.baseline.day3_report import interval
from week2.switch.experiment import USERS, OUT as RULES
from week2.switch.policy import Config, stream, ROOT as SWITCH
from week2.baseline.replay import CONFIG, SOURCE
from .solver import ACTIONS, PRIOR
from .engine import Options, simulate

ROOT = Path(__file__).parent
OUT = ROOT / "results"
TARGETS = (0.90, 0.91, 0.92, 0.93, 0.94, 0.945, 0.95, 0.955, 0.96, 0.965, 0.97, 0.975, 0.98, 0.99)
EXTRAS = {
    "six": Options(six_only=True),
    "no_cache_prediction": Options(predict_cache=False),
    "no_queue_prediction": Options(predict_queue=False),
    "noisy": Options(reliability=0.60),
    "more_precise": Options(reliability=0.95),
    "long": Options(),
    "long_blind": Options(predict_cache=False),
}


def jobs():
    for users, seed, mode in product(USERS, SEEDS, ("predict", "ideal")):
        for target in TARGETS if users in (300, 900, 1500) else (0.95,):
            yield mode, users, seed, Options(target=target, ideal=mode == "ideal")
    for users, seed, mode in product((300, 900, 1500), SEEDS, EXTRAS):
        yield mode, users, seed, EXTRAS[mode]


def run(job):
    mode, users, seed, opt = job
    cfg = Config(prompt=8192 if mode.startswith("long") else None)
    tasks = stream(users, seed)
    r, _, calls = simulate(tasks, seed, opt, cfg)
    counts = Counter(c.action_id for c in calls)
    return dict(
        mode=mode,
        users=users,
        seed=seed,
        target=opt.target,
        stream_hash=digest([astuple(t) for t in tasks]),
        **r,
        **{a.name: counts[i] for i, a in enumerate(ACTIONS)},
    )


def read(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def summary(rows):
    baseline = {(r["policy"], int(r["users"]), int(r["seed"])): r for r in read(RULES / "runs.csv")}
    data = {(r["mode"], r["users"], r["seed"], r["target"]): r for r in rows}
    assert len(rows) == len(data) == len(list(jobs()))
    summaries = []
    pairs = []
    for mode, users, seed, opt in jobs():
        if seed != SEEDS[0]:
            continue
        batch = [data[mode, users, s, opt.target] for s in SEEDS]
        for r in batch:
            base = baseline["H", users, r["seed"]]
            assert r["stream_hash"] == base["stream_hash"] and base["cards"] == "/".join(map(str,Config().cards))
            assert r["complete"] == r["tasks"] == int(base["tasks"])
            assert r["calls"] == r["steps"] + r["retries"]
        header = dict(mode=mode, users=users, target=opt.target)
        summaries.append(
            dict(
                **header,
                **{
                    k: mean(r[k] for r in batch)
                    for k in (
                        "mean_s",
                        "accuracy",
                        "step_accuracy",
                        "fallback",
                        "expected_s",
                        "predicted_accuracy",
                        "confidence",
                        "switches",
                        "retries",
                        "generated",
                        "cached",
                        "cache_est",
                        "faster_switches",
                        "quality_switches",
                        "predicted_gain_s",
                        "steps",
                        "tasks",
                    )
                },
            )
        )
        if mode in ("predict", "ideal"):
            refs = {p: [baseline[p, users, s] for s in SEEDS] for p in ("joint", "H")}
            if mode == "ideal":
                refs["predict"] = [data["predict", users, s, opt.target] for s in SEEDS]
        else:
            ref = "long" if mode == "long_blind" else "predict"
            if mode == "long":
                continue
            refs = {ref: [data[ref, users, s, opt.target] for s in SEEDS]}
        for ref, reference in refs.items():
            for k in ("mean_s", "accuracy"):
                diffs = [a[k] - float(b[k]) for a, b in zip(batch, reference, strict=True)]
                avg, lo, hi = interval(diffs)
                pairs.append(dict(**header, reference=ref, metric=k, mean=avg, lo95=lo, hi95=hi))
    csv_write(OUT / "summary.csv", summaries)
    csv_write(OUT / "paired.csv", pairs)
    # Retrospective empirical envelope, kept separate from online decision thresholds.
    envelope = []
    for users, mode, minimum in product((300, 900, 1500), ("predict", "ideal"), (0.90, 0.93, 0.95, 0.97)):
        viable = [
            r for r in summaries if r["users"] == users and r["mode"] == mode and r["accuracy"] >= minimum
        ]
        best = min(viable, key=lambda r: r["mean_s"], default={})
        envelope.append(
            dict(
                users=users,
                mode=mode,
                task_floor=minimum,
                step_target=best.get("target"),
                mean_s=best.get("mean_s"),
                accuracy=best.get("accuracy"),
            )
        )
    csv_write(OUT / "envelope.csv", envelope)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workers", type=int, default=6)
    args = p.parse_args()
    OUT.mkdir(exist_ok=True)
    work = list(jobs())
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows = []
        for i, row in enumerate(pool.map(run, work), 1):
            rows.append(row)
            if i % 25 == 0:
                print(f"{i}/{len(work)}", flush=True)
    csv_write(OUT / "runs.csv", rows)
    summary(rows)
    flags = dict(
        center=asdict(Options()),
        config=asdict(Config()),
        actions=[asdict(a) for a in ACTIONS],
        variants={k: asdict(v) for k, v in EXTRAS.items()},
        prior=PRIOR,
        targets=TARGETS,
        users=USERS,
        seeds=SEEDS,
        baseline_commit="W2 36/9/3 paired baseline",
        length_model=hashlib.sha256((Path(__file__).parents[1]/"lengths/__init__.py").read_bytes()).hexdigest(),
        hashes={
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (
                SWITCH / "cases.json",
                RULES / "runs.csv",
                CONFIG,
                SOURCE,
                SWITCH.parent / "baseline/d4/prefixes.csv",
            )
        },
    )
    (OUT / "config.json").write_text(json.dumps(flags, indent=2) + "\n")
    print("Verified", len(rows), "runs")


if __name__ == "__main__":
    main()

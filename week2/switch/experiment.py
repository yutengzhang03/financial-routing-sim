"""Paired W2 experiment. Run from the repository root with python3 -m week2.switch.experiment."""

import argparse
import hashlib
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, astuple
from itertools import product
from statistics import mean

from week2.day3 import SEEDS, csv_write, digest
from week2.day3_report import interval
from week2.replay import CONFIG, SOURCE
from .engine import simulate
from .policy import Config, POLICIES, ROOT, QUALITY, stream

OUT = ROOT / "results"
USERS = (60, 300, 450, 600, 750, 900, 1050, 1200, 1500, 1800, 2400)
SOLO = {"H": (48, 0, 0), "M": (0, 48, 0), "L": (0, 0, 48)}
VARIANTS = {
    "cold": dict(cache=False),
    "no_retry": dict(retry=False),
    "narrow_gap": dict(gap=0.5),
    "wide_gap": dict(gap=1.25),
    "poor_detection": dict(detection=0.5),
    "slow_link": dict(transfer_ms=100),
    "long": dict(prompt=8192),
    "long_cold": dict(prompt=8192, cache=False),
}
METRICS = (
    "accuracy",
    "offered_accuracy",
    "coverage",
    "ontime_rate",
    "good_rate",
    "throughput",
    "goodput",
    "mean_s",
    "p95_s",
    "ttft_p95_s",
    "ttft_coverage",
    "wait_per_offered_s",
    "waiting",
    "pending",
    "gpu_s_per_correct",
    "switches",
    "switch_prefill",
    "cached",
    "retries",
    "generated",
    "inherited_errors",
    "tasks",
    "complete",
    "met",
)


def jobs():
    for users, seed in product(USERS, SEEDS):
        for policy in POLICIES:
            yield "base", users, seed, Config(policy)
        for policy, cards in SOLO.items():
            yield "solo", users, seed, Config(policy, cards)
    for name, users, seed, policy in product(VARIANTS, (600, 1200), SEEDS, ("step", "joint", "cascade")):
        yield name, users, seed, Config(policy, **VARIANTS[name])


def run(job):
    name, users, seed, cfg = job
    tasks = stream(users, seed, cfg.horizon)
    result = simulate(tasks, seed, cfg)
    return dict(
        suite=name,
        users=users,
        seed=seed,
        policy=cfg.policy,
        cards="/".join(map(str, cfg.cards)),
        stream_hash=digest([astuple(t) for t in tasks]),
        **result
    )


def summarize(rows):
    index = {(r["suite"], r["users"], r["policy"], r["seed"]): r for r in rows}
    assert len(rows) == len(index) == len(list(jobs()))
    summaries = []
    pairs = []
    for name, users, seed, cfg in jobs():
        if seed != SEEDS[0]:
            continue
        batch = [index[name, users, cfg.policy, s] for s in SEEDS]
        for r in batch:
            assert r["stream_hash"] == index["base", users, "joint", r["seed"]]["stream_hash"]
        header = dict(suite=name, users=users, policy=cfg.policy, cards=batch[0]["cards"])
        summaries.append(
            dict(
                **header,
                **{
                    key: mean(r[key] for r in batch) if all(r[key] is not None for r in batch) else None
                    for key in METRICS
                }
            )
        )
        for key in ("good_rate", "goodput", "accuracy", "coverage", "p95_s"):
            if name in ("base", "solo"):
                diffs = [index["base", users, "joint", r["seed"]][key] - r[key] for r in batch]
            else:
                diffs = [r[key] - index["base", users, cfg.policy, r["seed"]][key] for r in batch]
            avg, lo, hi = interval(diffs)
            pairs.append(dict(**header, metric=key, mean=avg, lo95=lo, hi95=hi))
    csv_write(OUT / "summary.csv", summaries)
    csv_write(OUT / "paired.csv", pairs)
    effects = []
    for users, metric in product(USERS, ("accuracy", "good_rate", "goodput")):
        cells = {
            p: [index["base", users, p, seed][metric] for seed in SEEDS]
            for p in ("entry", "entry_step", "model", "joint")
        }
        for effect, weights in {
            "switch_at_light": (-1, 0, 1, 0),
            "switch_at_dynamic": (0, -1, 0, 1),
            "effort_at_fixed": (-1, 1, 0, 0),
            "effort_at_dynamic": (0, 0, -1, 1),
            "interaction": (1, -1, -1, 1),
        }.items():
            values = [sum(x * w for x, w in zip(sample, weights)) for sample in zip(*cells.values())]
            avg, lo, hi = interval(values)
            effects.append(dict(users=users, metric=metric, effect=effect, mean=avg, lo95=lo, hi95=hi))
    csv_write(OUT / "ablation.csv", effects)
    cap = []
    for name, policies in (("base", POLICIES), ("solo", SOLO)):
        for policy, threshold in product(policies, (0.70, 0.80, 0.90)):
            supported = 0
            for row in summaries:
                if row["suite"] == name and row["policy"] == policy:
                    if row["good_rate"] < threshold:
                        break
                    supported = row["users"]
            cap.append(dict(suite=name, policy=policy, threshold=threshold, max_tested_users=supported))
    csv_write(OUT / "capacity.csv", cap)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    work = list(jobs())
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        rows = []
        for i, row in enumerate(pool.map(run, work), 1):
            rows.append(row)
            if i % 100 == 0:
                print(i, "/", len(work), flush=True)
    csv_write(OUT / "runs.csv", rows)
    summarize(rows)
    config = dict(
        users=USERS,
        seeds=SEEDS,
        policies=POLICIES,
        quality=QUALITY,
        defaults=asdict(Config()),
        variants=VARIANTS,
        solo=SOLO,
        hashes={
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (ROOT / "cases.json", CONFIG, SOURCE, ROOT.parent / "d4/prefixes.csv")
        },
    )
    (OUT / "config.json").write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n")
    print("Verified", len(rows), "paired runs")


if __name__ == "__main__":
    main()

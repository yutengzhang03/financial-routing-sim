"""Paired service-rate sweep on the locked, high-load D4 task stream."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path
from statistics import mean

from .day3 import SEEDS, csv_write
from .day3_report import interval
from .day4 import ROOT, Scenario, cohort, execute
from .day4_report import read, entry
from .replay import PREFILL, profiles

POLICIES = (Scenario("light", True), Scenario("step", True, 0.25))


def settings(model):
    for label, speed in PREFILL[model].items():
        yield label, speed, 1.0
    if model == "M":
        yield "previous", 6500, 1.0
        yield "decode_slow", PREFILL[model]["center"], 0.75
        yield "decode_fast", PREFILL[model]["center"], 1.25


def run(job):
    model, (label, speed, decode), scenario, seed = job
    deployment = profiles()
    deployment[model]["prefill_tokens_per_second"] = speed
    if model == "M":
        deployment[model]["decode_scale"] = decode
    # Independent queues: binding and random draws depend on the original task IDs.
    tasks = [t for t in cohort("heavy", seed) if t.model == model]
    replay = execute(tasks, seed, scenario, deployment=deployment)
    fields = (
        "cohort_hash",
        "tasks",
        "mature",
        "offered_tokens",
        "ontime",
        "complete",
        "throughput",
        "ontime_rate",
        "coverage",
        "p95_complete",
    )
    return dict(
        model=model,
        variant=label,
        prefill_tps=speed,
        decode_scale=decode,
        policy=scenario.policy,
        seed=seed,
        **{k: replay[k] for k in fields},
    )


def summarize(out):
    published = {entry(r): r for name in ("runs.csv", "boundary.csv") for r in read(out, name)}
    rows = read(out, "sensitivity.csv")
    data = {(r["model"], r["variant"], r["policy"], int(r["seed"])): r for r in rows}
    assert len(data) == len(rows) == len(SEEDS) * len(POLICIES) * sum(len(list(settings(m))) for m in PREFILL)
    for scenario, seed in product(POLICIES, SEEDS):
        # A pool-only replay must recover the original mixed run exactly.
        original = published["heavy", scenario, seed]
        center = [data[m, "center", scenario.policy, seed] for m in PREFILL]
        for metric in ("tasks", "mature", "complete", "ontime"):
            assert sum(int(r[metric]) for r in center) == int(original[metric])
        for r in center:
            assert r["complete"] == original["complete_" + r["model"]]
    summary = []
    for m in PREFILL:
        for label, speed, decode in settings(m):
            cell = dict(model=m, variant=label, prefill_tps=speed, decode_scale=decode)
            for scenario in POLICIES:
                batch = [data[m, label, scenario.policy, s] for s in SEEDS]
                for r in batch:
                    base = data[m, "center", scenario.policy, int(r["seed"])]
                    assert r["cohort_hash"] == base["cohort_hash"]
                    assert r["offered_tokens"] == base["offered_tokens"]
                for k in ("ontime_rate", "throughput", "coverage", "p95_complete"):
                    cell[scenario.policy + "_" + k] = mean(float(r[k]) for r in batch)
            for k in ("ontime_rate", "throughput"):
                delta = [
                    float(data[m, label, "step", s][k]) - float(data[m, label, "light", s][k]) for s in SEEDS
                ]
                for field, value in zip(("mean", "lo95", "hi95"), interval(delta)):
                    cell[k + "_delta_" + field] = value
            summary.append(cell)
    csv_write(out / "sensitivity_summary.csv", summary)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--summarize-only", action="store_true", help="Check against the complete D4 matrix")
    args = parser.parse_args()
    if not args.summarize_only:
        jobs = [(m, c, p, s) for m in PREFILL for c, p, s in product(settings(m), POLICIES, SEEDS)]
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            rows = []
            for i, r in enumerate(pool.map(run, jobs), 1):
                rows.append(r)
                if i % 20 == 0:
                    print(f"{i}/{len(jobs)}", flush=True)
        csv_write(args.out / "sensitivity.csv", rows)
    else:
        summarize(args.out)

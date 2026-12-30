"""Matched offline runs. python3 -m week3.study"""

import csv
from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from statistics import mean
from week2.predict.engine import Options, simulate
from week2.predict.solver import HIGH_ACTIONS
from week2.switch.engine import simulate as rule
from week2.switch.mix import CARDS, DEFAULT_MIX, workload
from week2.switch.policy import BANK, Config
from week2.switch.conversation import RELIABILITY
from .router import EXPANDED, MODES, forecast, latency, load

OUT = Path(__file__).with_name("results")
SEEDS = range(101, 106)
RATES = (450, 650, 800, 900)
MEASURED = ("jev", "routefm", *EXPANDED)
METHODS = ("H", "joint", "simulated", "keyword", *MEASURED)
SWEEP = (90, 92, 95, 96, 98)


def write(name, rows):
    OUT.mkdir(exist_ok=True)
    with (OUT / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def errors():
    rows = []
    for method in ("keyword", *MEASURED):
        per_action = [[] for _ in HIGH_ACTIONS]
        for key, steps in BANK.items():
            for t, step in enumerate(steps):
                dist, scores = forecast(method, key, t, step["signal"])
                for i, a in enumerate(HIGH_ACTIONS):
                    pred = (
                        scores[i]
                        if scores is not None
                        else sum(w * p for w, p in zip(dist, a.success))
                    )
                    true = a.success[step["difficulty"]]
                    per_action[i].append(pred - true)
        for name, values in [
            ("all", sum(per_action, [])),
            *zip(load()["actions"], per_action),
        ]:
            rows.append(
                dict(
                    method=method,
                    action=name,
                    n=len(values),
                    mae_pp=100 * mean(map(abs, values)),
                    bias_pp=100 * mean(values),
                )
            )
    return rows


def run(job):
    rate, seed, method, target, historical = job
    cfg = Config(
        cards=CARDS,
        policy=method if method not in MODES else "joint",
        styles=True,
        regenerate=0.03,
        local=True,
        tuned=True,
        refined=True,
        revised=True,
        optimized=True,
        horizon=180,
    )
    tasks = workload(rate, seed, cfg.horizon, DEFAULT_MIX)
    digest = sha256(
        json.dumps([(t.id, t.arrival, t.case) for t in tasks]).encode()
    ).hexdigest()
    if method in MODES:
        ms = latency(method, historical)
        opt = Options(
            router=method, target=target / 100, reliability=RELIABILITY, router_ms=ms
        )
        stats, _, calls = simulate(tasks, seed, opt, cfg, finish_all=True)
    else:
        ms = 0
        stats, _, calls = rule(tasks, seed, cfg, trace=True, finish_all=True)
    n = len(tasks)
    first = [c for c in calls if not c.retry]
    assert stats["complete"] == n and len(first) == sum(
        len(BANK[t.case]) for t in tasks
    )
    return dict(
        method=method,
        target=target,
        historical=int(historical),
        per_min=rate,
        seed=seed,
        stream_sha256=digest,
        unique_cases=len({t.case for t in tasks}),
        tasks=n,
        steps=len(first),
        calls=len(calls),
        ms=ms,
        correct=stats["correct"],
        accuracy=stats["accuracy"],
        mean_s=stats["mean_s"],
        wait_s=sum(c.start - c.arrival for c in calls) / n,
        routing_s=sum(getattr(c, "routing_s", 0) for c in calls) / n,
        fallback=stats.get("fallback", ""),
        **{m: sum(c.model == m for c in first) / len(first) for m in "HML"},
        tokens_per_task=sum(c.output for c in calls) / n
    )


def main():
    OUT.mkdir(exist_ok=True)
    jobs = list(product(RATES, SEEDS, METHODS, [94], [False]))
    jobs += list(product(RATES, SEEDS, MEASURED, [94], [True]))
    jobs += list(product([800], SEEDS, ["keyword", *MEASURED], SWEEP, [False]))
    with ProcessPoolExecutor(4) as pool:
        rows = []
        for i, r in enumerate(pool.map(run, jobs), 1):
            rows.append(r)
            if not i % 25:
                print(i, len(jobs), flush=True)
    summarize(rows)


def summarize(rows):
    summary = []
    for rate in RATES:
        for seed in SEEDS:
            paired = [r for r in rows if (r["per_min"], r["seed"]) == (rate, seed)]
            assert (
                len({(r["stream_sha256"], r["steps"], r["calls"]) for r in paired}) == 1
            )
            assert all(r["unique_cases"] == len(BANK) for r in paired)
    group_keys = ("per_min", "target", "historical", "method")
    groups = {}
    for r in rows:
        groups.setdefault(tuple(r[k] for k in group_keys), []).append(r)
    for key, group in groups.items():
        assert len(group) == len(SEEDS)
        result = dict(zip(group_keys, key))
        for metric in (
            "ms",
            "accuracy",
            "mean_s",
            "wait_s",
            "routing_s",
            "fallback",
            "H",
            "M",
            "L",
            "tokens_per_task",
        ):
            result[metric] = (
                mean(r[metric] for r in group) if group[0][metric] != "" else ""
            )
        summary.append(result)
    write("errors.csv", errors())
    write("runs.csv", rows)
    write("summary.csv", summary)
    print("Paired runs", len(rows))


if __name__ == "__main__":
    main()

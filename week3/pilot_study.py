"""Matched 12-turn pilot. Simulate load by repetition, not by imputing missing rows."""

from concurrent.futures import ProcessPoolExecutor
from itertools import product
from statistics import mean
from hashlib import sha256
import json
from week2.switch.policy import BANK, Config
from week2.switch.mix import CARDS
from week2.predict.engine import Options, simulate
from .router import latency
from .pilot import load, workload
from .study import SEEDS, write


def run(job):
    name, seed, historical = job
    cfg = Config(
        cards=CARDS,
        horizon=180,
        styles=True,
        local=True,
        regenerate=0.03,
        tuned=True,
        revised=True,
        refined=True,
        optimized=True,
    )
    tasks = workload(800, seed, cfg.horizon)
    opt = Options(router=name, target=0.94, router_ms=latency(name, historical))
    stats, _, calls = simulate(tasks, seed, opt, cfg, finish_all=True)
    first = [c for c in calls if not c.retry]
    assert len(first) == len(tasks) * 3 and stats["complete"] == len(tasks)
    return dict(
        model=name,
        seed=seed,
        historical=int(historical),
        ms=opt.router_ms,
        stream=sha256(
            json.dumps([(t.id, t.case, t.arrival) for t in tasks]).encode()
        ).hexdigest(),
        tasks=len(tasks),
        steps=len(first),
        calls=len(calls),
        accuracy=stats["accuracy"],
        seconds=stats["mean_s"],
        wait=sum(c.start - c.arrival for c in calls) / len(tasks),
        **{m: sum(c.model == m for c in first) / len(first) for m in "HML"}
    )


def summary(rows):
    out = []
    for name, m in load()["models"].items():
        classification = []
        direct = []
        for k, v in m.get("turns", {}).items():
            for item, step in zip(v, BANK[k], strict=True):
                classification.append(
                    item["choice"] == ("lookup", "single", "multi")[step["difficulty"]]
                )
                direct.append(item["direct"])
        stats = dict(
            model=name,
            label=m["label"],
            router_ms=m["ms"],
            hits=sum(classification) if classification else "",
            direct_L_off=direct.count("L/off") if direct else "",
        )
        for h in [0, 1]:
            group = [r for r in rows if r["model"] == name and r["historical"] == h]
            assert len(group) == len(SEEDS)
            for field in ["accuracy", "seconds", "wait", "H", "M", "L"]:
                stats[("historical_" if h else "") + field] = mean(
                    r[field] for r in group
                )
        out.append(stats)
    return out


def main():
    with ProcessPoolExecutor(4) as pool:
        rows = list(pool.map(run, product(load()["models"], SEEDS, [False, True])))
    for seed in SEEDS:
        assert len({(r["stream"], r["calls"]) for r in rows if r["seed"] == seed}) == 1
    write("pilot_runs.csv", rows)
    write("pilot_summary.csv", summary(rows))
    for row in summary(rows):
        print(
            row["model"],
            row["hits"],
            round(row["seconds"], 2),
            round(row["accuracy"] * 100, 2),
            round(row["historical_seconds"], 2),
        )


if __name__ == "__main__":
    main()

"""Same workload, four policy variants; compare paired seeds without tuning on test."""

from hashlib import sha256
from statistics import mean
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from week2.predict.engine import simulate, Options
from week2.switch.mix import workload, CARDS, DEFAULT_MIX
from week2.switch.policy import BANK, Config
from week3.study import MEASURED
from .calibrate import write

LAB_TARGET = 95
SEEDS = tuple(range(301, 306))
RATES = (450, 800, 900)
MODES = {
    "original": (False, 0.0),
    "calibrated": (True, 0.0),
    "cluster": (False, 1.0),
    "combined": (True, 1.0),
}


def config(horizon):
    return Config(
        cards=CARDS,
        styles=True,
        regenerate=0.03,
        local=True,
        revised=True,
        tuned=True,
        refined=True,
        optimized=True,
        horizon=horizon,
    )


def options(router, mode):
    calibrated, alpha = MODES[mode]
    return Options(
        router=router,
        target=LAB_TARGET / 100,
        calibrate=calibrated,
        external_weight=alpha,
    )


def run(job):
    router, mode, rate, seed = job
    cfg = config(180)
    tasks = workload(rate, seed, cfg.horizon, DEFAULT_MIX)
    opt = options(router, mode)
    m, h, calls = simulate(tasks, seed, opt, cfg, finish_all=True)
    first = [c for c in calls if not c.retry]
    n = len(tasks)
    assert m["complete"] == n and len(first) == sum(len(BANK[t.case]) for t in tasks)
    stream = sha256(repr([(t.case, t.arrival) for t in tasks]).encode()).hexdigest()
    return dict(
        router=router,
        mode=mode,
        rate=rate,
        seed=seed,
        stream=stream,
        n=n,
        steps=len(first),
        calls=len(calls),
        accuracy=m["accuracy"],
        seconds=m["mean_s"],
        wait=sum(c.start - c.arrival for c in calls) / n,
        tokens=m["generated"] / n,
        changed=m.get("changed_now", 0) / len(first),
        fallback=m["fallback"],
        **{k: sum(c.model == k for c in first) / len(first) for k in "HML"}
    )


def aggregate(rows):
    summary = []
    for rate, seed in product(RATES, SEEDS):
        group = [r for r in rows if r["rate"] == rate and r["seed"] == seed]
        assert len(group) == len(MEASURED) * len(MODES)
        assert len({(r["stream"], r["n"], r["steps"], r["calls"]) for r in group}) == 1
    for rate, router, mode in product(RATES, MEASURED, MODES):
        g = [
            r
            for r in rows
            if (r["rate"], r["router"], r["mode"]) == (rate, router, mode)
        ]
        assert {x["seed"] for x in g} == set(SEEDS)
        summary.append(
            dict(
                rate=rate,
                router=router,
                mode=mode,
                **{
                    k: mean(r[k] for r in g)
                    for k in [
                        "accuracy",
                        "seconds",
                        "wait",
                        "tokens",
                        "changed",
                        "fallback",
                        "H",
                        "M",
                        "L",
                    ]
                }
            )
        )
    write("paired.csv", rows)
    write("summary.csv", summary)


def main():
    jobs = list(product(MEASURED, MODES, RATES, SEEDS))
    # Interleave seeds and variants for each setting, including time to drain.
    jobs.sort(
        key=lambda r: (RATES.index(r[2]) if r[2] != 800 else -1, r[3], r[0], r[1])
    )
    rows = []
    with ProcessPoolExecutor(5) as pool:
        for i, row in enumerate(pool.map(run, jobs), 1):
            rows.append(row)
            if i % 32 == 0:
                print(i, len(jobs), flush=True)
                write("paired.csv", rows)
    aggregate(rows)


if __name__ == "__main__":
    main()

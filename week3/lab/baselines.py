"""Compare all routing policies on matched streams. No network calls."""

from concurrent.futures import ProcessPoolExecutor
from itertools import product
from statistics import fmean
from math import prod
from collections import Counter
from week1.engine import percentile
from week2.predict.solver import HIGH_ACTIONS
from .ideal import BASELINES, POLICIES, replay, stream_hash
from .paired import MEASURED, SEEDS, RATES, LAB_TARGET, BANK
from .calibrate import write

HIGH = max(RATES)
METHODS = BASELINES + POLICIES
METRICS = (
    "accuracy",
    "seconds",
    "wait",
    "p95",
    "tokens",
    "H",
    "M",
    "L",
    "H_wait",
    "M_wait",
    "L_wait",
    "below",
    "expected_accuracy",
    "high_effort",
)


def jobs():
    # The all10 baseline is independent of forecasts: run it only once per stream.
    yield from product(["ideal"], METHODS, RATES, SEEDS)
    yield from product(MEASURED, METHODS[1:], [HIGH], SEEDS)


def path_probability(steps, choices):
    """Conditional success given selected actions, using each ancestor once.

    Applies to these local policies: choices don't look at realized correctness,
    and optional regeneration repeats the action with the same marginal success.
    """
    if not steps or len(steps) != len(choices):
        raise ValueError("Need one choice per turn")
    needed = {len(steps) - 1}
    for i in reversed(range(len(steps))):
        if i in needed:
            needed.update(steps[i]["parents"])
    return prod(
        HIGH_ACTIONS[choices[i]].success[steps[i]["difficulty"]] for i in sorted(needed)
    )


def run(job):
    router, method, rate, seed = job
    tasks, c = replay(method, rate, seed, router)
    n = len(tasks)
    calls = c.released
    final = [c.sessions[t.id].history[-1] for t in tasks]
    first = [x for x in calls if not x.retry]
    assert all(x.end is not None for x in calls)
    assert len(first) == sum(len(BANK[t.case]) for t in tasks)
    assert all(
        not x.next or not x.next.retry or x.next.action_id == x.action_id for x in first
    )
    lat = [x.end - t.arrival for x, t in zip(final, tasks)]
    counts = Counter(x.action_id for x in first)

    def below(x):
        d = BANK[tasks[x.task].case][x.turn]["difficulty"]
        return HIGH_ACTIONS[x.action_id].success[d] < LAB_TARGET / 100

    return dict(
        router="none" if method == "all10" else router,
        method=method,
        rate=rate,
        seed=seed,
        stream=stream_hash(tasks),
        n=n,
        steps=len(first),
        calls=len(calls),
        accuracy=fmean(x.correct for x in final),
        seconds=fmean(lat),
        wait=sum(x.start - x.arrival for x in calls) / n,
        p95=percentile(lat, 0.95),
        tokens=sum(x.output for x in calls) / n,
        **{m: fmean(x.model == m for x in first) for m in "HML"},
        **{
            m + "_wait": sum(x.start - x.arrival for x in calls if x.model == m) / n
            for m in "HML"
        },
        below=fmean(below(x) for x in first),
        expected_accuracy=fmean(
            path_probability(
                BANK[t.case],
                [x.action_id for x in c.sessions[t.id].history if not x.retry],
            )
            for t in tasks
        ),
        high_effort=fmean(
            HIGH_ACTIONS[x.action_id].level in {"high", "max", "on_long", "xhigh"}
            for x in first
        ),
        **{a.name: counts[i] for i, a in enumerate(HIGH_ACTIONS)}
    )


def summarize(rows):
    keys = {("none" if m == "all10" else r, m, q, s) for r, m, q, s in jobs()}
    index = {(v["router"], v["method"], v["rate"], v["seed"]): v for v in rows}
    if len(index) != len(rows) or keys != set(index):
        raise ValueError("Missing or duplicate comparison")
    summaries = []
    for rate in RATES:
        for seed in SEEDS:
            g = [v for v in rows if (v["rate"], v["seed"]) == (rate, seed)]
            if len({(r["stream"], r["n"], r["steps"], r["calls"]) for r in g}) != 1:
                raise ValueError("Unmatched task streams")

        def add(name, method, g):
            summaries.append(
                dict(
                    rate=rate,
                    router=name,
                    method=method,
                    repeats=len(g),
                    **{k: fmean(v[k] for v in g) for k in METRICS}
                )
            )

        for m in METHODS:
            name = "none" if m == "all10" else "ideal"
            add(name, m, [index[name, m, rate, s] for s in SEEDS])
            if rate == HIGH and m != "all10":
                for r in MEASURED:
                    add(r, m, [index[r, m, rate, s] for s in SEEDS])
                add(
                    "macro8",
                    m,
                    [index[r, m, rate, s] for r, s in product(MEASURED, SEEDS)],
                )
    return summaries


def main():
    with ProcessPoolExecutor(6) as pool:
        rows = []
        for row in pool.map(run, jobs()):
            rows.append(row)
            if len(rows) % 40 == 0:
                print(len(rows), flush=True)
    summary = summarize(rows)
    write("baseline_runs.csv", rows)
    write("baseline_summary.csv", summary)


if __name__ == "__main__":
    main()

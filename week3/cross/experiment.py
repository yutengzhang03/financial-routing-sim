"""Fixed-policy one-call replays. No router or generation network access."""

from concurrent.futures import ProcessPoolExecutor
from itertools import product
from collections import defaultdict
from statistics import fmean
from dataclasses import dataclass
from contextlib import contextmanager
from random import Random
from week2.baseline.day3 import CASES
from week3.lab.ideal import IdealClock, BASELINES, POLICIES, SEEDS, HORIZON
from .common import DATASETS, digest, dump, read, quant

METHODS = BASELINES + POLICIES
RATES = (7.5, 15, 45, 60)
# Equalize computation class at both low and high load.
SCENARIOS = tuple(("natural", v) for v in RATES) + (("matched", 15), ("matched", 45))


@dataclass(frozen=True)
class Turn:
    id: int
    case: str
    arrival: float
    turns: tuple


def key(r):
    return "cross/" + r["dataset"] + "/" + r["id"]


@contextmanager
def lengths(rows):
    # The W2 prompt_length lookup is keyed by (case, model). Populate only
    # the worker's own, otherwise unused single-turn keys and restore on exit.
    added = []
    try:
        for r in rows:
            for m in "HML":
                k = key(r), m
                if k in CASES:
                    raise ValueError(k)
                n = int(r[m + "_prompt"])
                if not 0 < n <= 4096:
                    raise ValueError("Outside the W2 KV envelope")
                CASES[k] = [{"input": n, "reference": int(r[m + "_answer"])}]
                added.append(k)
        yield
    finally:
        for k in added:
            del CASES[k]


def stream(rows, scenario, rate, seed, horizon=HORIZON):
    if scenario not in ("natural", "matched") or rate <= 0 or not rows:
        raise ValueError("Unknown input stream")
    if any(r["part"] != "eval" for r in rows):
        raise ValueError("Reserved rows in evaluation")
    arrivals = Random(seed)
    selection = Random(seed + 1000)
    pairing = Random(seed + 2000)
    now = arrivals.expovariate(rate)
    strata = {d: [r for r in rows if int(r["difficulty"]) == d] for d in (1, 2)}
    out = []
    labels = []
    while now < horizon:
        if scenario == "matched" and not labels:
            labels = [1, 2]
            pairing.shuffle(labels)
        row = selection.choice(rows if scenario == "natural" else strata[labels.pop()])
        step = dict(signal=row["signal"], parents=(), difficulty=int(row["difficulty"]))
        out.append(Turn(len(out), key(row), now, (step,)))
        now += arrivals.expovariate(rate)
    return out


def metrics(calls, task_map):
    tt = [c.end - task_map[c.task].arrival for c in calls]
    return dict(
        n=len(calls),
        accuracy=fmean(c.correct for c in calls),
        seconds=fmean(tt),
        p95=quant(tt),
    )


def run(job, router="ideal", forecaster=None):
    dataset, scenario, rate, seed, method = job
    rows = [
        r for r in read("items.csv") if r["part"] == "eval" and r["dataset"] == dataset
    ]
    lookup = {key(r): r for r in rows}
    tasks = stream(rows, scenario, rate, seed)
    clock = IdealClock(method, seed, router=router)
    if forecaster is not None:
        clock.forecaster = forecaster
    with lengths(rows):
        clock.run([(t, [t]) for t in tasks])
    calls = clock.released
    last = [clock.sessions[t.id].history[-1] for t in tasks]
    assert len(calls) == len(tasks) + sum(c.retry for c in calls)
    assert all(
        c.end is not None
        and c.prompt == int(lookup[tasks[c.task].case][c.model + "_prompt"])
        for c in calls
    )
    assert all(not c.cached and c.turn == 0 for c in calls)
    header = dict(
        dataset=dataset, scenario=scenario, rate=rate, seed=seed, method=method
    )
    n = len(tasks)
    waits = defaultdict(float)
    buckets = defaultdict(list)
    for c in calls:
        waits[c.task] += c.start - c.arrival
    for c, t in zip(last, tasks):
        r = lookup[t.case]
        for axis in ("category", "source", "difficulty"):
            buckets[axis, r[axis]].append(c)

    def summarize(subset):
        data = metrics(subset, tasks)
        w = [waits[c.task] for c in subset]
        data.update(wait=fmean(w), wait_p95=quant(w))
        return data

    grouped = [
        dict(**header, axis=k[0], label=k[1], **summarize(g))
        for k, g in sorted(buckets.items())
    ]

    def queued(t):
        return sum(c.arrival <= t < c.start for c in calls)

    row = dict(
        **header,
        **summarize(last),
        calls=len(calls),
        arrivals=digest(repr([t.arrival for t in tasks])),
        stream=digest(repr([(t.case, t.arrival) for t in tasks])),
        classes=digest(repr([t.turns[0]["difficulty"] for t in tasks])),
        tokens=sum(c.output for c in calls) / n,
        throughput=n / max(c.end for c in last),
        window=sum(c.end <= HORIZON for c in last) / HORIZON,
        q60=queued(60),
        q120=queued(120),
        q180=queued(180),
        **{m: sum(c.model == m and not c.retry for c in calls) / n for m in "HML"}
    )
    return row, grouped


def validate(rows):
    expected = set(product(DATASETS, SCENARIOS, SEEDS, METHODS))
    ids = {
        (r["dataset"], (r["scenario"], r["rate"]), r["seed"], r["method"]) for r in rows
    }
    if expected != ids or len(rows) != len(ids):
        raise ValueError("Incomplete grid")
    for sc, seed in product(SCENARIOS, SEEDS):
        group = [
            r for r in rows if (r["scenario"], r["rate"]) == sc and r["seed"] == seed
        ]
        if len({(r["arrivals"], r["n"], r["calls"]) for r in group}) != 1:
            raise ValueError("Arrival / retry mismatch")
        if sc[0] == "matched" and len({r["classes"] for r in group}) != 1:
            raise ValueError("Unpaired difficulty")
        for ds in DATASETS:
            if len({r["stream"] for r in group if r["dataset"] == ds}) != 1:
                raise ValueError("Unpaired input")


def main():
    jobs = [
        (d, s, r, z, m)
        for (s, r), z, d, m in product(SCENARIOS, SEEDS, DATASETS, METHODS)
    ]
    out = []
    groups = []
    with ProcessPoolExecutor(6) as pool:
        for r, g in pool.map(run, jobs):
            out.append(r)
            groups.extend(g)
            if len(out) % 35 == 0:
                print(len(out), flush=True)
    validate(out)
    dump("runs.csv", out)
    dump("groups.csv", groups)


if __name__ == "__main__":
    main()

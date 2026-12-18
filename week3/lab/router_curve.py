"""Matched difficulty sensors on the unchanged W3 expected-time scheduler."""

import csv
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from itertools import product
from random import Random
from statistics import fmean
from week2.predict.engine import Options, OnlineClock, Session, check_capacity
from week2.predict.solver import posterior
from week3.router import forecast
from week3.study import MEASURED
from .calibrate import OUT, write
from .paired import config, BANK, DEFAULT_MIX, workload, RATES, SEEDS, LAB_TARGET
from .ideal import HORIZON, stream_hash

LEVELS = (70, 80, 90, 95, 100)
SIM = tuple(f"sim{p}" for p in LEVELS)
METHODS = (*SIM, *MEASURED)
HARD = tuple(m for m in METHODS if m not in ("sim100", "routefm"))


@lru_cache(maxsize=100000)
def observation(seed, task, turn):
    # Same decision-specific draw at all five reliability levels. Increasing
    # reliability can correct an error without creating another on a later turn.
    rng = Random((1 << 89) + (seed << 48) + (task << 12) + turn)
    return rng.random(), rng.choice((1, 2))


def sensor(truth, level, u, delta):
    return truth if u < level / 100 else (truth + delta) % 3


def one_hot(i):
    return tuple(float(i == j) for j in range(3))


@lru_cache(maxsize=4096)
def recorded(method, case, turn, signal):
    p, scores = forecast(method, case, turn, signal)
    return p, scores, None if scores is not None else p.index(max(p))


class CurveClock(OnlineClock):
    def __init__(self, method, seed, mode):
        if method not in (METHODS if mode == "native" else HARD) or mode not in (
            "native",
            "hard",
        ):
            raise ValueError((method, mode))
        cfg = config(HORIZON)
        check_capacity(cfg)
        opt = Options(
            router=method if method in MEASURED else "simulated",
            target=LAB_TARGET / 100,
        )
        super().__init__(cfg, opt, seed, False, True)
        self.method = method
        self.mode = mode
        self.forecaster = self.read_forecast
        self.labels = {}

    def decide(self, state, prev):
        self.task_id = state.task.id
        return super().decide(state, prev)

    def read_forecast(self, method, case, turn, signal):
        key = self.task_id, turn
        if self.method in SIM:
            level = int(self.method[3:])
            truth = BANK[case][turn]["difficulty"]
            label = sensor(truth, level, *observation(self.seed, *key))
            probs, scores = posterior(signal, label, level / 100), None
        else:
            probs, scores, label = recorded(method, case, turn, signal)
        self.labels[key] = label
        if self.mode == "hard":
            return one_hot(label), None
        return probs, scores


def replay(job):
    mode, method, rate, seed = job
    tasks = workload(rate, seed, HORIZON, DEFAULT_MIX)
    clock = CurveClock(method, seed, mode)
    for t in tasks:
        clock.sessions[t.id] = Session(t, Random((seed << 32) + t.id), None, [], [])
    clock.run([(t, [t]) for t in tasks])
    return tasks, clock


def run(job):
    mode, method, rate, seed = job
    tasks, clock = replay(job)
    calls = clock.released
    n = len(tasks)
    final = [clock.sessions[t.id].history[-1] for t in tasks]
    first = [c for c in calls if not c.retry]
    assert all(c.end is not None for c in calls)
    assert len(first) == len(clock.labels) == sum(len(BANK[t.case]) for t in tasks)
    assert len({t.id for t in tasks}) == n
    pairs = [
        (s["difficulty"], clock.labels[t.id, j])
        for t in tasks
        for j, s in enumerate(BANK[t.case])
    ]
    classified = method != "routefm"
    return dict(
        mode=mode,
        router=method,
        rate=rate,
        seed=seed,
        stream=stream_hash(tasks),
        n=n,
        steps=len(first),
        calls=len(calls),
        hit=fmean(a == b for a, b in pairs) if classified else "",
        under=fmean(a > b for a, b in pairs) if classified else "",
        over=fmean(a < b for a, b in pairs) if classified else "",
        accuracy=fmean(c.correct for c in final),
        seconds=fmean(c.end - t.arrival for t, c in zip(tasks, final)),
        wait=sum(c.start - c.arrival for c in calls) / n,
        tokens=sum(c.output for c in calls) / n,
        **{m: fmean(c.model == m for c in first) for m in "HML"},
    )


def validate(rows, mode):
    methods = METHODS if mode == "native" else HARD
    assert len(rows) == len(methods) * len(RATES) * len(SEEDS)
    for rate, seed in product(RATES, SEEDS):
        g = [r for r in rows if r["rate"] == rate and r["seed"] == seed]
        assert {r["router"] for r in g} == set(methods)
        assert len({(r["stream"], r["n"], r["steps"], r["calls"]) for r in g}) == 1
    if mode == "native":
        with (OUT / "paired.csv").open() as f:
            old = {
                (r["router"], int(r["rate"]), int(r["seed"])): r
                for r in csv.DictReader(f)
                if r["mode"] == "original"
            }
        with (OUT / "ideal_runs.csv").open() as f:
            old.update(
                {
                    ("sim100", int(r["rate"]), int(r["seed"])): r
                    for r in csv.DictReader(f)
                    if r["method"] == "expected"
                }
            )
        for r in rows:
            if r["router"] in (*MEASURED, "sim100"):
                ref = old[r["router"], r["rate"], r["seed"]]
                assert r["stream"] == ref["stream"]
                assert all(
                    abs(r[k] - float(ref[k])) < 1e-8
                    for k in ("seconds", "accuracy", "wait")
                )


def main():
    with ProcessPoolExecutor(6) as pool:
        for mode, methods in (("native", METHODS), ("hard", HARD)):
            jobs = list(product([mode], methods, RATES, SEEDS))
            rows = []
            for r in pool.map(run, jobs):
                rows.append(r)
                if len(rows) % 30 == 0:
                    print(mode, len(rows), flush=True)
            validate(rows, mode)
            write("curve_" + mode + ".csv", rows)
            print(mode, len(rows), "verified", flush=True)


if __name__ == "__main__":
    main()

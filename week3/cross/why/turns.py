"""Pair the same ConvFinQA turn draws, with and without sequential dependence."""

import csv
from contextlib import contextmanager
from dataclasses import dataclass
from concurrent.futures import ProcessPoolExecutor
from random import Random
from itertools import product
from week2.baseline.day3 import CASES
from week2.predict.engine import Session, Routed
from week3.router import forecast
from week3.lab.calibrate import OUT as LAB
from .replay import (
    Audit,
    BANK,
    workload,
    HORIZON,
    DEFAULT_MIX,
    MEASURED,
    SEEDS,
    summary,
    write,
    digest,
)

MODES = ("chain", "cold", "unpinned", "reference", "flat", "spread")
PREFIX = "frozen/"


@dataclass(frozen=True)
class Question:
    id: int
    case: str
    arrival: float
    turns: tuple
    uid: int


def reference_forecast(router, case, turn, signal):
    return forecast(router, case.removeprefix(PREFIX), turn, signal)


@contextmanager
def fixed_inputs():
    # Namespaced keys with zero history correction preserve the original
    # tokenizer count for each (report, turn, model), even on a follow-up.
    added = []
    try:
        for k, m in product(BANK, "HML"):
            key = PREFIX + k, m
            if key in CASES:
                raise ValueError("unexpected prior state")
            CASES[key] = [dict(x, reference=0) for x in CASES[k, m]]
            added.append(key)
        yield
    finally:
        for k in added:
            del CASES[k]


class Independent(Audit):
    def submit(self, t, replica, item):
        if isinstance(item, Routed):
            return super().submit(t, replica, item)
        # Keep original (task ID, turn) for token, format, retry and outcome RNG.
        j = len(item.turns) - 1
        rng = Random((self.seed << 32) + item.id)
        for _ in range(6 * j):
            rng.random()
        state = Session(item, rng, None, [True] * j, [])
        self.sessions[item.uid] = state
        first = self.decide(state, None)
        self.push(t + first.routing_s, None, first)

    def make_call(self, state, *args):
        c = super().make_call(state, *args)
        c.task = state.task.uid
        return c


def split(tasks, seed, scale):
    # Conditional on the count, ordered uniform times form a Poisson bridge.
    rng = Random(seed + 92613)
    pairs = [(t, j) for t in tasks for j in range(len(BANK[t.case]))]
    rng.shuffle(pairs)
    times = sorted(rng.random() * HORIZON * scale for _ in pairs)
    return [
        Question(t.id, PREFIX + t.case, times[u], tuple(BANK[t.case][: j + 1]), u)
        for u, (t, j) in enumerate(pairs)
    ]


def one(job):
    router, seed, policy, mode, rate = job
    base = workload(rate, seed, HORIZON, DEFAULT_MIX)
    size = sum(len(BANK[t.case]) for t in base)
    flat = mode in ("flat", "spread")
    scale = size / len(base) if mode == "spread" else 1
    clock = (Independent if flat else Audit)(router, seed, policy, mode)
    if flat:
        tasks = split(base, seed, scale)
    elif mode == "reference":
        tasks = [
            Question(t.id, PREFIX + t.case, t.arrival, tuple(BANK[t.case]), t.id)
            for t in base
        ]
    else:
        tasks = base
    if flat or mode == "reference":
        clock.forecaster = reference_forecast
    with fixed_inputs():
        clock.run([(t, [t]) for t in tasks])
    row = summary(
        clock, "ConvFinQA", router, seed, policy, mode, rate / 60, HORIZON * scale
    )
    row["dialogs"] = len(base)
    row["total_per_source"] = sum(
        clock.sessions[t.uid if flat else t.id].history[-1].end - t.arrival
        for t in tasks
    ) / len(base)
    assert abs(row["total_per_source"] * len(base) / size - row["seconds"]) < 1e-6
    assert row["steps"] == size
    flags = []
    for state in clock.sessions.values():
        for c in state.history:
            flags.append((state.task.id, c.turn, c.retry, c.visible))
            if mode in ("reference", "flat", "spread"):
                assert (
                    int(CASES[base[state.task.id].case, c.model][c.turn]["input"])
                    == c.prompt
                )
    row["draws"] = digest(repr(sorted(flags)))
    if mode not in ("chain", "cold_price"):
        assert row["cached"] == 0
    if flat:
        assert row["switches"] == 0
    return row


def verify(rows, rate):
    with (LAB / "paired.csv").open() as f:
        old = {
            (r["router"], int(r["seed"]), r["mode"]): r
            for r in csv.DictReader(f)
            if int(r["rate"]) == rate
        }
    for r in rows:
        ref = old[
            r["router"],
            r["seed"],
            "original" if r["policy"] == "expected" else "cluster",
        ]
        assert int(ref["calls"]) == r["calls"] and int(ref["steps"]) == r["steps"]
        if r["mode"] == "chain":
            assert abs(r["total_per_source"] - float(ref["seconds"])) < 1e-7
    for seed in SEEDS:
        assert len({x["draws"] for x in rows if x["seed"] == seed}) == 1


def main(rates=(450, 800, 900), workers=6):
    with ProcessPoolExecutor(workers) as pool:
        for rate in rates:
            modes = MODES if rate == 900 else ("chain", "cold", "flat", "spread")
            rows = []
            for r in pool.map(
                one, product(MEASURED, SEEDS, ("expected", "cluster"), modes, [rate])
            ):
                rows.append(r)
                if len(rows) % 40 == 0:
                    print(rate, len(rows), flush=True)
            verify(rows, rate)
            write("turns.csv" if rate == 900 else "turns_" + str(rate) + ".csv", rows)


if __name__ == "__main__":
    import sys

    main(tuple(map(int, sys.argv[1:])) if len(sys.argv) > 1 else (450, 800, 900))

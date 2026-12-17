"""Fit a queue forecast from completed, independently seeded simulation traces."""

import json
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product
from .calibrate import OUT
from .paired import SEEDS, config, options, simulate, workload, DEFAULT_MIX

ROUTERS = ("decider12", "luna", "joey", "routefm")
RATES = (800, 900)  # dialogues per minute
TRAIN = (401, 402)
MODEL = OUT / "queue_fit.json"


def band(model, count, limit):
    # Load includes waiting requests. Split the waiting line on powers of two.
    if count < limit:
        return model + ("/light" if 2 * count < limit else "/busy")
    return model + "/" + str(min(6, (count - limit + 1).bit_length() - 1))


class WaitMap:
    def __init__(self, coefficients):
        self.coefficients = coefficients

    def __call__(self, model, count, limit, raw):
        if not count:
            return 0.0
        cell = self.coefficients.get(band(model, count, limit))
        if cell is None:
            return raw
        return raw * cell["scale"] + cell["offset"]


def identity(model, count, limit, raw):
    return raw


def trace(router, rate, seed, alpha, predictor):
    tasks = workload(rate, seed, 180, DEFAULT_MIX)
    opt = replace(
        options(router, "calibrated"), external_weight=alpha, wait_predictor=predictor
    )
    metrics, _, calls = simulate(tasks, seed, opt, config(180), finish_all=True)
    assert metrics["complete"] == len(tasks)
    return tasks, metrics, calls


def collect(job):
    _, _, calls = trace(*job, identity)
    cells = defaultdict(lambda: [0, 0.0, 0.0])
    for c in calls:
        if c.retry:
            continue
        count, limit, raw, _ = c.wait_snapshot
        if not count:
            continue
        x = cells[band(c.model, count, limit)]
        x[0] += 1
        x[1] += raw
        x[2] += c.start - c.arrival
    return dict(cells)


def fit(groups):
    # Match mean wait in each cell. Shrink sparse cells toward the original
    # forecast with 50 pseudo-observations at the cell's mean raw wait.
    result = {}
    for k in sorted(set().union(*groups)):
        n, base, actual = map(sum, zip(*(g[k] for g in groups if k in g)))
        w = n / (n + 50)
        result[k] = dict(
            n=n,
            scale=1 + w * (actual / base - 1) if base else 1.0,
            offset=0.0 if base else w * actual / n,
        )
    return result


def main():
    if set(TRAIN) & set(SEEDS):
        raise ValueError("Training and evaluation streams overlap")
    jobs = list(product(ROUTERS, RATES, TRAIN, (0.0, 1.0)))
    with ProcessPoolExecutor(6) as pool:
        cells = fit(list(pool.map(collect, jobs)))
    MODEL.write_text(
        json.dumps(dict(seeds=TRAIN, runs=len(jobs), cells=cells), indent=2) + "\n"
    )
    print(len(jobs), "training runs,", len(cells), "cells")


if __name__ == "__main__":
    main()

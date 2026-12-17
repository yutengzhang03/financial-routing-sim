"""Separate length bias and the cost of sharing a changing decode batch."""

import json
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product
from week2.predict.engine import ACTIONS, service
from .queue_fit import ROUTERS, RATES, TRAIN as WAIT_TRAIN
from .queue_study import load_model as wait_model
from .paired import SEEDS, config, options, simulate, workload, DEFAULT_MIX
from .calibrate import OUT

TRAIN = (501, 502)
MODEL = OUT / "decode_fit.json"


def identity(action, batch, visible, thinking, seconds):
    return seconds


def trace(router, rate, seed, alpha, predictor):
    tasks = workload(rate, seed, 180, DEFAULT_MIX)
    opt = replace(
        options(router, "calibrated"),
        external_weight=alpha,
        wait_predictor=wait_model(),
        decode_predictor=predictor,
    )
    metrics, _, calls = simulate(tasks, seed, opt, config(180), finish_all=True)
    assert metrics["complete"] == len(tasks)
    return tasks, metrics, calls


def timing_key(i, batch):
    # One curve per model. One value per observed initial batch width.
    return f"{ACTIONS[i].model}/{batch}"


def length_key(router, i, thinking):
    action = ACTIONS[i]
    return f"{router}/{action.name}/{thinking//50}"


def collect(job):
    router = job[0]
    _, _, calls = trace(*job, identity)
    cells = defaultdict(lambda: [0, 0.0, 0.0])
    for c in calls:
        if c.retry:
            continue
        batch, visible, thinking, raw, _ = c.decode_snapshot
        # Actual length is used only in fitting and retrospective decomposition.
        static = service(c.action_id, c.prompt, c.output, batch)
        a = cells[timing_key(c.action_id, batch)]
        a[0] += 1
        a[1] += static
        a[2] += c.end - c.first
        if thinking:
            b = cells[length_key(router, c.action_id, thinking)]
            b[0] += 1
            b[1] += thinking
            b[2] += c.thinking
    return dict(cells)


def fit(groups):
    result = {}
    for k in sorted(set().union(*groups)):
        n, base, actual = map(sum, zip(*(g[k] for g in groups if k in g)))
        result[k] = [n, 1 + n / (n + 100) * (actual / base - 1) if base else 1.0]
    return result


class DecodeMap:
    def __init__(self, router, cells):
        self.router = router
        self.cells = cells

    def factors(self, i, batch, visible, thinking):
        timing = self.cells.get(timing_key(i, batch), (0, 1.0))[1]
        extra = 0.0
        if thinking:
            ratio = self.cells.get(length_key(self.router, i, thinking), (0, 1.0))[1]
            extra = thinking * (ratio - 1) / max(1, visible + thinking - 1)
        return timing, 1 + extra

    def __call__(self, i, batch, visible, thinking, raw):
        timing, length = self.factors(i, batch, visible, thinking)
        return raw * timing * length


def main():
    if set(TRAIN) & (set(SEEDS) | set(WAIT_TRAIN)):
        raise ValueError("overlapping streams")
    jobs = list(product(ROUTERS, RATES, TRAIN, (0.0, 1.0)))
    with ProcessPoolExecutor(6) as pool:
        cells = fit(list(pool.map(collect, jobs)))
    MODEL.write_text(
        json.dumps(dict(seeds=TRAIN, runs=len(jobs), cells=cells), indent=2) + "\n"
    )
    print(len(jobs), "runs", len(cells), "cells")


if __name__ == "__main__":
    main()

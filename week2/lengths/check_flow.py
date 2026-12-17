"""Sustained-load cross-check for selecting demonstration traffic."""

from concurrent.futures import ProcessPoolExecutor
from itertools import accumulate, product
from math import ceil
from pathlib import Path
from statistics import mean
from week2.baseline.day3 import csv_write
from week2.predict.engine import simulate, Options
from week2.switch.policy import stream, Config


def check(inputs):
    n, seed = inputs
    cfg = Config(horizon=900)
    samples = stream(n, seed, cfg.horizon)
    r, _, calls = simulate(samples, seed, Options(), cfg, finish_all=False)
    delta = [0] * (cfg.horizon + 1)
    for c in calls:
        delta[ceil(c.arrival)] += 1
        delta[ceil(c.start if c.start is not None else cfg.horizon)] -= 1
    q = list(accumulate(delta))[180 : cfg.horizon]
    mid = (len(q) - 1) / 2
    slope = (
        60
        * sum((i - mid) * v for i, v in enumerate(q))
        / sum((i - mid) ** 2 for i in range(len(q)))
    )
    return dict(
        users=n,
        seed=seed,
        seconds=cfg.horizon,
        warmup=180,
        average_queue=mean(q),
        slope_per_min=slope,
        first_4min=mean(q[:240]),
        last_4min=mean(q[-240:]),
        tasks=len(samples),
        finished=r["complete"],
    )


if __name__ == "__main__":
    with ProcessPoolExecutor(3) as pool:
        data = list(
            pool.map(check, product([300, 450, 525, 600, 750, 900], range(201, 206)))
        )
    csv_write(Path(__file__).with_name("loads.csv"), data)
    for n in sorted(set(a["users"] for a in data)):
        print(
            n,
            [
                round(mean(a[k] for a in data if a["users"] == n), 2)
                for k in ["average_queue", "slope_per_min", "first_4min", "last_4min"]
            ],
        )

"""Paired ability, allocation and whole-dialogue composition comparisons."""

from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path
from statistics import mean
from math import ceil
from itertools import accumulate

from week2.baseline.day3 import csv_write
from week2.studies.allocation.scan import slope
from week2.switch.policy import BANK, Config, stream
from week2.switch.engine import simulate as rule
from week2.predict.engine import simulate
from week2.switch.mix import CARDS, DEFAULT_MIX, workload

OUT = Path(__file__).resolve().parent / "results"
ORIGINAL = (36, 9, 3)
LAYOUTS = (ORIGINAL, (36, 10, 2), (36, 11, 1), (40, 7, 1), (40, 6, 2), (44, 3, 1))
MIXES = (DEFAULT_MIX, (60, 25, 15), (20, 30, 50))


def run(job):
    users, mode, seed, seconds, cards, mix, revised = job
    warm = 180 if seconds > 180 else 0
    cfg = Config(
        cards=cards,
        horizon=seconds,
        policy=mode if mode in ("H", "joint") else "joint",
        styles=True,
        revised=revised,
    )
    tasks = workload(users, seed, seconds, mix)
    if mode in ("joint", "H"):
        stats, hist, calls = rule(tasks, seed, cfg, trace=True, finish_all=True)
    else:
        stats, hist, calls = simulate(tasks, seed, cfg=cfg)
    assert stats["complete"] == len(tasks)
    first = [c for c in calls if not c.retry]
    easy = [c for c in first if BANK[tasks[c.task].case][c.turn]["difficulty"] == 0]
    q = [0] * (seconds + 1)
    occ = dict.fromkeys("HML", 0.0)
    wait = 0
    for c in calls:
        if c.arrival >= seconds:
            continue
        occ[c.model] += max(0, min(seconds, c.end) - max(warm, c.start))
        wait += max(0, min(seconds, c.start) - max(warm, c.arrival))
        q[ceil(c.arrival)] += 1
        q[min(seconds, ceil(c.start))] -= 1
    row = dict(
        users=users,
        cards="/".join(map(str, cards)),
        mix="/".join(map(str, mix)),
        revised=int(revised),
        mode=mode,
        seed=seed,
        seconds=seconds,
        warmup=warm,
        tasks=len(tasks),
        mean_s=stats["mean_s"],
        accuracy=stats["accuracy"],
        first=len(first),
        small=sum(c.model == "L" for c in first),
        easy=len(easy),
        easy_small=sum(c.model == "L" for c in easy),
        visible=mean(c.visible for c in first),
        easy_visible=mean(c.visible for c in easy),
        long_easy=sum(c.visible >= 384 for c in easy),
        queue=wait / (seconds - warm),
        drift=slope(list(accumulate(q))[warm:seconds]),
    )
    for m in "HML":
        row[m] = occ[m] / ((seconds - warm) * cfg.layout[m] * cfg.limit(m))
    if seconds > 180:
        stream.cache_clear()
    return row


def execute(name, jobs):
    with ProcessPoolExecutor(6) as pool:
        rows = list(pool.map(run, jobs))
    csv_write(OUT / (name + ".csv"), rows)
    print(name, len(rows), flush=True)


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    execute(
        "scale",
        product(
            (450, 600),
            ("predict",),
            range(101, 106),
            [180],
            LAYOUTS,
            [DEFAULT_MIX],
            [False, True],
        ),
    )
    execute(
        "composition",
        product([450], ["predict"], range(101, 106), [180], LAYOUTS, MIXES[1:], [True]),
    )
    execute(
        "sustained",
        product(
            [450, 600, 900],
            ["predict"],
            range(201, 206),
            [900],
            [CARDS, (40, 6, 2), (36, 11, 1), ORIGINAL],
            [DEFAULT_MIX],
            [True],
        ),
    )
    execute(
        "strategies",
        product(
            [300, 450, 600, 900],
            ["predict", "H", "joint"],
            range(101, 106),
            [180],
            [CARDS],
            [DEFAULT_MIX],
            [True],
        ),
    )

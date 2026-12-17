"""Exercise the user-conversation path on paired Poisson traffic."""

from concurrent.futures import ProcessPoolExecutor
from collections import Counter
import csv
from pathlib import Path
from itertools import product, accumulate
from math import ceil
from statistics import mean
from week2.switch.policy import Config, steps_for, stream
from week2.switch.mix import CARDS, DEFAULT_MIX
from week2.switch.conversation import MIX, RELIABILITY, incoming
from week2.predict.engine import simulate, Options
from week2.studies.allocation.scan import slope
from .verification import DEFAULT_TARGET, DEFAULT_PERCENT


def run(job):
    seed, synthetic, rate, T = job
    warm = 0 if T == 180 else 180
    tasks = incoming(800, seed, T, MIX if synthetic else DEFAULT_MIX, synthetic)
    cfg = Config(
        cards=CARDS,
        styles=True,
        revised=True,
        tuned=True,
        local=True,
        refined=True,
        synthetic=synthetic,
        regenerate=DEFAULT_PERCENT / 100,
        horizon=T,
    )
    opts = Options(target=DEFAULT_TARGET / 100, reliability=rate)
    _, hist, calls = simulate(tasks, seed, opts, cfg, finish_all=T == 180)
    rows = [steps_for(t) for t in tasks]
    turns = [s for row in rows for s in row]
    levels = Counter(s["difficulty"] for s in turns)
    motion = Counter(
        (b["difficulty"] > a["difficulty"]) - (b["difficulty"] < a["difficulty"])
        for row in rows
        for a, b in zip(row, row[1:])
    )
    first = [c for c in calls if not c.retry and c.arrival >= warm]
    conf = Counter((rows[c.task][c.turn]["difficulty"], c.observed) for c in first)
    done = [
        (t, a[-1])
        for t, a in hist
        if a and a[-1].end is not None and a[-1].next is None and a[-1].end >= warm
    ]
    q = [0] * (T + 1)
    occ = dict.fromkeys("HML", 0.0)
    for c in calls:
        if c.arrival >= T:
            continue
        start = min(T, c.start if c.start is not None else T)
        occ[c.model] += max(0, min(c.end or T, T) - max(warm, start))
        q[ceil(c.arrival)] += 1
        q[ceil(start)] -= 1
    queue = list(accumulate(q))[warm:T]
    out = dict(
        seed=seed,
        synthetic=int(synthetic),
        reliability=rate,
        seconds=T,
        tasks=len(tasks),
        steps=len(turns),
        avg_turns=len(turns) / len(tasks),
        one=sum(len(r) == 1 for r in rows),
        easy=levels[0],
        medium=levels[1],
        hard=levels[2],
        up=motion[1],
        same=motion[0],
        down=motion[-1],
        completed=len(done),
        accuracy=mean(c.correct for _, c in done),
        latency=mean(c.end - t.arrival for t, c in done),
        avg_queue=mean(queue),
        drift=slope(queue),
    )
    for x in range(3):
        for y in range(3):
            out[f"true{x}_signal{y}"] = conf[x, y]
    for m in "HML":
        out[m] = occ[m] / (T - warm) / cfg.layout[m] / cfg.limit(m)
        out["share" + m] = mean(c.model == m for c in first)
    stream.cache_clear()
    return out


if __name__ == "__main__":
    jobs = [
        (seed, s, r, 180)
        for seed, s, r in product(range(501, 506), [False, True], [0.8, RELIABILITY])
    ]
    jobs += [(s, True, RELIABILITY, 900) for s in range(501, 506)]
    target = Path(__file__).with_name("results") / "dialogues.csv"
    with target.open("w", newline="") as f, ProcessPoolExecutor(5) as pool:
        for i, row in enumerate(pool.map(run, jobs)):
            if not i:
                writer = csv.DictWriter(f, fieldnames=row)
                writer.writeheader()
            writer.writerow(row)
            f.flush()

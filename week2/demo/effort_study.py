"""Matched 800-user runs: python3 -m week2.demo.effort_study."""

import csv
from itertools import accumulate, product
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from math import ceil
from statistics import mean
from week2.switch.policy import Config, stream
from week2.switch.mix import CARDS
from week2.switch.conversation import incoming, MIX, RELIABILITY
from week2.predict.engine import simulate, Options
from week2.studies.allocation.scan import slope
from .verification import DEFAULT_TARGET, DEFAULT_PERCENT

OUT = Path(__file__).with_name("results")


def measure(job):
    users, seed, optimized, T, w = job
    cfg = Config(
        cards=CARDS,
        styles=True,
        revised=True,
        refined=True,
        tuned=True,
        local=True,
        synthetic=True,
        extended=True,
        optimized=optimized,
        horizon=T,
        regenerate=DEFAULT_PERCENT / 100,
    )
    tasks = incoming(users, seed, T, MIX, True)
    _, hist, calls = simulate(
        tasks,
        seed,
        Options(target=DEFAULT_TARGET / 100, reliability=RELIABILITY),
        cfg,
        finish_all=False,
    )
    span = T - w
    q = [0] * (T + 1)
    out = dict(users=users, seed=seed, optimized=int(optimized), duration=T, warmup=w)
    for m in "HML":
        seconds = purple = wait = 0.0
        n = hi = 0
        for c in calls:
            if c.model != m or c.arrival >= T:
                continue
            start = T if c.start is None else c.start
            end = T if c.end is None else c.end
            dt = max(0, min(end, T) - max(start, w))
            seconds += dt
            if c.high and not c.retry:
                purple += dt
            if not c.retry and c.arrival >= w:
                n += 1
                hi += int(c.high)
            wait += max(0, min(T, start) - max(w, c.arrival))
            q[ceil(c.arrival)] += 1
            q[min(T, ceil(start))] -= 1
        out[m] = seconds / span / (cfg.limit(m) * cfg.layout[m])
        out["purple" + m] = purple / span
        out["high" + m] = hi
        out["first" + m] = n
        out["queue" + m] = wait / span
    done = [c for c in calls if c.end and w <= c.end < T and c.next is None]
    points = list(accumulate(q))
    out.update(
        drift=slope(points[w:T]),
        throughput=len(done) / span,
        latency=mean(c.end - tasks[c.task].arrival for c in done),
        accuracy=mean(c.correct for c in done),
        completed_ratio=len(done) / sum(t.arrival >= w for t in tasks),
    )
    for t in range(60, T + 1, 60):
        recent = [c for c in calls if c.end and t - 60 < c.end <= t and c.next is None]
        full = [c for c in calls if c.end and c.end <= t and c.next is None]
        out["last" + str(t)] = (
            mean(c.end - tasks[c.task].arrival for c in recent) if recent else None
        )
        out["cum" + str(t)] = mean(c.end - tasks[c.task].arrival for c in full)
        out["wait" + str(t)] = (
            mean(sum(x.start - x.arrival for x in hist[c.task][1]) for c in recent)
            if recent
            else None
        )
        out["q" + str(t)] = mean(points[t - 60 : t])
    stream.cache_clear()
    return out


def main():
    with ProcessPoolExecutor(5) as pool:
        for name, T, w, seeds in [
            ("effort", 900, 300, range(821, 826)),
            ("steady", 3600, 600, range(831, 834)),
        ]:
            jobs = product(
                [800, 450] if T == 900 else [800], seeds, [False, True], [T], [w]
            )
            with (OUT / (name + ".csv")).open("w", newline="") as f:
                for i, row in enumerate(pool.map(measure, jobs)):
                    if not i:
                        writer = csv.DictWriter(f, fieldnames=row)
                        writer.writeheader()
                    writer.writerow(row)
                    f.flush()
            print(name, i + 1, flush=True)


if __name__ == "__main__":
    main()

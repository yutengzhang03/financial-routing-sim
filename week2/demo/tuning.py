"""Matched comparisons. No API calls. Run python3 -m week2.demo.tuning."""

import csv
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path
from statistics import mean
from week2.switch.mix import CARDS, DEFAULT_MIX, workload
from week2.switch.policy import Config, stream
from week2.predict.engine import Options, simulate
from week2.switch.pressure import pressure
from week2.studies.allocation.scan import slope
from itertools import accumulate
from math import ceil
from week2.demo.verification import DEFAULT_PERCENT

OUT = Path(__file__).parent / "results"


def run(job):
    mode, n, seed, tuned, local, target, *extra = job
    refined=extra[0] if extra else False
    duration = 180 if mode == "paired" else 900
    warm = 0 if mode == "paired" else 180
    cfg = Config(
        cards=CARDS,
        horizon=duration,
        revised=True,
        styles=True,
        regenerate=DEFAULT_PERCENT / 100,
        local=local,
        tuned=tuned,
        refined=refined,
    )
    opt = Options(target=target / 100)
    if mode == "fixed":
        hist, calls = pressure(cfg, n, seed, DEFAULT_MIX, opt)
        fallback = None
    else:
        tasks = workload(n, seed, duration, DEFAULT_MIX)
        stats, hist, calls = simulate(
            tasks, seed, opt, cfg, finish_all=mode == "paired"
        )
        fallback = stats["fallback"]
        if duration > 180:
            stream.cache_clear()
    first = [c for c in calls if not c.retry and c.arrival >= warm]
    done = [
        (t, cs[-1])
        for t, cs in hist
        if cs and cs[-1].next is None and cs[-1].end is not None and cs[-1].end >= warm
    ]
    if mode == "paired":
        assert len(done) == len(hist)
    occupied = dict.fromkeys("HML", 0.0)
    wait = 0.0
    events = [0] * (duration + 1)
    for c in calls:
        if c.arrival >= duration:
            continue
        start = c.start if c.start is not None else duration
        end = c.end if c.end is not None else duration
        occupied[c.model] += max(0, min(end, duration) - max(warm, start))
        wait += max(0, min(start, duration) - max(warm, c.arrival))
        events[ceil(c.arrival)] += 1
        events[min(duration, ceil(start))] -= 1
    span = duration - warm
    row = dict(
        mode=mode,
        users=n,
        seed=seed,
        tuned=int(tuned),
        local=int(local),
        threshold=target,
        tasks=len(hist),
        done=len(done),
        accuracy=mean(c.correct for _, c in done),
        latency=mean(c.end - t.arrival for t, c in done),
        fallback=fallback,
        queue=wait / span,
        slope=slope(list(accumulate(events))[warm:duration]),
        throughput=len(done) / span if mode != "paired" else None,
    )
    for m in "HML":
        row[m] = occupied[m] / (span * cfg.layout[m] * cfg.limit(m))
        row["share" + m] = mean(c.model == m for c in first)
    if extra:
        row["refined"]=int(refined)
        for model in "HML":
            row["first_"+model]=sum(c.model==model for c in first)
        row["per_second"]=len(first)/span if mode!="paired" else None
    return row


def jobs():
    for mode, n in [("paired", 450), ("fixed", 800), ("open", 450)]:
        for seed in range(201, 206):
            for a, b, c in product([False, True], [False, True], [94, 95]):
                if mode == "open" and (a, b, c) not in [
                    (False, False, 95),
                    (True, True, 94),
                ]:
                    continue
                yield mode, n, seed, a, b, c


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    with ProcessPoolExecutor(5) as pool, (OUT / "tuning.csv").open(
        "w", newline=""
    ) as f:
        for i, row in enumerate(pool.map(run, jobs())):
            if not i:
                writer = csv.DictWriter(f, fieldnames=row)
                writer.writeheader()
            writer.writerow(row)
            f.flush()

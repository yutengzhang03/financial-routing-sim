"""Sensitivity only: isolate the M queue, freeze arrivals and reuse lengths.

TP2 speedups are scenarios, not measurements. Keep the configured M pool of nine physical
cards and the same max sequences per replica. All policies, including the TP1
control, redispatch each call to the least loaded replica without affinity.
"""

from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path
from statistics import mean
from unittest.mock import patch
from itertools import product
import csv

from week2.switch.engine import Clock, decode_time
from week2.switch.policy import Config, stream
from week2.predict.engine import simulate


def isolate(trace, cfg, width, factor):
    clock = Clock(cfg, 64, True)
    clock.pools["M"] = clock.pools["M"][: cfg.cards[1] // width]
    for r in clock.pools["M"]:
        r.profile = dict(
            r.profile,
            prefill_tokens_per_second=r.profile["prefill_tokens_per_second"] * factor,
        )
    work = []
    for c in trace:
        job = replace(
            c,
            next=None,
            start=None,
            end=None,
            first=None,
            generated=0,
            processed=c.cached,
            replica=-1,
        )
        clock.push(job.arrival, None, job)
        work.append(job)

    def scaled(m, b, ctx):
        return decode_time(m, b, ctx) / factor

    with patch("week2.switch.engine.decode_time", scaled):
        clock.run([])
    assert len(clock.released) == len(work)
    return mean(c.end - c.arrival for c in work), mean(
        c.start - c.arrival for c in work
    )


def replay(job):
    n, seed = job
    cfg = Config()
    _, _, calls = simulate(stream(n, seed), seed, cfg=cfg, finish_all=False)
    middle = [c for c in calls if c.model == "M"]
    rows = []
    for width, speed in ((1, 1), (2, 1), (2, 1.25), (2, 1.5), (2, 1.75), (2, 2)):
        seconds, wait = isolate(middle, cfg, width, speed)
        rows.append(
            dict(
                users=n,
                seed=seed,
                tp=width,
                replicas=cfg.cards[1] // width,
                idle_gpus=cfg.cards[1] % width,
                assumed_speedup=speed,
                calls=len(middle),
                mean_call_s=seconds,
                mean_wait_s=wait,
            )
        )
    return rows


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as ex:
        rows = [
            r
            for result in ex.map(replay, product((450, 900, 1500), range(101, 106)))
            for r in result
        ]
    with Path(__file__).with_suffix(".csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
    for key in sorted(set((r["users"], r["tp"], r["assumed_speedup"]) for r in rows)):
        g = [r for r in rows if (r["users"], r["tp"], r["assumed_speedup"]) == key]
        print(
            key,
            *(round(mean(r[k] for r in g), 4) for k in ("mean_call_s", "mean_wait_s"))
        )

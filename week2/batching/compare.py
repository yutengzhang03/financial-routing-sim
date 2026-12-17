"""Observe actual batches on the common W2 traffic. No changes to routing or clocks."""

import csv
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from pathlib import Path
from statistics import mean
from unittest.mock import patch

from week2.batching import DEFAULT_CAPS
from week2.predict.engine import simulate
from week2.switch.engine import Clock
from week2.switch.policy import Config, stream

OUT = Path(__file__).parent / "comparison.csv"
VARIANTS = {"uniform": (16, 16, 16), "M16": (24, 16, 48), "tiered": DEFAULT_CAPS}
USERS = (300, 450, 900, 1500)
SEEDS = range(101, 106)


def stats(hist):
    # Weighted by time in decode-containing iterations, within the live arrival window.
    seconds = sum(hist.values())
    if not seconds:
        return 0, 0, 0
    avg = sum(n * dt for n, dt in hist.items()) / seconds
    running = 0
    for n, dt in sorted(hist.items()):
        running += dt
        if running >= 0.95 * seconds:
            return avg, n, max(hist)


def measure(job):
    name, n, seed = job
    cfg = Config(concurrency=VARIANTS[name])
    hist = {m: Counter() for m in "HML"}
    original = Clock.finish

    def observed(clock, r, t, cut=False):
        batch = len(r.phase["decode"])
        dt = min(t, cfg.horizon) - r.phase["start"]
        if batch and dt > 0:
            hist[r.model][batch] += dt
        return original(clock, r, t, cut)

    with patch.object(Clock, "finish", observed):
        result, _, calls = simulate(stream(n, seed, cfg.horizon), seed, cfg=cfg)
    row = dict(
        variant=name,
        users=n,
        seed=seed,
        mean_s=result["mean_s"],
        accuracy=result["accuracy"],
    )
    for m, counts in hist.items():
        avg, p95, peak = stats(counts)
        cap = cfg.limit(m)
        assert peak <= cap
        row.update(
            {
                m + "_cap": cap,
                m + "_avg": avg,
                m + "_p95": p95,
                m + "_peak": peak,
                m + "_full": counts[cap] / sum(counts.values()) if counts else 0,
                m
                + "_queue": sum(
                    max(0, min(c.start, cfg.horizon) - c.arrival)
                    for c in calls
                    if c.model == m
                )
                / cfg.horizon,
            }
        )
    return row


if __name__ == "__main__":
    with ProcessPoolExecutor(3) as pool:
        rows = list(pool.map(measure, product(VARIANTS, USERS, SEEDS)))
    with OUT.open("w", newline="") as f:
        out = csv.DictWriter(f, fieldnames=rows[0])
        out.writeheader()
        out.writerows(rows)
    for n, variant in product(USERS, VARIANTS):
        group = [r for r in rows if r["users"] == n and r["variant"] == variant]
        print(
            n,
            variant,
            " ".join(
                f"{k}={mean(r[k] for r in group):.3f}"
                for k in [
                    "mean_s",
                    "accuracy",
                    "H_avg",
                    "M_avg",
                    "L_avg",
                    "M_p95",
                    "M_queue",
                    "M_full",
                ]
            ),
            max(r["M_peak"] for r in group),
        )

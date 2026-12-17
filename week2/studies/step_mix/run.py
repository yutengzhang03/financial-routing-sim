"""Open-loop, four-step synthetic task study. Run as python3 -m week2.studies.step_mix.run."""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import accumulate, product
from math import ceil
from pathlib import Path
from random import Random
from unittest.mock import patch
from statistics import mean
import argparse, csv
from week2.switch.policy import BANK, stream
from week2.switch.mix import CARDS, validate
from week2.predict import engine
from week2.studies.answer_mix import near

ROOT = Path(__file__).resolve().parent / "results"
TEMPLATES = [k for k, v in BANK.items() if len(v) == 4]
SIGNALS = [
    tuple(t["signal"] for s in BANK.values() for t in s if t["difficulty"] == i)
    for i in range(3)
]
assert len(TEMPLATES) == 30 and CARDS == (36, 10, 2)


class Template(str):
    """Reuse context, prefill and prefix metadata for this actual four-turn template."""


class Steps:
    def __getitem__(self, key):
        return key.steps if isinstance(key, Template) else BANK[key]


def synthetic(users, seed, horizon, mix, edges="fixed"):
    mix = validate(mix)
    base = stream(users, seed, horizon)
    rng = Random(seed + 711000)
    order = Random(seed + 712000)
    signals = Random(seed + 713000)
    pool = []
    result = []
    for t in base:
        k = Template(rng.choice(TEMPLATES))
        if not pool:
            pool = list(range(100))
            order.shuffle(pool)
        k.steps = []
        for j, step in enumerate(BANK[k]):
            x = pool.pop()
            d = 0 if x < mix[0] else (1 if x < mix[0] + mix[1] else 2)
            options = SIGNALS[d]
            label = options[int(signals.random() * len(options))]
            parents = step["parents"]
            if edges == "chain":
                parents = [j - 1] if j else []
            if edges == "lookup" and not d:
                parents = []
            k.steps.append(dict(signal=label, difficulty=d, parents=parents))
        result.append(replace(t, case=k))
    return result


def evaluate(job):
    users, mix, seed, T, w, *other = job
    edges = other[0] if other else "fixed"
    ts = synthetic(users, seed, T, mix, edges)
    if not any(t.arrival >= w for t in ts):
        raise ValueError(
            "No new tasks in the observation window. Increase the rate or duration."
        )
    meta = {}

    def simulate(*a, **kw):
        stats, hist, calls = engine.simulate(*a, **kw)
        first = [c for c in calls if not c.retry and w <= c.arrival < T]
        for m in "HML":
            meta["first_" + m] = (
                sum(c.model == m for c in first) / len(first) if first else 0.0
            )
        meta["first_calls"] = len(first)
        meta["retry_calls"] = sum(c.retry and w <= c.arrival < T for c in calls)
        return stats, hist, calls

    # Only the offline worker sees this adapter. Reuse the production simulator's
    # event handling and original open-loop metric definitions.
    with patch.object(near, "workload", lambda *a: ts), patch.object(
        engine, "BANK", Steps()
    ), patch.object(near, "simulate", simulate):
        row = near.observe((CARDS, users, seed, T, w, mix, True, False))
    actual = Counter(step["difficulty"] for t in ts for step in t.case.steps)
    assert sum(actual.values()) == len(ts) * 4
    return dict(
        **row,
        structure=edges,
        tasks=len(ts),
        easy=actual[0],
        middle=actual[1],
        hard=actual[2],
        **meta,
    )


def hourly(job):
    old = engine.simulate
    q = [0] * (job[3] + 1)

    def recording(*args, **kwargs):
        stats, hist, calls = old(*args, **kwargs)
        for c in calls:
            a = ceil(c.arrival)
            b = ceil(c.start) if c.start is not None else job[3]
            if a < job[3]:
                q[a] += 1
                q[min(b, job[3])] -= 1
        return stats, hist, calls

    with patch.object(engine, "simulate", recording):
        row = evaluate(job)
    trace = list(accumulate(q))[:-1]
    for k in range(0, len(trace), 60):
        row["min" + str(k // 60 + 1)] = round(mean(trace[k : k + 60]), 3)
    return row


def jobs(stage):
    if stage == "grid":
        mixes = [
            (35, 35, 30),
            (50, 30, 20),
            (65, 20, 15),
            (70, 20, 10),
            (75, 15, 10),
            (85, 10, 5),
        ] + [
            (e, m, 100 - e - m)
            for e in range(0, 101, 20)
            for m in range(0, 101 - e, 20)
        ]
        return product([800, 700, 900], mixes, [621], [420], [150])
    if stage == "ramp":
        paths = [
            ((100, 0, 0), 1850),
            ((90, 10, 0), 1600),
            ((85, 10, 5), 1360),
            ((80, 15, 5), 1300),
            ((70, 20, 10), 1160),
            ((65, 20, 15), 1030),
            ((60, 30, 10), 1100),
            ((50, 30, 20), 920),
        ]
        return [
            (u + delta, m, 631, 480, 180)
            for delta in (0, 100, -100, 200)
            for m, u in paths
        ]
    if stage == "fine":
        # All three groups remain represented. Vary the share of compound operations
        # locally around the region where offered work approaches throughput.
        intervals = [
            (825, 45, 18),
            (825, 55, 22),
            (825, 65, 26),
            (825, 35, 14),
            (900, 60, 18),
            (900, 70, 22),
            (1000, 65, 13),
            (1100, 75, 11),
            (1200, 80, 6),
            (1300, 85, 4),
            (750, 50, 29),
            (700, 40, 32),
        ]
        return [
            (u, (e, 100 - e - h - d, h + d), 642, 660, 240)
            for d in (0, 2, 4, 6)
            for u, e, h in intervals
        ]
    if stage == "paired":
        points = [
            (825, (45, 37, 18)),
            (825, (45, 35, 20)),
            (825, (45, 33, 22)),
            (825, (45, 31, 24)),
            (825, (35, 35, 30)),
            (825, (60, 15, 25)),
            (900, (60, 22, 18)),
            (900, (60, 20, 20)),
            (1000, (65, 22, 13)),
            (1100, (75, 14, 11)),
        ]
        return [(u, m, s, 1200, 300) for s, (u, m) in product(range(651, 656), points)]
    if stage == "border":
        points = [
            (825, (45, 30, 25)),
            (825, (45, 32, 23)),
            (825, (40, 38, 22)),
            (825, (50, 24, 26)),
            (1100, (74, 15, 11)),
            (850, (45, 33, 22)),
        ]
        return [(u, m, s, 1200, 300) for s, (u, m) in product(range(651, 656), points)]
    if stage == "validation":
        pts = [
            (825, (45, 35, 20)),
            (825, (45, 33, 22)),
            (825, (45, 31, 24)),
            (900, (60, 20, 20)),
            (1000, (65, 22, 13)),
            (1100, (75, 14, 11)),
        ]
        return [(n, m, s, 1800, 600) for s, (n, m) in product([731, 732, 733], pts)]
    if stage == "hour_zoom":
        pts = [(825, (44, 33, 23)), (825, (47, 29, 24)), (825, (43, 34, 23))]
        return [(n, m, s, 3600, 600) for s, (n, m) in product(range(811, 814), pts)]
    if stage == "hour_edge":
        pts = [(825, (45, 30, 25)), (825, (40, 38, 22)), (1100, (74, 15, 11))]
        return [(n, m, s, 3600, 600) for s, (n, m) in product(range(811, 814), pts)]
    if stage == "hour":
        pts = [
            (825, (45, 31, 24)),
            (825, (45, 32, 23)),
            (825, (45, 33, 22)),
            (1100, (75, 14, 11)),
        ]
        jobs = [(n, m, s, 3600, 600) for s, (n, m) in product(range(811, 814), pts)]
        return jobs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stage",
        choices=[
            "grid",
            "ramp",
            "fine",
            "paired",
            "border",
            "validation",
            "hour",
            "hour_edge",
            "hour_zoom",
            "custom",
        ],
        default="custom",
    )
    parser.add_argument("--users", type=int, default=825)
    parser.add_argument(
        "--mix",
        type=int,
        nargs=3,
        default=[45, 33, 22],
        metavar=("EASY", "MIDDLE", "HARD"),
    )
    parser.add_argument("--duration", type=int, default=1200)
    parser.add_argument("--warmup", type=int, default=300)
    parser.add_argument(
        "--seeds", type=int, nargs="+", default=[651, 652, 653, 654, 655]
    )
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if (
        args.users < 1
        or args.warmup < 0
        or args.duration - args.warmup < 60
        or min(args.seeds) < 0
    ):
        parser.error(
            "Use positive users, nonnegative seeds and warmup, and at least 60 seconds of observation."
        )
    if args.stage == "custom":
        batch = [
            (args.users, validate(args.mix), s, args.duration, args.warmup)
            for s in args.seeds
        ]
    else:
        batch = list(jobs(args.stage))
    name = args.out or ROOT / (args.stage + ".csv")
    name.parent.mkdir(exist_ok=True, parents=True)
    worker = hourly if args.stage.startswith("hour") else evaluate
    # Engine adapters are scoped to isolated worker processes, never the demo server.
    with ProcessPoolExecutor(args.workers) as pool, name.open("w", newline="") as f:
        for i, row in enumerate(pool.map(worker, batch)):
            if not i:
                writer = csv.DictWriter(f, fieldnames=row)
                writer.writeheader()
            writer.writerow(row)
            f.flush()
            print(
                f"{i+1}/{len(batch)}",
                row["users"],
                row["mix"],
                row["seed"],
                *[f"{row[k]:.1%}" for k in "HML"],
                f"drift={row['drift']:+.2f}",
                flush=True,
            )


if __name__ == "__main__":
    main()

"""Paired static capacity search using the W2 policies, never W3 pressure weighting."""

import argparse
import csv
import json
import math
import sys
from concurrent.futures import ProcessPoolExecutor
from itertools import accumulate
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parent
if (ROOT.parents[1] / "predict").exists():
    sys.path.insert(0, str(ROOT.parents[2]))
from week2.switch.policy import Config, stream
from week2.switch.engine import simulate as simulate_rule
from week2.predict.engine import Options, simulate as predict
from week2.batching import DEFAULT_CAPS

assert DEFAULT_CAPS == (24, 32, 48)
LAYOUTS = [(h, 48 - h - l, l) for h in range(44, 0, -4) for l in range(1, 48 - h)]


def slope(q):
    mid = (len(q) - 1) / 2
    return (
        60
        * sum((i - mid) * v for i, v in enumerate(q))
        / sum((i - mid) ** 2 for i in range(len(q)))
    )


def pct(vals, p):
    return sorted(vals)[math.ceil(p * len(vals)) - 1]


def test(job):
    cards, policy, users, seed, T, w, drain = job
    cfg = Config(cards=tuple(cards), horizon=T, policy="joint")
    tasks = stream(users, seed, T)
    if policy == "joint":
        _, hist, calls = simulate_rule(tasks, seed, cfg, trace=True, finish_all=drain)
    else:
        assert policy == "predict" or policy.startswith("p_")
        target = 0.95 if policy == "predict" else float(policy[2:]) / 100
        _, hist, calls = predict(
            tasks, seed, Options(target=target), cfg, finish_all=drain
        )
    if T > 180:
        stream.cache_clear()
    qevents = [0] * (T + 1)
    pevents = [0] * (T + 1)
    occupied = dict.fromkeys("HML", 0.0)
    waiting = occupied.copy()
    hits = occupied.copy()
    for c in calls:
        if c.arrival >= T:
            continue
        start = c.start if c.start is not None else T
        end = c.end if c.end is not None else T
        occupied[c.model] += max(0, min(end, T) - max(w, start))
        waiting[c.model] += max(0, min(start, T) - max(w, c.arrival))
        hits[c.model] += int(c.arrival >= w)
        qevents[math.ceil(c.arrival)] += 1
        qevents[min(math.ceil(start), T)] -= 1
    inbound = outbound = 0
    latency = []
    correct = 0
    for task, cs in hist:
        end = (
            cs[-1].end
            if cs and cs[-1].next is None and cs[-1].end is not None
            else math.inf
        )
        pevents[math.ceil(task.arrival)] += 1
        if end < T:
            pevents[math.ceil(end)] -= 1
        outbound += int(w <= end < T)
        if task.arrival >= w:
            inbound += 1
            if drain:
                assert math.isfinite(end)
                latency.append(end - task.arrival)
                correct += cs[-1].correct
    q = list(accumulate(qevents))[w:T]
    p = list(accumulate(pevents))[w:T]
    length = T - w
    data = dict(
        cards="/".join(map(str, cards)),
        policy=policy,
        users=users,
        seed=seed,
        duration=T,
        warmup=w,
        incoming=inbound / length,
        finished=outbound / length,
        queue=sum(waiting.values()) / length,
        q95=pct(q, 0.95),
        qmax=max(q),
        qfirst=mean(q[: length // 3]),
        qlast=mean(q[-(length // 3) :]),
        drift=slope(q),
        pending=slope(p),
        t=mean(latency) if drain else None,
        acc=correct / inbound if drain else None,
    )
    for m in "HML":
        data[m] = occupied[m] / length / (cfg.layout[m] * cfg.limit(m))
        data["wait" + m] = waiting[m] / length
        data["share" + m] = hits[m] / sum(hits.values())
    data["gap"] = max(data[m] for m in "HML") - min(data[m] for m in "HML")
    data["blocks"] = " ".join(
        "%.3f" % mean(q[i : i + 60]) for i in range(0, length, 60)
    )
    return data


def jobs(name):
    if name == "screen":
        for u in [450, 900, 300, 600]:
            for pol in ("predict", "joint"):
                for c in LAYOUTS:
                    yield c, pol, u, 101, 180, 60, False
    else:
        for group in json.loads((ROOT / (name + ".json")).read_text()):
            for u in group["users"]:
                for l in group["cards"]:
                    for seed in group["seeds"]:
                        yield list(map(int, l.split("/"))), group[
                            "policy"
                        ], u, seed, group["duration"], group["warmup"], True


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("--workers", type=int, default=5)
    args = parser.parse_args()
    with ProcessPoolExecutor(args.workers) as ex, (
        ROOT / "results" / (args.name + ".csv")
    ).open("w", newline="") as f:
        for i, r in enumerate(ex.map(test, jobs(args.name))):
            if not i:
                out = csv.DictWriter(f, fieldnames=r)
                out.writeheader()
            out.writerow(r)
            if i % 10 == 0:
                f.flush()
            if (i + 1) % 100 == 0:
                print(i + 1, flush=True)

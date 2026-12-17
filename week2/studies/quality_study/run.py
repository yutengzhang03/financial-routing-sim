"""Isolated sensitivity runs. Patch the prediction and execution matrices together."""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import csv, json, math, sys, os
from itertools import accumulate
from dataclasses import replace
from statistics import mean
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
if (ROOT.parents[1] / "predict").exists():
    sys.path.insert(0, str(ROOT.parents[2]))
from week2.predict import solver, engine
from week2.switch.policy import Config, stream, BANK
from week2.studies.allocation.scan import slope, pct

BASE = {a.name: tuple(round(x * 100, 3) for x in a.success) for a in solver.ACTIONS}


def validate(matrix):
    assert set(BASE) == set(matrix)
    for k, v in matrix.items():
        assert len(v) == 3 and 100 >= v[0] >= v[1] >= v[2] >= 0, (k, v)
    for lane in [
        ("L/off", "L/on_short", "L/on_long"),
        ("M/off", "M/low", "M/high", "M/xhigh"),
        ("H/off", "H/high", "H/max"),
    ]:
        for i, j in zip(lane, lane[1:]):
            assert all(x <= y for x, y in zip(matrix[i], matrix[j])), (
                i,
                j,
                matrix[i],
                matrix[j],
            )


def evaluate(job):
    name, delta, users, seed, seconds, warm, full, kwargs = job
    matrix = {**BASE, **delta}
    validate(matrix)
    actions = tuple(
        replace(a, success=tuple(x / 100 for x in matrix[a.name]))
        for a in solver.ACTIONS
    )
    kwargs = dict(kwargs)
    if "concurrency" in kwargs:
        kwargs["concurrency"] = tuple(kwargs["concurrency"])
    blind = kwargs.pop("score_only", False)
    cfg = Config(horizon=seconds, cards=(36, 9, 3), **kwargs)
    assert cfg.layout == dict(H=9, M=9, L=3)
    if "concurrency" not in kwargs:
        assert cfg.concurrency == (24, 32, 48)
    tasks = stream(users, seed, seconds)
    solver.choices.cache_clear()
    with patch.object(solver, "ACTIONS", actions), patch.object(
        engine, "ACTIONS", engine.ACTIONS if blind else actions
    ):
        metrics, hist, calls = engine.simulate(
            tasks, seed, engine.Options(target=0.95), cfg, finish_all=full
        )
    solver.choices.cache_clear()
    if seconds > 300:
        stream.cache_clear()
    qevent = [0] * (seconds + 1)
    pending = [0] * (seconds + 1)
    occ = Counter()
    wait = Counter()
    counts = Counter()
    busy = Counter()
    ends = {}
    act = Counter()
    tokens = Counter()
    steps = Counter()
    for c in calls:
        if c.arrival >= seconds:
            continue
        m = c.model
        s = seconds if c.start is None else min(seconds, c.start)
        e = seconds if c.end is None else min(seconds, c.end)
        if e > warm and e > s:
            occ[m] += e - max(warm, s)
            key = (m, c.replica)
            assert s >= ends.get(("start", key), 0)
            ends[("start", key)] = s
            last = ends.get(key, warm)
            busy[m] += max(0, e - max(last, s))
            ends[key] = max(e, last)
        wait[m] += max(0, s - max(warm, c.arrival))
        qevent[math.ceil(c.arrival)] += 1
        qevent[math.ceil(s)] -= 1
        if c.arrival >= warm:
            counts[m] += 1
            counts["retry"] += int(c.retry)
            act[actions[c.action_id].name] += 1
            tokens[m] += c.thinking
            if not c.retry:
                steps[(m, BANK[tasks[c.task].case][c.turn]["difficulty"])] += 1
    incoming = done = correct = 0
    time = []
    for task, cs in hist:
        end = (
            cs[-1].end
            if cs and cs[-1].next is None and cs[-1].end is not None
            else math.inf
        )
        pending[math.ceil(task.arrival)] += 1
        if end < seconds:
            pending[math.ceil(end)] -= 1
        done += int(warm <= end < seconds)
        if task.arrival >= warm:
            incoming += 1
            if full:
                assert math.isfinite(end)
                time.append(end - task.arrival)
                correct += cs[-1].correct
    N = seconds - warm
    q = list(accumulate(qevent))[warm:seconds]
    p = list(accumulate(pending))[warm:seconds]
    r = dict(
        name=name,
        users=users,
        seed=seed,
        duration=seconds,
        warm=warm,
        full=int(full),
        rate=incoming / N,
        finished=done / N,
        avgq=sum(wait.values()) / N,
        p95q=pct(q, 0.95),
        maxq=max(q),
        first=mean(q[: N // 3]),
        last=mean(q[-(N // 3) :]),
        slope=slope(q),
        pending=slope(p),
        acc=correct / incoming if full else None,
        latency=mean(time) if full else None,
        fallback=metrics["fallback"],
        retries=counts["retry"] / incoming,
    )
    for m in "HML":
        r[m] = occ[m] / N / cfg.layout[m] / cfg.limit(m)
        r["busy" + m] = busy[m] / N / cfg.layout[m]
        r["share" + m] = counts[m] / sum(act.values())
        r["wait" + m] = wait[m] / N
        r["think" + m] = tokens[m] / max(counts[m], 1)
        for diff in range(3):
            r[m + str(diff)] = steps[(m, diff)]
    for a in actions:
        r[a.name] = act[a.name]
    r["range"] = max(r[m] for m in "HML") - min(r[m] for m in "HML")
    r["floor"] = min(r[m] for m in "HML")
    r["qseries"] = " ".join("%.2f" % mean(q[i : i + 60]) for i in range(0, N, 60))
    return r


def run(spec):
    for d in spec:
        for u in d["users"]:
            for name, delta in d["matrices"].items():
                for seed in d["seeds"]:
                    yield name, delta, u, seed, d["seconds"], d["warm"], d[
                        "full"
                    ], d.get("config", {})


if __name__ == "__main__":
    name = sys.argv[1]
    spec = json.loads((ROOT / (name + ".json")).read_text())
    with ProcessPoolExecutor(int(sys.argv[2]) if len(sys.argv) > 2 else 4) as ex, (
        ROOT / "results" / (name + ".csv")
    ).open("w", newline="") as f:
        for i, r in enumerate(ex.map(evaluate, run(spec))):
            if i == 0:
                w = csv.DictWriter(f, fieldnames=r)
                w.writeheader()
            w.writerow(r)
            if i % 5 == 0:
                f.flush()

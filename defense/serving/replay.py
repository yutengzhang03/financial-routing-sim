"""Offline serving metrics. Run from the repository root with python -m defense.serving.replay."""

import csv, math, os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import fmean
from defense.common import Trial, OUT, read, percentile
from defense.e3 import Keyed
from week3.lab.ideal import replay
from week3.router import latency

DEST = Path(__file__).resolve().parent


def records():
    for r in read(OUT / "e1_runs.csv"):
        if r["policy"] == "rule":
            yield "fixed", r
    for r in read(OUT / "reference.csv"):
        if r["policy"] == "boost" or (
            r["policy"] == "expected" and float(r["rate"]) == 15
        ):
            yield "fixed", r
    for r in read(OUT.parent.parent / "week3/lab/results/baseline_runs.csv"):
        if r["method"] == "all10" or (
            r["router"] != "ideal"
            and r["method"] in ("queue", "wait")
            and int(r["rate"]) == 900
        ):
            yield "fixed", dict(r, policy=r["method"], rate=str(int(r["rate"]) / 60))
    for path in [
        OUT / "e3_keyed.csv",
        OUT.parent / "dynamic/keyed_queue.csv",
        OUT.parent / "dynamic/keyed_boost.csv",
    ]:
        for r in read(path):
            if r["policy"] in ("queue", "boost", "expected"):
                yield "keyed", r


def measure(job):
    mode, r = job
    seed = int(r["seed"])
    policy, router = r["policy"], r["router"]
    rate = round(60 * float(r["rate"]))
    if policy == "all10":
        _, c = replay(policy, rate, seed)
    else:
        c = (
            Keyed(rate, seed, policy, router, latency(router, True))
            if mode == "keyed"
            else Trial(rate, seed, policy, router)
        )
        snap = c.evaluate()
        for k in ["stream", "n", "calls", "steps", "cards", "retry_hash"]:
            if k in r:
                assert str(snap[k]) == r[k], (k, job)
    calls = c.released
    assert len(calls) == int(r["calls"])
    t0 = min(x.task.arrival for x in c.sessions.values())
    duration = max(a.end for a in calls) - t0
    ttft = []
    ttlt = []
    for a in calls:
        start = a.arrival - a.transfer - a.routing_s
        assert start <= a.arrival <= a.first <= a.end and a.generated == a.output
        ttft.append(a.first - start)
        ttlt.append(a.end - start)
    dialogues = [x.history[-1].end - x.task.arrival for x in c.sessions.values()]
    assert len(dialogues) == int(r["n"])
    assert math.isclose(sum(ttlt), sum(dialogues), rel_tol=1e-9)
    out = sum(x.output for x in calls)
    visible = sum(x.visible for x in calls)
    assert out == visible + sum(x.thinking for x in calls)
    for k, v in [
        ("seconds", fmean(dialogues)),
        ("tokens", out / len(dialogues)),
        ("accuracy", fmean(x.history[-1].correct for x in c.sessions.values())),
    ]:
        assert math.isclose(float(r[k]), v, abs_tol=1e-9), (k, r[k], v)
    return dict(
        mode=mode,
        rate=rate / 60,
        policy=policy,
        router=router,
        seed=seed,
        stream=r["stream"],
        dialogs=len(dialogues),
        calls=len(calls),
        duration_s=duration,
        output=out,
        visible=visible,
        ttft_s=fmean(ttft),
        ttlt_s=fmean(ttlt),
        p95_ttft_s=percentile(ttft, 0.95),
        p95_ttlt_s=percentile(ttlt, 0.95),
        tps=out / duration,
        visible_tps=visible / duration,
        accuracy=float(r["accuracy"]),
        dialogue_s=fmean(dialogues),
    )


def main():
    jobs = list(records())
    rows = []
    print("Total", len(jobs), flush=True)
    with ProcessPoolExecutor(
        max_workers=int(os.environ.get("SERVING_WORKERS", "4"))
    ) as pool:
        for x in pool.map(measure, jobs):
            rows.append(x)
            if len(rows) % 25 == 0:
                print(len(rows), flush=True)
    streams = {}
    for r in rows:
        key = r["rate"], r["seed"]
        signature = r["stream"], r["dialogs"], r["calls"]
        assert streams.setdefault(key, signature) == signature
    assert len(streams) == 15
    with (DEST / "serving.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()

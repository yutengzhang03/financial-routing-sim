"""Replay observed decisions or the same frozen ConvFinQA routing prior."""

import argparse, json
from collections import defaultdict
from functools import lru_cache
from itertools import product
from concurrent.futures import ProcessPoolExecutor
from statistics import fmean, stdev
from week3.router import forecast, normalized, load
from week3.study import MEASURED
from week2.predict.solver import HIGH_ACTIONS
from .common import DATASETS, OUT, read, dump
from .experiment import key, run, RATES, SEEDS

MODES = ("expected", "cluster")


@lru_cache(None)
def api():
    rows = read("api.csv")
    data = {
        (r["router"], r["id"]): normalized(
            [float(r[k]) for k in ("lookup", "single", "multi")]
        )
        for r in rows
    }
    if len(data) != len(rows):
        raise ValueError("Duplicate decisions")
    return data


@lru_cache(None)
def local():
    obj = json.loads((OUT / "local.json").read_text())
    if obj["actions"] != [a.name for a in HIGH_ACTIONS]:
        raise ValueError("Wrong action order")
    return {k: tuple(v) for k, v in obj["score"].items()}


@lru_cache(12000)
def predictions(router, case, turn, signal):
    _, ds, uid = case.split("/", 2)
    if turn != 0 or ds not in DATASETS:
        raise ValueError("Single turn only")
    if ds == "ConvFinQA":
        original, j = uid.rsplit("@", 1)
        return forecast(router, original, int(j) - 1, signal)
    if router == "routefm":
        return normalized(load()["calibration_counts"][signal]), local()[uid]
    return api()[router, uid], None


def job(t):
    ds, r, s, z, m = t
    x, g = run((ds, "natural", s, z, m), router=r, forecaster=predictions)
    return dict(router=r, **x), [dict(router=r, **v) for v in g]


def grid(phase):
    return [
        (d, m, s, z, p)
        for s, z, d, m, p in product(RATES, SEEDS, DATASETS, MEASURED, MODES)
        if (phase == "cached") == (d == "ConvFinQA" or m == "routefm")
    ]


def scores():
    rows = []
    for d, m in product(DATASETS, MEASURED):
        items = [
            x for x in read("items.csv") if x["part"] == "eval" and x["dataset"] == d
        ]
        pairs = [
            (int(r["difficulty"]), predictions(m, key(r), 0, r["signal"]))
            for r in items
        ]
        metrics = ["hit", "over", "under"]
        if m != "routefm":
            values = [(y, p.index(max(p))) for y, (p, _) in pairs]
            rates = [
                fmean(x == y for x, y in values),
                fmean(y > x for x, y in values),
                fmean(y < x for x, y in values),
            ]
        else:
            rates = [""] * 3
        errors = [
            abs(
                (s[i] if s is not None else sum(w * q for w, q in zip(p, a.success)))
                - a.success[y]
            )
            for y, (p, s) in pairs
            for i, a in enumerate(HIGH_ACTIONS)
        ]
        rows.append(
            dict(
                dataset=d,
                router=m,
                questions=len(items),
                **dict(zip(metrics, rates)),
                proxy_mae=fmean(errors)
            )
        )
    dump("router_scores.csv", rows)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("phase", choices=["cached", "api", "summary"])
    phase = p.parse_args().phase
    if phase == "summary":
        summarize()
        return
    rows = []
    groups = []
    old = {
        (r["dataset"], float(r["rate"]), int(r["seed"])): r
        for r in read("runs.csv")
        if r["method"] == "expected" and r["scenario"] == "natural"
    }
    with ProcessPoolExecutor(6) as pool:
        for x, g in pool.map(job, grid(phase)):
            ref = old[x["dataset"], x["rate"], x["seed"]]
            assert x["stream"] == ref["stream"] and x["calls"] == int(ref["calls"])
            rows.append(x)
            groups.extend(g)
            if len(rows) % 40 == 0:
                print(phase, len(rows), flush=True)
    dump("measured_" + phase + ".csv", rows)
    dump("slices_" + phase + ".csv", groups)


def summarize():
    runs = read("measured_cached.csv") + read("measured_api.csv")
    a = {
        (x["dataset"], x["router"], float(x["rate"]), int(x["seed"]), x["method"]): x
        for x in runs
    }
    if len(runs) != len(a) or set(a) != set(grid("cached") + grid("api")):
        raise ValueError("Incomplete or duplicate grid")
    out = []
    for ds, rate, router in product(DATASETS, RATES, ("macro8", *MEASURED)):
        names = MEASURED if router == "macro8" else [router]
        v = dict(dataset=ds, rate=rate, router=router)
        for metric in (
            "accuracy",
            "seconds",
            "wait",
            "wait_p95",
            "p95",
            "window",
            "throughput",
            "q60",
            "q120",
            "q180",
            "tokens",
            "H",
            "M",
            "L",
        ):

            def by_seed(m, z):
                return fmean(float(a[ds, r, rate, z, m][metric]) for r in names)

            x, y = [[by_seed(m, z) for z in SEEDS] for m in MODES]
            diff = [b - a0 for a0, b in zip(x, y)]
            v["expected_" + metric] = fmean(x)
            v["cluster_" + metric] = fmean(y)
            if metric in ("accuracy", "seconds", "wait"):
                h = 2.776445 * stdev(diff) / len(diff) ** 0.5
                v[metric + "_delta"] = fmean(diff)
                v[metric + "_lo"] = fmean(diff) - h
                v[metric + "_hi"] = fmean(diff) + h
                v[metric + "_lower"] = sum(
                    float(a[ds, r, rate, z, "cluster"][metric])
                    < float(a[ds, r, rate, z, "expected"][metric])
                    for r, z in product(names, SEEDS)
                )
        out.append(v)
    dump("measured_summary.csv", out)
    buckets = defaultdict(list)
    for x in read("slices_cached.csv") + read("slices_api.csv"):
        buckets[x["dataset"], x["rate"], x["method"], x["axis"], x["label"]].append(x)
    dump(
        "measured_types.csv",
        [
            dict(
                dataset=k[0],
                rate=k[1],
                method=k[2],
                axis=k[3],
                label=k[4],
                repeats=len(g),
                **{
                    f: fmean(float(x[f]) for x in g)
                    for f in ("seconds", "accuracy", "wait", "p95", "wait_p95")
                }
            )
            for k, g in buckets.items()
        ],
    )
    scores()


if __name__ == "__main__":
    main()

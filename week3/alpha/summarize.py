"""Matched effects per load, with intervals over common traffic seeds."""

import csv
from collections import defaultdict
from statistics import fmean, stdev
from math import isclose
from week3.lab.calibrate import OUT as LAB
from .replay import OUT, POLICIES, jobs, SEEDS

MATCH = ("stream", "n", "steps", "calls")
METRICS = (
    "seconds",
    "p95",
    "accuracy",
    "wait",
    "tokens",
    "H",
    "M",
    "L",
    "alpha",
    "zero",
    "one",
)


def load(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def key(r):
    return r["dataset"], float(r["rate"]), r["router"], int(r["seed"])


def frozen():
    old = {}
    for r in load(LAB / "paired.csv"):
        if r["mode"] not in ("original", "cluster"):
            continue
        r.update(dataset="dialogue", rate=int(r["rate"]) / 60)
        old[(*key(r), "expected" if r["mode"] == "original" else "cluster")] = r
    return old


def check(rows):
    old = frozen()
    expected = {
        (ds, q / 60 if ds == "dialogue" else q, m, s, k) for ds, q, m, s, k in jobs()
    }
    grid = defaultdict(dict)
    for r in rows:
        i = key(r)
        k = r["policy"]
        if (*i, k) not in expected:
            raise ValueError(("unexpected or duplicate", i, k))
        expected.remove((*i, k))
        grid[i][k] = r
        if i[0] == "dialogue" and k in ("expected", "cluster"):
            ref = old[(*i, k)]
            for field in (*MATCH, *METRICS[:8]):
                if field not in ref:
                    continue
                if field in MATCH:
                    valid = r[field] == ref[field]
                else:
                    valid = isclose(
                        float(r[field]), float(ref[field]), abs_tol=1e-8, rel_tol=0.0
                    )
                if not valid:
                    raise ValueError((i, k, field, "baseline drift"))
    if expected:
        raise ValueError("incomplete grid")
    for i, g in grid.items():
        if len({tuple(r[k] for k in MATCH) for r in g.values()}) != 1:
            raise ValueError((i, "unpaired stream or retries"))
    from .single import stream
    from .replay import HORIZON, RATES, stream_hash

    hashes = {(q, z): stream_hash(stream(q, z, HORIZON)) for q in RATES for z in SEEDS}
    for (ds, q, m, z), group in grid.items():
        if ds == "ConvFinQA" and group["expected"]["stream"] != hashes[q, z]:
            raise ValueError("single turn stream drift")
    return grid


def summary(group, policy):
    result = {"policy": policy, "pairs": len(group)}
    for field in METRICS:
        result[field] = fmean(float(g[policy][field]) for g in group)
    for field in ("extra_wait", "changed_vs_one"):
        result[field] = (
            fmean(float(g[policy][field]) for g in group)
            if group[0][policy][field]
            else ""
        )
    for b, label in [("expected", "vs0"), ("cluster", "vs1"), ("double", "vs2")]:

        def delta(g, m):
            return float(g[b][m]) - float(g[policy][m])

        for m, unit, mult in [
            ("seconds", "ms", 1000),
            ("wait", "ms", 1000),
            ("p95", "ms", 1000),
            ("accuracy", "pp", -100),
        ]:
            diffs = [mult * delta(g, m) for g in group]
            effects = [
                fmean(d for d, g in zip(diffs, group) if int(g[b]["seed"]) == z)
                for z in SEEDS
            ]
            margin = 2.776445 * stdev(effects) / len(effects) ** 0.5
            name = f"{m}_{unit}_{label}"
            result[name] = fmean(diffs)
            result[name + "_lo"] = fmean(diffs) - margin
            result[name + "_hi"] = fmean(diffs) + margin
            if m == "seconds":
                result["wins_" + label] = sum(d > 0 for d in diffs)
                result["ties_" + label] = sum(d == 0 for d in diffs)
    return result


def aggregate(grid):
    groups = defaultdict(list)
    for (ds, q, m, z), g in grid.items():
        kind = "multi" if ds == "dialogue" else "single"
        subset = "pair" if m in ("routefm", "joey") else "other6"
        for router in ("all", subset, m):
            rates = (q, "all", "below60") if kind == "single" and q < 60 else (q, "all")
            for rate in rates:
                groups[kind, rate, router].append(g)
    return [
        dict(task=t, dataset="ConvFinQA", rate=q, router=m, **summary(group, k))
        for (t, q, m), group in groups.items()
        for k in POLICIES
    ]


def main():
    grid = check([r for k in POLICIES for r in load(OUT / f"{k}.csv")])
    rows = aggregate(grid)
    for filename, subset in [
        ("summary", [r for r in rows if r["router"] == "all"]),
        ("breakdown", rows),
    ]:
        with (OUT / (filename + ".csv")).open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=subset[0].keys(), lineterminator="\n")
            w.writeheader()
            w.writerows(subset)
    print(len(grid), "matched groups, dialogue baselines verified")


if __name__ == "__main__":
    main()

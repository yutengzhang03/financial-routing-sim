"""Summaries and paired effects for matched replay streams."""

from collections import defaultdict, Counter
from statistics import stdev, median, fmean
from .common import read, dump, quant, DATASETS
from .experiment import SEEDS, validate


def main():
    items = read("items.csv")
    stats = []
    for ds in DATASETS:
        for part in ("eval", "reserve"):
            g = [r for r in items if r["dataset"] == ds and r["part"] == part]
            if not g:
                continue
            for m in "HML":
                row = dict(
                    dataset=ds,
                    part=part,
                    model=m,
                    n=len(g),
                    issuers=len({r["issuer"] for r in g}),
                    reports=len({r["report"] for r in g}),
                )
                for k in ("prompt", "answer", "derivation"):
                    a = [int(i[m + "_" + k]) for i in g]
                    row.update(
                        {
                            k + "_mean": fmean(a),
                            k + "_p50": median(a),
                            k + "_p95": quant(a),
                            k + "_max": max(a),
                            k + "_total": sum(a),
                        }
                    )
                stats.append(row)
    dump("tokens.csv", stats)
    rows = read("runs.csv")
    for r in rows:
        for k in ("n", "calls", "seed"):
            r[k] = int(r[k])
        r["rate"] = float(r["rate"])
    validate(rows)
    buckets = defaultdict(dict)
    for r in rows:
        buckets[r["dataset"], r["scenario"], r["rate"], r["method"]][r["seed"]] = r
    result = []
    for (ds, scenario, rate, method), a in buckets.items():
        b = buckets[ds, scenario, rate, "expected"]
        row = dict(
            dataset=ds, scenario=scenario, rate=rate, method=method, repeats=len(a)
        )
        for k in (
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
            row[k] = fmean(float(v[k]) for v in a.values())
            if k in ("accuracy", "seconds", "wait"):
                diff = [float(a[s][k]) - float(b[s][k]) for s in SEEDS]
                d = fmean(diff)
                margin = 2.776445 * stdev(diff) / len(diff) ** 0.5
                row.update(
                    {
                        k + "_delta": d,
                        k + "_lo": d - margin,
                        k + "_hi": d + margin,
                        k + "_lower": sum(t < 0 for t in diff),
                    }
                )
        result.append(row)
    dump("summary.csv", result)
    types = defaultdict(list)
    keys = ("dataset", "scenario", "rate", "method", "axis", "label")
    for r in read("groups.csv"):
        types[tuple(r[k] for k in keys)].append(r)
    counts = Counter(
        (r["dataset"], axis, r[axis])
        for r in items
        if r["part"] == "eval"
        for axis in ["category", "source", "difficulty"]
    )
    dump(
        "by_type.csv",
        [
            dict(
                **dict(zip(keys, key)),
                pool_n=counts[key[0], key[4], key[5]],
                seeds=len(g),
                draws=sum(int(x["n"]) for x in g),
                **{
                    k: fmean(float(r[k]) for r in g)
                    for k in ("accuracy", "seconds", "wait", "wait_p95", "p95")
                }
            )
            for key, g in types.items()
        ],
    )


if __name__ == "__main__":
    main()

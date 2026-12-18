"""Aggregate matched response and queue times by offered workload."""

import csv
from itertools import product
from statistics import fmean, stdev
from .calibrate import OUT, write
from .router_curve import METHODS, HARD, SEEDS, RATES, recorded, BANK, MEASURED

METRICS = (
    "hit",
    "under",
    "over",
    "accuracy",
    "seconds",
    "wait",
    "tokens",
    "H",
    "M",
    "L",
)


def read(label):
    with (OUT / ("curve_" + label + ".csv")).open() as f:
        return list(csv.DictReader(f))


def load():
    data = {}
    for mode, methods in [("native", METHODS), ("hard", HARD)]:
        rows = read(mode)
        expected = set(product([mode], methods, RATES, SEEDS))
        keys = [(mode, r["router"], int(r["rate"]), int(r["seed"])) for r in rows]
        if (
            len(rows) != len(expected)
            or set(keys) != expected
            or any(r["mode"] != mode for r in rows)
        ):
            raise ValueError("Unexpected or missing run")
        data.update(zip(keys, rows))
    for (mode, m, r, s), v in data.items():
        ref = data["native", m, r, s]
        if any(
            v[k] != ref[k]
            for k in ("stream", "n", "steps", "calls", "hit", "under", "over")
        ):
            raise ValueError("Decision inputs changed")
    return data


def compare(a, b):
    result = {}
    for k in ("accuracy", "seconds", "wait"):
        ds = [float(x[k]) - float(y[k]) for x, y in zip(a, b, strict=True)]
        margin = 2.776445 * stdev(ds) / len(ds) ** 0.5
        result.update(
            {
                "delta_" + k: fmean(ds),
                "lo_" + k: fmean(ds) - margin,
                "hi_" + k: fmean(ds) + margin,
            }
        )
    return result


def main():
    data = load()
    summary = []
    diffs = []
    for rate in RATES:
        for mode, methods in [("native", METHODS), ("hard", HARD)]:
            for router in methods:
                g = [data[mode, router, rate, s] for s in SEEDS]
                key = dict(mode=mode, rate=rate, router=router)
                summary.append(
                    dict(
                        **key,
                        **{
                            k: fmean(float(r[k]) for r in g) if g[0][k] != "" else ""
                            for k in METRICS
                        },
                    )
                )
                references = [("native", "sim100")]
                if mode == "hard":
                    references.append(("native", router))
                for rm, ref in references:
                    paired = [data[rm, ref, rate, s] for s in SEEDS]
                    diffs.append(dict(**key, reference=ref, **compare(g, paired)))
    write("curve_summary.csv", summary)
    write("curve_paired.csv", diffs)
    audit = []
    for m in MEASURED:
        if m == "routefm":
            continue
        observations = [
            (s["difficulty"], recorded(m, k, t, s["signal"]))
            for k, steps in BANK.items()
            for t, s in enumerate(steps)
        ]
        audit.append(
            dict(
                router=m,
                unique=len(observations),
                ties=sum(p.count(max(p)) > 1 for d, (p, _, l) in observations),
                hits=sum(d == l for d, (p, _, l) in observations),
                **{
                    f"true{i}_pred{j}": sum(
                        d == i and l == j for d, (p, _, l) in observations
                    )
                    for i, j in product(range(3), repeat=2)
                },
            )
        )
    write("curve_classes.csv", audit)


if __name__ == "__main__":
    main()

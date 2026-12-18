"""Summarize matched simulations and exact local counterfactuals."""

import csv
from itertools import product
from statistics import fmean, stdev
from .ideal import METHODS, SEEDS, RATES, percentile
from .branch import SAMPLE, POLICIES
from .calibrate import OUT, write


def read(file):
    with (OUT / ("ideal_" + file + ".csv")).open() as f:
        return list(csv.DictReader(f))


def avg(g, k):
    return fmean(float(x[k]) for x in g)


def main():
    runs = read("runs")
    branches = read("branches")
    for row in branches:
        options = [
            k[5:]
            for k, value in row.items()
            if k.startswith("wait_") and "/" in k and value
        ]
        fastest = min(
            float(row[k])
            for k in options
            if float(row["wait_" + k]) <= float(row["minimum_wait"]) + 1e-8
        )
        row["queue_oracle_duration"] = fastest
        row["conflict"] = int(fastest > float(row["oracle"]) + 1e-8)
    lower = read("bounds")
    rows = []
    for rate, method in product(RATES, METHODS):
        group = [r for r in runs if r["method"] == method and int(r["rate"]) == rate]
        paired = [
            r for r in runs if r["method"] == "expected" and int(r["rate"]) == rate
        ]
        assert len(group) == len(paired) == len(SEEDS)
        assert [r["stream"] for r in group] == [r["stream"] for r in paired]
        delta = [
            float(r["seconds"]) - float(p["seconds"]) for r, p in zip(group, paired)
        ]
        margin = 2.776445 * stdev(delta) / len(delta) ** 0.5
        floor = avg([r for r in lower if int(r["rate"]) == rate], "lower")
        rows.append(
            dict(
                rate=rate,
                method=method,
                lower=floor,
                diff=fmean(delta),
                lo=fmean(delta) - margin,
                hi=fmean(delta) + margin,
                **{
                    k: avg(group, k)
                    for k in (
                        "seconds",
                        "p95",
                        "wait",
                        "accuracy",
                        "throughput",
                        "window",
                        "tokens",
                        "H",
                        "M",
                        "L",
                    )
                },
            )
        )
    write("ideal_summary.csv", rows)
    reg = []
    for policy, rate in product(POLICIES, (*RATES, 0)):
        group = [
            r
            for r in branches
            if r["method"] == policy and (not rate or int(r["rate"]) == rate)
        ]
        assert len(group) == SAMPLE * len(SEEDS) * (1 if rate else len(RATES))
        for d in ["all", "0", "1", "2"]:
            g = [r for r in group if d == "all" or r["difficulty"] == d]
            miss = [r for r in g if r["hit"] == "0"]
            reg.append(
                dict(
                    method=policy,
                    rate=rate,
                    difficulty=d,
                    n=len(g),
                    hit=avg(g, "hit"),
                    **{
                        k: avg(g, k)
                        for k in (
                            "chosen_wait",
                            "minimum_wait",
                            "wait_gap",
                            "wait_hit",
                            "queue_oracle_duration",
                            "conflict",
                        )
                    },
                    actual=avg(g, "actual"),
                    oracle=avg(g, "oracle"),
                    regret=avg(g, "regret"),
                    relative=avg(g, "regret") / avg(g, "oracle"),
                    conditional=avg(miss, "regret") if miss else "",
                    p95=percentile([float(x["regret"]) for x in g], 0.95),
                )
            )
    write("ideal_regret.csv", reg)


if __name__ == "__main__":
    main()

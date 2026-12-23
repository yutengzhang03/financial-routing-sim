"""Audit the archived per-second traces and produce compact evidence tables."""

from collections import defaultdict
import csv, gzip, math
from itertools import groupby
from statistics import fmean, stdev
from .common import OUT, ARCHIVE, read, write
from .e5 import STAGES, DIR, grid, classify
from .e6 import verify as check_extra
from .verify import avg, group


def key(row):
    return row["policy"], float(row["rate"]), int(row["seed"]), int(row["window"])


def capacity():
    runs = []
    by_stream = defaultdict(set)
    minute_rows = []
    for label in STAGES:
        values = read(DIR / (label + ".csv"))
        mapping = {key(r): r for r in values}
        assert set(mapping) == set(grid(label)) and len(mapping) == len(values)
        with gzip.open(DIR / (label + "_seconds.csv.gz"), "rt") as f:
            seen = set()
            for k, records in groupby(csv.DictReader(f), key=key):
                assert k not in seen
                seen.add(k)
                summary = mapping[k]
                _, q, seed, window = k
                series = [
                    tuple(
                        int(r[i])
                        for i in ("t", "arrivals", "completions", "open", "H", "M", "L")
                    )
                    for r in records
                ]
                assert len(series) == window and [r[0] for r in series] == list(
                    range(1, window + 1)
                )
                assert all(
                    r[3] == a[3] + r[1] - r[2] for a, r in zip(series, series[1:])
                )
                assert all(min(r) >= 0 for r in series)
                assert (
                    sum(r[1] for r in series)
                    == int(summary["n"])
                    == int(summary["done"]) + int(summary["censored"])
                )
                for field, v in classify(series, q).items():
                    assert math.isclose(float(summary[field]), v, abs_tol=1e-10)
                assert bool(summary["p95"]) == (summary["censored"] == "0")
                by_stream[q, seed, window].add(summary["stream"])
                for i in range(0, window, 60):
                    block = series[i : i + 60]
                    minute_rows.append(
                        dict(
                            policy=k[0],
                            rate=q,
                            seed=seed,
                            window=window,
                            minute=1 + i // 60,
                            submitted=sum(x[1] for x in block),
                            finished=sum(x[2] for x in block),
                            outstanding=block[-1][3],
                            **{
                                m: fmean(r[j] for r in block)
                                for m, j in zip("HML", range(4, 7))
                            }
                        )
                    )
            assert seen == set(mapping)
        runs += values
    assert all(len(hashes) == 1 for hashes in by_stream.values())
    assert len(runs) == len({key(r) for r in runs}) == 305
    result = []
    for (p, q, w), rs in group(runs, "policy", "rate", "window").items():
        complete = all(t["censored"] == "0" for t in rs)
        result.append(
            dict(
                policy=p,
                rate=q,
                window=w,
                seeds=len(rs),
                pass98=sum(int(t["pass98"]) for t in rs),
                pass99=sum(int(t["pass99"]) for t in rs),
                n=sum(int(t["n"]) for t in rs),
                censored=sum(int(t["censored"]) for t in rs),
                **{
                    m: avg(rs, m)
                    for m in (
                        "completion",
                        "growth",
                        "slope",
                        "early_queue",
                        "late_queue",
                        "h_slope",
                        "m_slope",
                        "l_slope",
                        "p95_floor",
                    )
                },
                **{
                    m: avg(rs, m) if complete else ""
                    for m in ("seconds", "wait", "accuracy", "p95")
                }
            )
        )
    write("capacity_summary.csv", result)
    write(
        "capacity_minutes.csv", sorted(minute_rows, key=lambda r: (key(r), r["minute"]))
    )
    print(
        "Validated",
        len(runs),
        "long trajectories,",
        len(minute_rows) * 60,
        "seconds,",
        len(by_stream),
        "matched arrival streams.",
    )


def compare():
    check_extra()
    hi = [
        dict(x, policy=x["method"], rate="15.0")
        for x in read(ARCHIVE.parents[1] / "lab/results/baseline_runs.csv")
        if x["rate"] == "900"
        and x["router"] not in ("ideal", "none")
        and x["method"] in ("queue", "load", "random", "wait")
    ]
    refs = read(OUT / "reference.csv")
    for r in hi:
        counterpart = next(
            x
            for x in refs
            if x["router"] == r["router"]
            and x["seed"] == r["seed"]
            and x["rate"] == r["rate"]
        )
        assert all(counterpart[k] == r[k] for k in ["stream", "n", "steps", "calls"])
    matrix = hi + read(OUT / "e6_baselines.csv") + refs
    report = []
    for (p, q), rows in group(matrix, "policy", "rate").items():
        assert len(rows) == 40
        report.append(
            dict(
                policy=p,
                rate=q,
                **{k: avg(rows, k) for k in ("seconds", "accuracy", "p95", "wait")}
            )
        )
    assert len(report) == 21
    write("all_strategies.csv", report)
    result = []
    for tag, rows in [("original", refs), ("holdout", read(OUT / "e6_holdout.csv"))]:
        for rate in ["all", "7.5", "13.333333333333334", "15.0"]:
            by = group(
                [t for t in rows if rate == "all" or t["rate"] == rate],
                "seed",
                "rate",
                "router",
            )
            deltas = defaultdict(list)
            for (s, q, m), pair in by.items():
                d = {t["policy"]: t for t in pair}
                a, b = d["expected"], d["cluster"]
                assert all(
                    a[k] == b[k]
                    for k in ["retry_hash", "stream", "steps", "calls", "n"]
                )
                deltas[s].append(
                    [
                        float(a["seconds"]) - float(b["seconds"]),
                        float(b["accuracy"]) - float(a["accuracy"]),
                        float(a["wait"]) - float(b["wait"]),
                        float(a["p95"]) - float(b["p95"]),
                    ]
                )
            groups = [fmean(v[0] for v in group_) for group_ in deltas.values()]
            margin = 2.776445105 * stdev(groups) / math.sqrt(5)
            all_d = [d for values in deltas.values() for d in values]
            result.append(
                dict(
                    seeds=tag,
                    rate=rate,
                    n=len(by),
                    wins=sum(x[0] > 0 for x in all_d),
                    lower=fmean(groups) - margin,
                    upper=fmean(groups) + margin,
                    quality_drops=sum(x[1] < 0 for x in all_d),
                    **{
                        m: fmean(x[i] for x in all_d)
                        for i, m in enumerate(
                            ["time_saved", "quality_gain", "wait_saved", "p95_saved"]
                        )
                    }
                )
            )
    write("replication.csv", result)
    print("Verified all 21 strategy cells plus holdout pairs.")


if __name__ == "__main__":
    compare()
    capacity()

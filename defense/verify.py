"""Rebuild tables, guard the matched design, and verify the W3 and CSV evidence."""

from collections import Counter, defaultdict
from itertools import product
from math import sqrt, isclose
from statistics import fmean, median, stdev
from week1.engine import percentile
from week3.router import latency
from week3.study import MEASURED
from week3.lab.paired import RATES, SEEDS
from .common import OUT, NAMES, archive, read, write
from .e2 import ROUTERS


def group(rows, *keys):
    g = defaultdict(list)
    for r in rows:
        g[tuple(r[k] for k in keys)].append(r)
    return g


def avg(rows, field):
    return fmean(float(x[field]) for x in rows)


def summarize(rows):
    return dict(
        repeats=len(rows),
        **{
            k: avg(rows, k)
            for k in (
                "seconds",
                "accuracy",
                "expected_accuracy",
                "wait",
                "p95",
                "tokens",
                "hit",
                "batch",
                "route_s",
                "H",
                "M",
                "L",
                "switches",
            )
        },
        late_fraction=fmean(int(r["late"]) / int(r["n"]) for r in rows),
    )


def comparison(name, base, alternative):
    # Positive seconds saved and positive accuracy change both favor the alternative.
    def aligned(rs):
        with_router = all(r["router"] != "none" for r in rs)
        return group(rs, "seed", *(["router"] if with_router else []))

    a, b = aligned(base), aligned(alternative)
    by_seed = defaultdict(list)
    quality = []
    for k, vs in b.items():
        row = vs[0]
        ref = a[k] if k in a else a[k[:1]]
        assert len(vs) == len(ref) == 1
        assert (
            ref[0]["stream"] == row["stream"]
            and ref[0]["retry_hash"] == row["retry_hash"]
        )
        by_seed[k[0]].append(float(ref[0]["seconds"]) - float(row["seconds"]))
        quality.append(100 * (float(row["accuracy"]) - float(ref[0]["accuracy"])))
    assert len(by_seed) == 5 and len(set(map(len, by_seed.values()))) == 1
    final = [fmean(r) for r in by_seed.values()]
    savings = [d for block in by_seed.values() for d in block]
    mean = fmean(final)
    spread = 2.776445105 * stdev(final) / sqrt(5)
    return dict(
        pair=name,
        n=len(savings),
        seconds_saved=mean,
        percent_saved=100 * mean / avg(base, "seconds"),
        lower=mean - spread,
        upper=mean + spread,
        wins=sum(d > 0 for d in savings),
        accuracy_pp=fmean(quality),
        quality_drops=sum(d < 0 for d in quality),
        worst_pp=min(quality),
        wait_saved=avg(base, "wait") - avg(alternative, "wait"),
        p95_saved=avg(base, "p95") - avg(alternative, "p95"),
        base_mean=avg(base, "seconds"),
        new_mean=avg(alternative, "seconds"),
    )


def rank(values):
    count = Counter(values)
    ranks = {}
    k = 0
    for x in sorted(count):
        ranks[x] = k + (count[x] + 1) / 2
        k += count[x]
    return [ranks[v] for v in values]


def branch_summary(rs):
    p = [float(x["predicted"]) for x in rs]
    q = [float(x["actual"]) for x in rs]
    d = [abs(x - y) for x, y in zip(p, q)]
    sign = lambda x: (x > 1e-6) - (x < -1e-6)
    from statistics import correlation

    return dict(
        states=len(rs),
        forecast=fmean(p),
        observed=fmean(q),
        bias=fmean(p) - fmean(q),
        mae=fmean(d),
        medae=median(d),
        p95_ae=percentile(d, 0.95),
        max_ae=max(d),
        sign_hits=sum(sign(x) == sign(y) for x, y in zip(p, q)),
        positive=sum(sign(y) > 0 for y in q),
        destination_changed=sum(t["replica"] != t["predicted_replica"] for t in rs),
        spearman=correlation(rank(p), rank(q)),
        including_waiting_mae=fmean(
            abs(float(t["including_waiting"]) - float(t["predicted"])) for t in rs
        ),
        without_future_mae=fmean(
            abs(float(t["isolated"]) - float(t["predicted"])) for t in rs
        ),
    )


def verify():
    controls, pool, ref, ablation, med, keyed, forks, timing = [
        read(OUT / (name + ".csv"))
        for name in (
            "e1_runs",
            "e1_pool",
            "reference",
            "e2_runs",
            "e3_median",
            "e3_keyed",
            "e2_forks",
            "timing_ms",
        )
    ]
    assert list(
        map(len, (controls, pool, ref, ablation, med, keyed, forks, timing))
    ) == [165, 45, 360, 40, 80, 70, 100, 427]
    assert len({(r["case"], r["turn"]) for r in timing}) == 427
    apis = set(MEASURED) - {"routefm"}
    for m in apis:
        assert abs(median(float(t[m]) for t in timing) - latency(m, True)) < 0.001
    for rows, policies, routers, rates in [
        (controls, (*NAMES, "rule"), ("none",), RATES),
        (pool, ("H/high", "M/high", "L/on_long"), ("none",), RATES),
        (ref, ("expected", "cluster", "boost"), MEASURED, RATES),
        (ablation, ("prefill", "decode"), ROUTERS, (450, 900)),
        (med, ("expected", "cluster"), MEASURED, (900,)),
        (keyed, ("expected", "cluster"), apis, (900,)),
    ]:
        assert {
            (t["policy"], t["router"], round(float(t["rate"]) * 60), int(t["seed"]))
            for t in rows
        } == set(product(policies, routers, rates, SEEDS))
    for row in controls + pool + ref + ablation + med + keyed:
        assert sum(map(int, row["cards"].split("/"))) == 48 and sum(
            int(row[k]) for k in NAMES
        ) == int(row["steps"])
        if row["policy"] in NAMES:
            assert row[row["policy"]] == row["steps"]
        if row["policy"] == "rule":
            assert sum(int(row[n]) for n in ["H/high", "M/high", "L/off"]) == int(
                row["steps"]
            )
        assert int(row["fallback"]) == 0
        ms = (
            latency(row["router"], True)
            if row.get("mode") == "median"
            else float(row["ms"]) if row.get("mode") == "keyed" else 8
        )
        assert isclose(
            float(row["route_s"]) * 1000 * int(row["n"]),
            ms * int(row["steps"]) + 8 * (int(row["calls"]) - int(row["steps"])),
            rel_tol=1e-8,
        )
    for r in ref:
        old = archive(r["policy"])[
            round(float(r["rate"]) * 60), int(r["seed"]), r["router"]
        ]
        for k in ("seconds", "accuracy", "wait", "p95", "H", "M", "L", "tokens"):
            assert isclose(float(old[k]), float(r[k]), abs_tol=1e-9, rel_tol=0)
    for block in group(
        controls + pool + ref + ablation + med + keyed, "rate", "seed"
    ).values():
        for k in ("stream", "n", "steps", "calls", "retry_hash"):
            assert len({r[k] for r in block}) == 1
    assert all(
        len(g) == 5 and len({(r["task"], r["turn"]) for r in g}) == 5
        for g in group(forks, "router", "rate", "seed").values()
    )
    assert all(int(x["choices"]) > 1 for x in forks)
    print(
        "Verified 760 run rows, 15 matched streams, 360 W3 replications, 100 forks and 427 timing keys."
    )
    pairs = []
    E1 = []
    for (rate,), subset in group(controls + pool + ref, "rate").items():
        for (cards, policy), g in group(subset, "cards", "policy").items():
            E1.append(dict(rate=rate, cards=cards, policy=policy, **summarize(g)))
        for p in ("cluster", "boost"):
            target = [x for x in subset if x["policy"] == p]
            for ctrl in ["rule", "M/high", "H/max", "expected"]:
                b = [
                    x
                    for x in subset
                    if x["policy"] == ctrl
                    and (ctrl != "M/high" or x["cards"] == "0/48/0")
                ]
                pairs.append(comparison(f"E1/{rate}/{ctrl}_to_{p}", b, target))
    write("e1_summary.csv", E1)
    e2 = [
        x
        for x in ref
        if x["router"] in ROUTERS
        and x["policy"] != "boost"
        and float(x["rate"]) in (7.5, 15)
    ] + ablation
    E2 = []
    for router, rate in product(["both", *ROUTERS], ["both", "7.5", "15.0"]):
        by = group(
            [
                x
                for x in e2
                if (router == "both" or x["router"] == router)
                and (rate == "both" or x["rate"] == rate)
            ],
            "policy",
        )
        for (p,), g in by.items():
            E2.append(dict(rate=rate, router=router, policy=p, **summarize(g)))
            if rate != "both" and p != "cluster":
                pairs.append(
                    comparison(f"E2/{router}/{rate}/{p}_to_cluster", g, by["cluster",])
                )
    write("e2_summary.csv", E2)
    write(
        "e2_check.csv",
        [
            dict(
                rate=k,
                **branch_summary([t for t in forks if k == "both" or t["rate"] == k]),
            )
            for k in ("both", "7.5", "15.0")
        ],
    )
    write(
        "e2_queue.csv",
        [
            dict(
                queue=k,
                **branch_summary(
                    [
                        t
                        for t in forks
                        if t["rate"] == "15.0" and (int(t["waiting"]) > 0) == k
                    ]
                ),
            )
            for k in (False, True)
        ],
    )
    E3 = []
    for mode, rows in [
        ("8ms", [v for v in ref if float(v["rate"]) == 15 and v["policy"] != "boost"]),
        ("median", med),
        ("keyed", keyed),
    ]:
        for m in (["eight"] if mode != "keyed" else []) + ["seven", *MEASURED]:
            g = [
                x
                for x in rows
                if m == "eight"
                or (m == "seven" and x["router"] in apis)
                or x["router"] == m
            ]
            if not g:
                continue
            by = group(g, "policy")
            pairs.append(
                comparison("E3/" + mode + "/" + m, by["expected",], by["cluster",])
            )
            for (k,), v in by.items():
                E3.append(
                    dict(mode=mode, router=m, policy=k, ms=avg(v, "ms"), **summarize(v))
                )
    write("e3_summary.csv", E3)
    write("paired.csv", pairs)


if __name__ == "__main__":
    verify()

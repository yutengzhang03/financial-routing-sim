"""Aggregate matched policy effects. Positive savings mean faster completion."""

import csv
from statistics import fmean, stdev
from collections import Counter
from week3.cross.common import read, DATASETS
from week3.cross.experiment import key
from week3.cross.measured import predictions
from week3.lab.paired import LAB_TARGET
from week2.predict.solver import HIGH_ACTIONS
from .replay import OUT, write, MEASURED, PAIR, OTHERS, SEEDS


def get(name):
    with (OUT / (name + ".csv")).open() as f:
        return list(csv.DictReader(f))


def eligibility():
    output = []
    for m in MEASURED:
        counts = Counter()
        for r in read("items.csv"):
            if r["part"] != "eval":
                continue
            w, v = predictions(m, key(r), 0, r["signal"])
            if v is None:
                v = [sum(q * z for q, z in zip(w, a.success)) for a in HIGH_ACTIONS]
            actions = tuple(
                a.name for a, p in zip(HIGH_ACTIONS, v) if p + 1e-12 >= LAB_TARGET / 100
            )
            if not actions:
                raise ValueError("unexpected quality fallback")
            counts[r["dataset"], ",".join(actions)] += 1
        output.extend(
            dict(router=m, dataset=d, choices=names, n=n)
            for (d, names), n in sorted(counts.items())
        )
    write("eligibility.csv", output)


def paired(rows):
    base = {
        (r["dataset"], r["router"], r["seed"], r["rate"], r["mode"]): r
        for r in rows
        if r["policy"] == "expected"
    }
    if len(base) != sum(r["policy"] == "expected" for r in rows):
        raise ValueError("duplicate baseline")
    for new in rows:
        if new["policy"] != "cluster":
            continue
        k = new["mode"]
        target = {
            "block_mh": "single",
            "pre_only": "single",
            "decode_only": "single",
            "cold_price": "chain",
        }.get(k, k)
        ref = base[new["dataset"], new["router"], new["seed"], new["rate"], target]
        if ref["steps"] != new["steps"] or ref["calls"] != new["calls"]:
            raise ValueError("input mismatch")
        if ref.get("draws") != new.get("draws"):
            raise ValueError("unpaired draws")
        yield ref, new


def one(group):
    def avg(side, k):
        return fmean(float(x[side][k]) for x in group)

    def gain(k):
        return (avg(0, k) - avg(1, k)) * 1000

    def diff(x):
        return 1000 * (float(x[0]["seconds"]) - float(x[1]["seconds"]))

    effects = [fmean(diff(x) for x in group if int(x[0]["seed"]) == s) for s in SEEDS]
    margin = 2.776445 * stdev(effects) / len(effects) ** 0.5
    row = dict(
        n=len(group),
        wins=sum(diff(x) > 0 for x in group),
        ms=gain("seconds"),
        lo_ms=gain("seconds") - margin,
        hi_ms=gain("seconds") + margin,
        **{k + "_ms": gain(k) for k in ("wait", "head", "mixed", "pure", "dispatch")}
    )
    if (
        abs(
            sum(row[k + "_ms"] for k in ("wait", "head", "mixed", "pure", "dispatch"))
            - row["ms"]
        )
        > 1e-5
    ):
        raise ValueError("invalid attribution")
    for k in (
        "dispatch_rate",
        "seconds",
        "H",
        "M",
        "L",
        "offered_l",
        "mh_only",
        "high",
        "tokens",
        "cached",
        "input",
        "switches",
        "M_width",
        "M_step_ms",
        "M_wait",
        "H_wait",
        "M_decode",
        "H_decode",
    ):
        row[k + "_base"] = avg(0, k)
        row[k + "_new"] = avg(1, k)
    row["changed"] = avg(1, "changed")
    row["from_mh"] = avg(1, "from_mh")
    return row


def summarize(rows, scopes, name):
    pairs = list(paired(rows))
    results = []
    parts = {
        "all": MEASURED,
        "pair": PAIR,
        "other6": OTHERS,
        **{m: (m,) for m in MEASURED},
    }
    for ds in scopes:
        for rate, mode in sorted({(x["rate"], x["mode"]) for x in rows}):
            for label, methods in parts.items():
                g = [
                    p
                    for p in pairs
                    if p[1]["mode"] == mode
                    and p[1]["rate"] == rate
                    and (ds == "all" or p[1]["dataset"] == ds)
                    and p[1]["router"] in methods
                ]
                if not g or {p[1]["router"] for p in g} != set(methods):
                    continue
                if len(g) != len(methods) * 5 * (len(DATASETS) if ds == "all" else 1):
                    raise ValueError("incomplete groups")
                results.append(
                    dict(dataset=ds, rate=rate, mode=mode, routers=label, **one(g))
                )
    write(name + ".csv", results)


def by_load():
    data = read("measured_summary.csv")
    rows = []
    for rate in sorted({float(r["rate"]) for r in data}):
        for group, routers in (("pair", PAIR), ("other6", OTHERS), ("all", MEASURED)):
            matched = [
                r for r in data if float(r["rate"]) == rate and r["router"] in routers
            ]
            if len(matched) != len(DATASETS) * len(routers):
                raise ValueError("incomplete load comparison")
            rows.append(
                dict(
                    rate=rate,
                    routers=group,
                    n=len(matched) * len(SEEDS),
                    wins=sum(int(r["seconds_lower"]) for r in matched),
                    ms=-1000 * fmean(float(r["seconds_delta"]) for r in matched),
                )
            )
    write("load.csv", rows)


def main():
    by_load()
    eligibility()
    summarize(get("single") + get("components"), ("all", *DATASETS), "single_effects")
    summarize(
        get("turns") + get("turns_450") + get("turns_800") + get("cache_price"),
        ["ConvFinQA"],
        "turn_effects",
    )


if __name__ == "__main__":
    main()

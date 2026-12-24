import csv, json
from pathlib import Path
from statistics import fmean


def read(f):
    return list(csv.DictReader(Path(__file__).with_name(f).open()))


def avg(rows, k):
    return fmean(float(q[k]) for q in rows)


def vals(g):
    return [
        round(avg(g, k), 7)
        for k in [
            "ttft_s",
            "ttlt_s",
            "tps",
            "p95_ttft_s",
            "p95_ttlt_s",
            "accuracy",
            "dialogue_s",
            "visible_tps",
        ]
    ]


def summary():
    r = read("serving.csv")
    assert len(r) == 375
    table = {}
    for mode in ["fixed", "keyed"]:
        g = [x for x in r if x["mode"] == mode]
        for k in sorted({x["policy"] for x in g}):
            for rate in sorted(
                {int(round(60 * float(x["rate"]))) for x in g if x["policy"] == k}
            ):
                rows = [
                    x
                    for x in g
                    if x["policy"] == k and round(60 * float(x["rate"])) == rate
                ]
                assert len(rows) == (
                    5 if k in ("all10", "rule") else 40 if mode == "fixed" else 35
                )
                table[f"{mode}_{rate}_{k}"] = vals(rows)
    data = {
        p: {
            (r["router"], r["seed"]): r
            for r in r
            if r["mode"] == "keyed" and r["policy"] == p
        }
        for p in ["boost", "expected"]
    }
    rules = {
        r["seed"]: r
        for r in r
        if r["policy"] == "rule" and round(60 * float(r["rate"])) == 900
    }
    keys = sorted(data["boost"])
    data["rule"] = {q: rules[q[1]] for q in keys}
    result = dict(table=table)
    for pol in ("rule", "expected"):

        def d(q, k):
            return float(data[pol][q][k]) - float(data["boost"][q][k])

        def one(group):
            return [
                round(fmean(d(q, k) for q in group) * coef, 5)
                for k, coef in [
                    ("ttft_s", 1000),
                    ("ttlt_s", 1000),
                    ("tps", -1),
                    ("p95_ttlt_s", 1000),
                    ("accuracy", -100),
                ]
            ] + [
                sum(d(q, k) * coef > 0 for q in group)
                for k, coef in [("ttft_s", 1), ("ttlt_s", 1), ("tps", -1)]
            ]

        result[pol] = {
            name: one([k for k in keys if k[0] == name or name == "all"])
            for name in sorted({k[0] for k in keys} | {"all"})
        }
        if pol == "expected":
            result["diff"] = sorted(
                [[round(1000 * d(q, "ttlt_s"), 3), q[0] + "-" + q[1]] for q in keys],
                reverse=True,
            )
    if Path(__file__).with_name("stable.csv").exists():
        r = read("stable.csv")
        result["stable"] = {
            k: [
                avg([x for x in r if x["policy"] == k], key)
                for key in ["rate", "tps", "finished_per_s"]
            ]
            for k in ["rule", "queue", "expected", "boost"]
        }
    return result


if __name__ == "__main__":
    print(json.dumps(summary()))

"""Audit pairings and produce small, legible router and policy summary tables."""

import json, csv, math, statistics as st
from collections import defaultdict
from .replay import OUT, ROUTERS, load
from week2.switch.policy import BANK
from week2.predict.solver import HIGH_ACTIONS


def read(name):
    with (OUT / name).open() as f:
        return list(csv.DictReader(f))


def save(name, data):
    with (OUT / name).open("w") as f:
        writer = csv.DictWriter(f, list(data[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(data)


def mean(rs, key):
    return st.mean(float(r[key]) for r in rs)


def main(partial=False):
    names = [k for k in ROUTERS if (OUT / (k + ".json")).exists()]
    if not partial:
        assert tuple(names) == ROUTERS
    routers = []
    for k in names:
        data = json.loads((OUT / (k + ".json")).read_text())
        r = load(k)
        assert len(r) == 427
        regret = []
        for (c, i), (p, sc, ms) in r.items():
            y = BANK[c][i]["difficulty"]
            assert 0 <= y < 3
            yh = sc or [sum(x * t for x, t in zip(p, a.success)) for a in HIGH_ACTIONS]
            regret.append(
                st.mean(abs(z - a.success[y]) for z, a in zip(yh, HIGH_ACTIONS))
            )
        assert math.isclose(st.mean(regret), data["metrics"]["mae"])
        routers.append(
            dict(
                router=k,
                **{
                    f: data["metrics"].get(f, "")
                    for f in ["val_f1", "f1", "class_acc", "mae", "p50", "ms"]
                }
            )
        )
    save("routers.csv", routers)
    rows = read("run1.csv") + ([] if partial else read("run2.csv") + read("run3.csv"))
    groups = defaultdict(list)
    signatures = defaultdict(set)
    for r in rows:
        signatures[(r["seed"], r["rate"])].add(
            tuple(
                r[k] for k in ["stream", "n", "steps", "calls", "retry_hash", "cards"]
            )
        )
        groups[r["router"], r["rate"], r["policy"]].append(r)
    assert len(signatures) == 15 and all(len(s) == 1 for s in signatures.values())
    if not partial:
        assert len(rows) == 735 and len(groups) == 147
    summary = []
    gains = []
    for (router, q, policy), rs in groups.items():
        assert len(rs) == 5 and {int(r["seed"]) for r in rs} == set(range(301, 306))
        summary.append(
            dict(
                router=router,
                qps=q,
                policy=policy,
                **{
                    k: mean(rs, k)
                    for k in [
                        "seconds",
                        "accuracy",
                        "ttft",
                        "ttlt",
                        "wait",
                        "p95",
                        "ttlt_p95",
                        "H",
                        "M",
                        "L",
                        "route_s",
                        "fallback",
                    ]
                }
            )
        )
        if policy != "boost":
            continue
        for ref in ["direct", "queue", "wait", "expected", "cluster"]:
            old = {r["seed"]: r for r in groups[router, q, ref]}
            for r in rs:
                b = old[r["seed"]]
                gains.append(
                    dict(
                        router=router,
                        rate=q,
                        seed=r["seed"],
                        baseline=ref,
                        save=float(b["seconds"]) - float(r["seconds"]),
                        acc_pp=100 * (float(r["accuracy"]) - float(b["accuracy"])),
                        p95_save=float(b["p95"]) - float(r["p95"]),
                    )
                )
    save("summary.csv", summary)
    save("gain.csv", gains)
    for s in summary:
        if (
            s["router"] in ("forest", "none")
            or s["policy"] == "boost"
            and float(s["qps"]) == 15
        ):
            print(
                s["router"],
                s["qps"][:5],
                s["policy"],
                *(
                    round(s[k], 4)
                    for k in (
                        "seconds",
                        "accuracy",
                        "ttft",
                        "ttlt",
                        "wait",
                        "p95",
                        "H",
                        "M",
                        "L",
                    )
                )
            )
    for ref in ["direct", "expected", "cluster"]:
        for q in [7.5, 800 / 60, 15]:
            g = [
                r
                for r in gains
                if r["baseline"] == ref
                and float(r["rate"]) == q
                and r["router"] != "decider12"
            ]
            if g:
                print(
                    ref,
                    round(q, 2),
                    "wins",
                    sum(r["save"] > 0 for r in g),
                    len(g),
                    "avg",
                    round(mean(g, "save"), 3),
                    "med",
                    round(st.median(r["save"] for r in g), 3),
                )
    if not partial:
        cap = read("confirm.csv") + read("fine.csv")
        assert len(cap) == 60
        out = []
        for policy, q in sorted(set((r["policy"], r["rate"]) for r in cap)):
            g = [r for r in cap if (r["policy"], r["rate"]) == (policy, q)]
            assert {int(r["seed"]) for r in g} == set(range(501, 506)) and len(g) == 5
            out.append(
                dict(
                    policy=policy,
                    qps=q,
                    pass98=sum(int(r["pass98"]) for r in g),
                    pass99=sum(int(r["pass99"]) for r in g),
                    avg_queue=mean(g, "late_queue"),
                    completion=mean(g, "completion"),
                )
            )
        save("stability.csv", out)


if __name__ == "__main__":
    main()

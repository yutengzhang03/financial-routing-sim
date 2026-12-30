"""Verify paired replay and write source data, using Decider 1.2 and equal dispatch costs."""

from pathlib import Path
import csv, json, statistics as st, collections
from defense.decision.replay import OUT


def read(p):
    return list(csv.DictReader(Path(p).open()))


def write(path, rows):
    with open(path, "w") as f:
        w = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def group(rows, keys):
    g = collections.defaultdict(list)
    for r in rows:
        g[tuple(r[k] for k in keys)].append(r)
    return g


short = read("final.csv")
cap = read("long.csv") + read("extra.csv")
assert len(short) == 135 and len(cap) == 100
for dataset, keys in [(short, ["rate", "seed"]), (cap, ["rate", "seed"])]:
    for _, rr in group(dataset, keys).items():
        assert len(set((r["n"], r["stream"]) for r in rr)) == 1
ref = {
    (r["router"], r["policy"], r["seed"], r["rate"]): r
    for fn in ("core.csv", "laya_replay.csv")
    for r in read(OUT / fn)
}
matched = 0
for r in short:
    k = tuple(r[a] for a in ("router", "policy", "seed", "rate"))
    if k in ref:
        assert all(
            abs(float(ref[k][m]) - float(r[m])) < 1e-7
            for m in ("seconds", "wait", "accuracy", "p95")
        )
        matched += 1
assert matched == 90
metrics = []
for (router, policy, rate), rr in sorted(
    group(short, ["router", "policy", "rate"]).items()
):
    assert len(rr) == 5 and len({r["seed"] for r in rr}) == 5
    metrics.append(
        dict(
            router="none" if policy == "random" else router,
            policy=policy,
            dialogs_per_sec=round(float(rate), 4),
            **{
                k: st.mean(float(r[k]) for r in rr)
                for k in ("seconds", "accuracy", "ttft", "ttlt", "wait", "p95")
            }
        )
    )
write("metrics.csv", metrics)
series = []
for (policy, rate), rr in sorted(group(cap, ["policy", "rate"]).items()):
    assert len(rr) == 5 and len({r["seed"] for r in rr}) == 5
    series.append(
        dict(
            policy=policy,
            dialogs_per_sec=float(rate),
            passed=sum(int(x["pass98"]) for x in rr),
            passed_strict=sum(int(x["pass99"]) for x in rr),
            **{
                k: st.mean(float(x[k]) for x in rr)
                for k in ["late_queue", "completion"]
                + ["Q" + str(i) for i in range(1, 11)]
            }
        )
    )
write("capacity.csv", series)
for p in ("static", "queue", "expected", "boost"):
    q = max(
        x["dialogs_per_sec"] for x in series if x["policy"] == p and x["passed"] == 5
    )
    assert any(
        x["policy"] == p and x["dialogs_per_sec"] == q + 0.5 and x["passed"] < 5
        for x in series
    )
    print(p, q)
print("verified", matched, "archived pairs")

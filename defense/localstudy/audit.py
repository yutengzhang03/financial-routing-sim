"""Write traceable validation tables and check the matching used in the defense."""

from .report import read, save, mean
from .replay import load, ROUTERS, BANK, run
import math, statistics as st
from collections import defaultdict


def audit():
    tables = []
    for name in ("keyword", *ROUTERS):
        if name == "routefm":
            continue
        mat = [[0] * 3 for _ in range(3)]
        for k, steps in BANK.items():
            for i, s in enumerate(steps):
                if name == "keyword":
                    j = ["lookup", "math", "ratio"].index(s["signal"])
                else:
                    p = load(name)[k, i][0]
                    j = p.index(max(p))
                mat[s["difficulty"]][j] += 1
        assert list(map(sum, mat)) == [147, 153, 127]
        tables.append(
            dict(
                router=name,
                hits=sum(mat[i][i] for i in range(3)),
                **{f"recall_{i}": r[i] / sum(r) for i, r in enumerate(mat)},
                **{
                    f"true_{i}_pred_{j}": v
                    for i, row in enumerate(mat)
                    for j, v in enumerate(row)
                },
            )
        )
    save("recognition.csv", tables)
    gate = read("gate.csv")
    assert len(gate) == 120
    groups = defaultdict(list)
    pairs = defaultdict(set)
    for x in gate:
        groups[x["router"], x["rate"], x["policy"]].append(x)
        pairs[x["seed"], x["rate"]].add(
            (x["stream"], x["n"], x["steps"], x["calls"], x["retry_hash"])
        )
    assert len(pairs) == 15 and all(len(g) == 1 for g in pairs.values())
    costs = []
    for (r, q, p), g in sorted(groups.items()):
        assert len(g) == 5 and set(int(x["seed"]) for x in g) == set(range(701, 706))
        prev = {x["seed"]: float(x["seconds"]) for x in groups[r, q, "expected"]}
        diff = [prev[x["seed"]] - float(x["seconds"]) for x in g]
        costs.append(
            dict(
                router=r,
                rate=q,
                policy=p,
                **{
                    k: mean(g, k)
                    for k in ("seconds", "enabled", "accuracy", "wait", "p95")
                },
                ms_saved=1000 * st.mean(diff),
                wins=sum(d > 0 for d in diff),
            )
        )
    save("switching.csv", costs)
    cap = read("confirm.csv") + read("fine.csv")
    streams = defaultdict(set)
    for x in cap:
        streams[x["rate"], x["seed"]].add(x["stream"])
        assert int(x["window"]) == 1800
    assert all(len(v) == 1 for v in streams.values())
    # Exact reruns verify the saved streams and wall-clock decomposition.
    src = read("run1.csv") + read("run2.csv") + read("run3.csv")
    for name in ("forest", "bge", "routefm", "decider12"):
        orig = next(
            x
            for x in src
            if x["router"] == name
            and x["seed"] == "301"
            and x["policy"] == "boost"
            and float(x["rate"]) == 15
        )
        x = run((name, 900, 301, "boost", False))
        for field in ("ttft", "ttlt", "accuracy", "seconds", "wait", "p95"):
            assert math.isclose(x[field], float(orig[field]), abs_tol=1e-8)
        assert x["stream"] == orig["stream"]
    print(
        "Verified 427 question labels, 120 switching trials, 60 capacity trials and four end-to-end reruns."
    )


if __name__ == "__main__":
    audit()

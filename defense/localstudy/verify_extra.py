"""Check stability of the router ranking under identical 8 ms dispatch costs."""

from .report import read, save, mean
from collections import defaultdict


def main():
    rows = read("uniform1.csv") + read("uniform2.csv")
    assert len(rows) == 240
    refs = {
        (r["router"], r["rate"], r["policy"], r["seed"]): r
        for tag in ["run1", "run2", "run3"]
        for r in read(tag + ".csv")
    }
    d = defaultdict(list)
    for r in rows:
        k = (r["router"], r["rate"], r["policy"], r["seed"])
        a = refs[k]
        assert all(
            r[kk] == a[kk]
            for kk in ("stream", "retry_hash", "calls", "n", "steps", "cards")
        )
        assert abs(float(r["ms"]) - 8) < 1e-9
        d[k[:3]].append(r)
    assert len(d) == 48 and all(len(g) == 5 for g in d.values())
    save(
        "uniform_summary.csv",
        [
            dict(
                router=k[0],
                qps=k[1],
                policy=k[2],
                **{
                    m: mean(g, m)
                    for m in ("accuracy", "seconds", "wait", "p95", "ttft", "ttlt")
                }
            )
            for k, g in d.items()
        ],
    )
    print("240 uniform cost replays with identical input and re-generation decisions")


if __name__ == "__main__":
    main()

"""Statistics are paired on entire simulation seeds, not repeated questions."""

import csv
from statistics import mean, stdev
from .calibrate import OUT, write
from .paired import SEEDS, MODES, RATES, MEASURED


def read(name):
    with (OUT / name).open() as f:
        return list(csv.DictReader(f))


def aggregate(rows, keys, exclude=()):
    groups = {}
    for r in rows:
        groups.setdefault(tuple(r[k] for k in keys), []).append(r)
    for k, g in groups.items():
        assert len({x["seed"] for x in g}) == len(g)
        yield dict(
            zip(keys, k),
            repeats=len(g),
            **{
                c: mean(float(r[c]) for r in g)
                for c in g[0]
                if c not in (*keys, *exclude, "seed", "stream")
            }
        )


def intervals():
    rows = read("paired.csv")
    lookup = {(r["router"], int(r["seed"]), r["mode"], int(r["rate"])): r for r in rows}
    for rate in RATES:
        for before, after in (
            ("original", "calibrated"),
            ("original", "cluster"),
            ("calibrated", "combined"),
            ("original", "combined"),
        ):
            for metric in ("seconds", "accuracy", "wait"):

                def delta(router, seed):
                    a, b = [
                        lookup[router, seed, method, rate] for method in (after, before)
                    ]
                    assert a["stream"] == b["stream"]
                    return (float(a[metric]) - float(b[metric])) * (
                        100 if metric == "accuracy" else 1
                    )

                effects = [mean(delta(m, seed) for m in MEASURED) for seed in SEEDS]
                bound = 2.77645 * stdev(effects) / len(effects) ** 0.5
                yield dict(
                    rate=rate,
                    before=before,
                    after=after,
                    metric="accuracy_pp" if metric == "accuracy" else metric,
                    delta=mean(effects),
                    low=mean(effects) - bound,
                    high=mean(effects) + bound,
                    lower_count=sum(delta(m, s) < 0 for m in MEASURED for s in SEEDS),
                )


def main():
    write("intervals.csv", list(intervals()))
    write(
        "people_summary.csv",
        list(aggregate(read("people.csv"), ("router", "mode", "pace", "users"))),
    )
    write(
        "sensitivity_summary.csv",
        list(aggregate(read("sensitivity.csv"), ("router", "rate", "alpha"))),
    )
    write(
        "macro.csv",
        list(
            aggregate(
                [{**r, "seed": r["router"]} for r in read("summary.csv")],
                ("rate", "mode"),
                ("router",),
            )
        ),
    )


if __name__ == "__main__":
    main()

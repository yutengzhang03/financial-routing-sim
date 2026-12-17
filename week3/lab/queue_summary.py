"""Paired differences and uncertainty across seeds, holding the four routers fixed."""

import csv
from statistics import fmean, stdev
from itertools import product
from .calibrate import OUT, write
from .queue_study import baseline, ROUTERS, RATES, WEIGHTS, SEEDS


def index(name, weights):
    with (OUT / name).open() as f:
        rows = list(csv.DictReader(f))
    data = {
        (r["router"], int(r["rate"]), int(r["seed"]), float(r["alpha"])): r
        for r in rows
    }
    if len(rows) != len(data) or set(data) != set(
        product(ROUTERS, RATES, SEEDS, weights)
    ):
        raise ValueError("Incomplete or duplicate replay")
    return data


def compare(new, ref, keys, alpha_ref):
    result = {}
    for name in ("wait", "seconds", "accuracy"):
        x = [float(new[k][name]) for k in keys]
        y = [float(ref[(*k[:3], alpha_ref)][name]) for k in keys]
        d = [a - b for a, b in zip(x, y)]
        by_seed = [fmean(v for k, v in zip(keys, d) if k[2] == s) for s in SEEDS]
        assert len(by_seed) == 5
        margin = 2.776445 * stdev(by_seed) / len(by_seed) ** 0.5
        result.update(
            {
                name: fmean(x),
                "base_" + name: fmean(y),
                "diff_" + name: fmean(d),
                "low_" + name: fmean(d) - margin,
                "high_" + name: fmean(d) + margin,
                "lower_" + name: sum(v < 0 for v in d),
            }
        )
    return result


def main():
    old = baseline()
    new = index("queue_runs.csv", WEIGHTS)
    shadow = index("queue_shadow.csv", [1.0])
    for data in (new, shadow):
        if any(r["stream"] != old[k]["stream"] for k, r in data.items()):
            raise ValueError("Unpaired streams")
    scores = []
    results = []
    for rate in RATES:
        for router in ("all", *ROUTERS):
            names = ROUTERS if router == "all" else (router,)
            group = [shadow[m, rate, s, 1.0] for m, s in product(names, SEEDS)]
            scores.append(
                dict(
                    rate=rate,
                    router=router,
                    steps=sum(int(x["steps"]) for x in group),
                    unseen=sum(int(x["unseen"]) for x in group),
                    **{
                        k: fmean(float(x[k]) for x in group)
                        for k in (
                            "actual",
                            "raw",
                            "fitted",
                            "raw_mae",
                            "fitted_mae",
                            "raw_rmse",
                            "fitted_rmse",
                        )
                    }
                )
            )
            for a in WEIGHTS:
                keys = list(product(names, [rate], SEEDS, [a]))
                for label, ref, b in [
                    ("same_alpha", old, a),
                    ("old_default", old, 1.0),
                    ("new_zero", new, 0.0),
                ]:
                    results.append(
                        dict(
                            rate=rate,
                            router=router,
                            alpha=a,
                            reference=label,
                            **compare(new, ref, keys, b)
                        )
                    )
    write("queue_scores.csv", scores)
    write("queue_summary.csv", results)


if __name__ == "__main__":
    main()

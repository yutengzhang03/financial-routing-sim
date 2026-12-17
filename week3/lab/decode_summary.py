"""Pair against the same tasks, queue estimator and cluster weight."""

from itertools import product
from statistics import fmean
from .queue_summary import index, compare, baseline, ROUTERS, RATES, SEEDS, WEIGHTS
from .calibrate import write


def main():
    old = index("queue_runs.csv", WEIGHTS)
    original = baseline()
    shadow = index("decode_shadow.csv", [1.0])
    experiments = {
        k: index("decode_" + k + ".csv", WEIGHTS if k == "runs" else [1.0])
        for k in ("runs", "timing", "length")
    }
    for xs in (shadow, *experiments.values()):
        for k, r in xs.items():
            if any(
                old[k][field] != r[field] for field in ("stream", "steps", "calls", "n")
            ):
                raise ValueError("Unpaired replay")
    scores = []
    results = []
    for rate, router in product(RATES, ("all", *ROUTERS)):
        names = ROUTERS if router == "all" else (router,)
        group = [shadow[m, rate, s, 1.0] for m, s in product(names, SEEDS)]
        scores.append(
            dict(
                rate=rate,
                router=router,
                steps=sum(int(x["steps"]) for x in group),
                improved=sum(
                    float(x["fitted_mae"]) < float(x["raw_mae"]) for x in group
                ),
                **{
                    k: fmean(float(x[k]) for x in group)
                    for k in (
                        "actual",
                        "raw",
                        "timing",
                        "length",
                        "fitted",
                        "length_bias",
                        "batch_bias",
                        "peer_bias",
                        "raw_mae",
                        "timing_mae",
                        "length_mae",
                        "fitted_mae",
                        "raw_rmse",
                        "fitted_rmse",
                    )
                }
            )
        )
        for mode, data in experiments.items():
            for a in WEIGHTS if mode == "runs" else [1.0]:
                keys = list(product(names, [rate], SEEDS, [a]))
                for label, ref, b in [("queue_only", old, a), ("demo", original, 1.0)]:
                    result = dict(
                        rate=rate,
                        router=router,
                        mode=mode,
                        alpha=a,
                        reference=label,
                        **compare(data, ref, keys, b)
                    )
                    for key in (
                        "decode",
                        "first",
                        "dispatch",
                        "mix",
                        "tokens",
                        "H",
                        "M",
                        "L",
                        "actual",
                        "fitted",
                        "raw_mae",
                        "fitted_mae",
                    ):
                        result[key] = fmean(float(data[k][key]) for k in keys)
                    results.append(result)
    write("decode_scores.csv", scores)
    write("decode_summary.csv", results)


if __name__ == "__main__":
    main()

"""Fit one monotone, regularized map per router and action, holding out reports."""

import csv, json, math
from functools import lru_cache
from pathlib import Path
from statistics import mean
from week2.predict.solver import HIGH_ACTIONS
from week2.switch.policy import BANK
from week3.router import forecast
from week3.prepare import report, sha
from week3.study import MEASURED

OUT = Path(__file__).parent / "results"


def write(name, rows):
    OUT.mkdir(exist_ok=True)
    with (OUT / name).open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def fold_map():
    reports = sorted(
        set(map(report, BANK)),
        key=lambda r: sha(("finroute-crossfit-v1/" + r).encode()),
    )
    return {r: i % 5 for i, r in enumerate(reports)}


def probabilities(method, case, turn):
    prob, score = forecast(method, case, turn, BANK[case][turn]["signal"])
    if score is not None:
        return score
    return tuple(sum(w * y for w, y in zip(prob, a.success)) for a in HIGH_ACTIONS)


def logit(p):
    x = max(1e-7, min(1 - 1e-7, p))
    return math.log(x / (1 - x))


def logistic(z):
    return 1 / (1 + math.exp(max(-40, min(40, -z))))


def fit(x, y):
    """Newton steps for soft-label log loss + .25*a^2 + .5*(b-1)^2."""
    a, b = 0.0, 1.0
    for _ in range(40):
        ga, gb = 0.5 * a, b - 1
        aa, ab, bb = 0.5, 0.0, 1.0
        for z, q in zip(x, y):
            p = logistic(a + b * z)
            v = p * (1 - p)
            ga += p - q
            gb += (p - q) * z
            aa += v
            ab += v * z
            bb += v * z * z
        slope = max(
            0.0, b - max(-1.0, min(1.0, (aa * gb - ab * ga) / (aa * bb - ab * ab)))
        )
        move = max(-1.0, min(1.0, (ga + ab * (slope - b)) / aa))
        a -= move
        if abs(slope - b) + abs(move) < 1e-9:
            b = slope
            break
        b = slope
    return a, b


def score(ps, ys):
    residual = [p - y for p, y in zip(ps, ys)]
    groups = [0.0] * 10
    for p, d in zip(ps, residual):
        groups[min(9, int(p * 10))] += d
    return dict(
        mae_pp=mean(map(abs, residual)) * 100,
        bias_pp=mean(residual) * 100,
        excess_brier=mean(v * v for v in residual),
        ece_pp=100 * sum(map(abs, groups)) / len(ps),
    )


def build():
    OUT.mkdir(exist_ok=True)
    folds = fold_map()
    keys = [
        (case, t, folds[report(case)])
        for case, steps in BANK.items()
        for t in range(len(steps))
    ]
    assert len(keys) == 427 and len(folds) == 79
    truth = [
        [a.success[BANK[case][t]["difficulty"]] for case, t, _ in keys]
        for a in HIGH_ACTIONS
    ]
    coeff = {}
    rows = []
    for method in MEASURED:
        base = [probabilities(method, case, t) for case, t, _ in keys]
        coeff[method] = []
        oof = [[None] * 10 for _ in keys]
        for f in range(5):
            train = [i for i, k in enumerate(keys) if k[2] != f]
            test = [i for i, k in enumerate(keys) if k[2] == f]
            weights = []
            for j in range(10):
                a, b = fit(
                    [logit(base[i][j]) for i in train], [truth[j][i] for i in train]
                )
                weights.append((a, b))
                for i in test:
                    oof[i][j] = logistic(a + b * logit(base[i][j]))
            coeff[method].append(weights)
        for name, xx in [("original", base), ("crossfit", oof)]:
            for j, label in enumerate(["all"] + [a.name for a in HIGH_ACTIONS]):
                idx = range(10) if not j else [j - 1]
                ps = [x[i] for x in xx for i in idx]
                ys = [y[i] for y in zip(*truth) for i in idx]
                rows.append(
                    dict(
                        router=method,
                        variant=name,
                        action=label,
                        n=len(ps),
                        **score(ps, ys)
                    )
                )
    (OUT / "fits.json").write_text(
        json.dumps(dict(folds=folds, coeff=coeff), sort_keys=True, allow_nan=False)
        + "\n"
    )
    write("calibration.csv", rows)
    fitted.cache_clear()
    calibrated.cache_clear()
    for r in rows:
        if r["action"] == "all":
            print(
                r["router"],
                r["variant"],
                *[
                    round(r[k], 5)
                    for k in ("mae_pp", "bias_pp", "excess_brier", "ece_pp")
                ]
            )


@lru_cache(maxsize=1)
def fitted():
    return json.loads((OUT / "fits.json").read_text())


@lru_cache(maxsize=4096)
def calibrated(method, case, turn):
    data = fitted()
    weights = data["coeff"][method][data["folds"][report(case)]]
    return tuple(
        logistic(a + b * logit(p))
        for p, (a, b) in zip(probabilities(method, case, turn), weights, strict=True)
    )


if __name__ == "__main__":
    build()

"""Hold the joint policy, offered tasks and quality draws fixed while moving cards."""

import csv
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from statistics import mean

from .engine import simulate
from .experiment import OUT, SEEDS, USERS, csv_write, interval
from .policy import Config, stream

CARDS = ((32, 12, 4), (28, 16, 4), (24, 20, 4), (24, 16, 8))


def run(job):
    users, seed, cards = job
    cfg = Config(cards=cards)
    result, _, calls = simulate(stream(users, seed), seed, cfg, trace=True)
    row = dict(users=users, seed=seed, cards="/".join(map(str, cards)))
    for key in (
        "good_rate",
        "goodput",
        "accuracy",
        "coverage",
        "offered_accuracy",
        "complete",
        "met",
        "waiting",
    ):
        row[key] = result[key]
    for m in "HML":
        row["waiting_" + m] = sum(c.start is None and c.model == m for c in calls)
    return row


def main():
    with ProcessPoolExecutor(max_workers=6) as pool:
        rows = list(pool.map(run, product(USERS, SEEDS, CARDS)))
    with (OUT / "runs.csv").open() as f:
        main_rows = {
            (int(r["users"]), int(r["seed"])): r
            for r in csv.DictReader(f)
            if r["policy"] == "joint" and r["suite"] == "base"
        }
    for r in rows:
        baseline = main_rows[r["users"], r["seed"]]
        assert float(baseline["offered_accuracy"]) == r["offered_accuracy"]
        if r["cards"] == "32/12/4":
            assert all(int(baseline[k]) == r[k] for k in ("complete", "met", "waiting"))
    csv_write(OUT / "layouts.csv", rows)
    summary = []
    for users, cards in product(USERS, CARDS):
        label = "/".join(map(str, cards))
        group = [r for r in rows if r["users"] == users and r["cards"] == label]
        avg, lo, hi = interval(
            [r["good_rate"] - float(main_rows[users, r["seed"]]["good_rate"]) for r in group]
        )
        fields = ("good_rate", "accuracy", "coverage", "goodput", "waiting_H", "waiting_M", "waiting_L")
        summary.append(
            dict(
                users=users,
                cards=label,
                delta=avg,
                lo95=lo,
                hi95=hi,
                **{k: mean(r[k] for r in group) for k in fields}
            )
        )
    csv_write(OUT / "layout_summary.csv", summary)


if __name__ == "__main__":
    main()

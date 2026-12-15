"""Replay a subset one token at a time and verify main tables and pairing."""

import csv
from itertools import product

from .experiment import OUT, csv_write
from .engine import simulate
from .policy import Config, stream


def main():
    with (OUT / "runs.csv").open() as f:
        base = {(int(r["users"]), r["policy"]): r for r in csv.DictReader(f) if r["seed"] == "101"}
    rows = []
    for users, policy in product((300, 900, 1500, 2400), ("H", "joint", "model")):
        fast = base[users, policy]
        single = simulate(stream(users, 101), 101, Config(policy), span=1, finish_all=True)
        row = dict(users=users, policy=policy, seed=101)
        for key in ("mean_s", "accuracy"):
            row[key + "_single"] = single[key]
            row[key + "_delta"] = float(fast[key]) - single[key]
        rows.append(row)
        print(users, policy, row["mean_s_delta"], flush=True)
    csv_write(OUT / "scheduler_check.csv", rows)


if __name__ == "__main__":
    main()

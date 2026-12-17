"""Paired sensitivity to the weight on additional waiting imposed on peers."""

import csv
from dataclasses import replace
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from .paired import config, options, SEEDS
from .calibrate import write, OUT
from week2.switch.mix import DEFAULT_MIX, workload
from week2.predict.engine import simulate
from hashlib import sha256


def run(job):
    name, rate, seed, alpha = job
    tasks = workload(rate, seed, 180, DEFAULT_MIX)
    opt = replace(options(name, "calibrated"), external_weight=alpha)
    result, _, calls = simulate(tasks, seed, opt, config(180))
    return dict(
        router=name,
        rate=rate,
        seed=seed,
        alpha=alpha,
        stream=sha256(repr([(t.case, t.arrival) for t in tasks]).encode()).hexdigest(),
        seconds=result["mean_s"],
        accuracy=result["accuracy"],
        wait=sum(c.start - c.arrival for c in calls) / len(tasks),
    )


def main():
    rows = []
    models = ("decider12", "luna", "joey", "routefm")
    rates = (800, 900)
    with (OUT / "paired.csv").open() as f:
        for r in csv.DictReader(f):
            if (
                r["mode"] in ("calibrated", "combined")
                and int(r["rate"]) in rates
                and r["router"] in models
            ):
                rows.append(
                    dict(
                        router=r["router"],
                        rate=int(r["rate"]),
                        seed=int(r["seed"]),
                        alpha=int(r["mode"] == "combined"),
                        stream=r["stream"],
                        seconds=float(r["seconds"]),
                        accuracy=float(r["accuracy"]),
                        wait=float(r["wait"]),
                    )
                )
    with ProcessPoolExecutor(4) as pool:
        rows.extend(pool.map(run, product(models, rates, SEEDS, (0.25, 0.5, 2.0))))
    for m, r, s in product(models, rates, SEEDS):
        block = [v for v in rows if (v["router"], v["rate"], v["seed"]) == (m, r, s)]
        assert {v["alpha"] for v in block} == {0, 0.25, 0.5, 1, 2} and len(
            {v["stream"] for v in block}
        ) == 1
    write("sensitivity.csv", rows)


if __name__ == "__main__":
    main()

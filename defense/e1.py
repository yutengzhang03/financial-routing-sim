"""All ten fixed actions with 48 GPUs, plus same-deployment controls."""

from itertools import product
from week3.lab.paired import RATES, SEEDS
from week3.study import MEASURED
from .common import Trial, run_grid

CONTROLS = (
    "H/max",
    "M/xhigh",
    "L/on_long",
    "rule",
    "H/high",
    "L/off",
    "M/high",
    "M/low",
    "M/off",
    "H/off",
    "L/on_short",
)


def run(job):
    method, rate, seed = job
    cards = (
        None
        if method == "rule"
        else tuple(48 if method.startswith(m) else 0 for m in "HML")
    )
    return Trial(rate, seed, method, cards=cards).evaluate()


def matched(job):
    method, rate, seed = job
    return Trial(rate, seed, method).evaluate()


def routed(job):
    method, router, rate, seed = job
    return Trial(rate, seed, method, router).evaluate()


def diagnostics():
    run_grid(
        "e1_pool.csv", matched, product(("M/high", "H/high", "L/on_long"), RATES, SEEDS)
    )


if __name__ == "__main__":
    run_grid("e1_runs.csv", run, product(CONTROLS, RATES, SEEDS))
    run_grid(
        "reference.csv",
        routed,
        product(("expected", "cluster", "boost"), MEASURED, RATES, SEEDS),
    )
    diagnostics()

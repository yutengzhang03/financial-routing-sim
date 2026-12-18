"""Break down pool pressure and effort on the highest matched input rate."""

from concurrent.futures import ProcessPoolExecutor
from itertools import product
from statistics import fmean
from week2.predict.engine import ACTIONS
from .router_curve import METHODS, SEEDS, RATES, replay, BANK
from .calibrate import write
from .curve_summary import read


def run(job):
    _, router, rate, seed = job
    tasks, clock = replay(job)
    n = len(tasks)
    result = []
    for pool in "HML":
        calls = [c for c in clock.released if c.model == pool]
        first = [c for c in calls if not c.retry]

        def difficulty(c):
            return BANK[tasks[c.task].case][c.turn]["difficulty"]

        result.append(
            dict(
                router=router,
                rate=rate,
                seed=seed,
                pool=pool,
                first=len(first),
                calls=len(calls),
                wait=sum(c.start - c.arrival for c in calls) / n,
                decode=sum(c.end - c.first for c in calls) / n,
                tokens=sum(c.output for c in calls) / n,
                thinking=sum(c.thinking for c in calls) / n,
                off=sum(ACTIONS[c.action_id].level == "off" for c in first),
                **{
                    k: sum(difficulty(c) == j for c in first)
                    for j, k in enumerate(("easy", "medium", "hard"))
                }
            )
        )
    return result


def main():
    rate = max(RATES)
    old = {
        (r["router"], int(r["seed"])): r
        for r in read("native")
        if int(r["rate"]) == rate
    }
    rows = []
    with ProcessPoolExecutor(6) as pool:
        for group in pool.map(run, product(["native"], METHODS, [rate], SEEDS)):
            ref = old[group[0]["router"], group[0]["seed"]]
            for key, col in (
                ("wait", "wait"),
                ("tokens", "tokens"),
                ("first", "steps"),
                ("calls", "calls"),
            ):
                assert abs(sum(r[key] for r in group) - float(ref[col])) < 1e-8
            rows.extend(group)
    write("curve_pools.csv", rows)
    print(len(rows), "pool rows")


if __name__ == "__main__":
    main()

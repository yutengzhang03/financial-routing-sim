"""Run the exact default 300 + 180 s dashboard window, without draining."""

from concurrent.futures import ProcessPoolExecutor
from itertools import accumulate, product
from math import ceil
from statistics import mean
from .study import (
    SEEDS,
    CARDS,
    DEFAULT_MIX,
    workload,
    Config,
    Options,
    simulate,
    write,
    RELIABILITY,
)
from .router import forecast, EXPANDED
from week2.predict.solver import HIGH_ACTIONS
from week2.switch.policy import BANK
from week2.studies.allocation.scan import slope


def run(job):
    method, seed = job
    tasks = workload(800, seed, 480, DEFAULT_MIX)
    cfg = Config(
        cards=CARDS,
        styles=True,
        regenerate=0.03,
        local=True,
        tuned=True,
        refined=True,
        revised=True,
        optimized=True,
        horizon=480,
    )
    _, _, calls = simulate(
        tasks,
        seed,
        Options(target=0.94, router=method, reliability=RELIABILITY),
        cfg,
        finish_all=False,
    )
    q = [0] * 481
    admitted = []
    done = []
    for c in calls:
        q[ceil(c.arrival)] += 1
        q[ceil(480 if c.start is None else c.start)] -= 1
        if c.end is not None and c.next is None and 300 < c.end <= 480:
            done.append(c)
        if not c.retry and c.arrival >= 300:
            task = tasks[c.task]
            step = BANK[task.case][c.turn]
            dist, scores = forecast(method, task.case, c.turn, step["signal"])
            a = HIGH_ACTIONS[c.action_id]
            p = (
                scores[c.action_id]
                if scores
                else sum(v * w for v, w in zip(dist, a.success))
            )
            admitted.append((p, a.success[step["difficulty"]]))
    queue = list(accumulate(q))[300:480]
    return dict(
        method=method,
        seed=seed,
        queue=mean(queue),
        drift=slope(queue),
        complete=len(done),
        latency=mean(c.end - tasks[c.task].arrival for c in done),
        accuracy=mean(c.correct for c in done),
        selected=len(admitted),
        expected=mean(x for x, y in admitted),
        assumed=mean(y for x, y in admitted),
        below_target=mean(y < 0.94 for x, y in admitted),
        **{f"q{n}": v for n, v in enumerate(queue)},
    )


def main():
    with ProcessPoolExecutor(4) as pool:
        rows = list(
            pool.map(run, product(["keyword", "jev", "routefm", *EXPANDED], SEEDS))
        )
    write("window.csv", rows)
    for m in ["keyword", "jev", "routefm", *EXPANDED]:
        print(
            m,
            {
                k: round(mean(r[k] for r in rows if r["method"] == m), 4)
                for k in (
                    "queue",
                    "drift",
                    "latency",
                    "accuracy",
                    "expected",
                    "assumed",
                    "below_target",
                )
            },
        )


if __name__ == "__main__":
    main()

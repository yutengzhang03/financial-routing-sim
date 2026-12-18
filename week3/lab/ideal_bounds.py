"""Relaxed lower bound for full streams, exact offline optimum on tiny streams."""

from concurrent.futures import ProcessPoolExecutor
from itertools import product
from math import prod
from random import Random
from statistics import fmean
from week2.batching import decode_time
from week2.predict.solver import HIGH_ACTIONS
from .ideal import (
    IdealClock,
    workload,
    DEFAULT_MIX,
    HORIZON,
    BANK,
    SEEDS,
    RATES,
    LAB_TARGET,
    sample,
    budget_key,
    config,
)
from .calibrate import write


def feasible(difficulty):
    return tuple(
        i
        for i, a in enumerate(HIGH_ACTIONS)
        if a.success[difficulty] >= LAB_TARGET / 100
    )


def floor(rate, seed):
    # Relax all resource conflicts, context, prefill, switching and queues.
    # Every remaining token still requires a decode tick. Its minimum occurs
    # at zero context in all three service curves. Keep the 8 ms dispatch.
    tasks = workload(rate, seed, HORIZON, DEFAULT_MIX)
    cfg = config(HORIZON)
    tick = {
        m: min(decode_time(m, b, 0) for b in range(1, cfg.limit(m) + 1)) for m in "HML"
    }
    lower = 0.0
    calls = 0
    for t in tasks:
        rng = Random((seed << 32) + t.id)
        for j, step in enumerate(BANK[t.case]):
            d = step["difficulty"]
            retry = [rng.random() for _ in range(6)][1] < cfg.regenerate
            calls += 1 + retry
            options = []
            for i in feasible(d):
                a = HIGH_ACTIONS[i]
                key = budget_key(cfg, a.model, a.level)
                tokens = sum(
                    sum(
                        sample(
                            seed,
                            t.id,
                            j,
                            k,
                            key,
                            d,
                            cfg.visible,
                            cfg.styles,
                            cfg.extended,
                        )
                    )
                    - 1
                    for k in range(1 + retry)
                )
                options.append(tokens * tick[a.model] + 0.008 * (1 + retry))
            lower += min(options)
    return dict(rate=rate, seed=seed, calls=calls, lower=lower / len(tasks))


class Fixed(IdealClock):
    def select(self, state, prev, viable, first, retry, detail):
        k = self.mapping[state.task.id, len(state.status)]
        return next(p for p in viable if p.first == k)


def tiny(seed):
    tasks = [
        t for t in workload(900, seed, HORIZON, DEFAULT_MIX) if len(BANK[t.case]) == 2
    ][:3]
    plans = [(t, [t]) for t in tasks]
    choices = {
        (t.id, j): feasible(s["difficulty"])
        for t in tasks
        for j, s in enumerate(BANK[t.case])
    }

    def evaluate(clock):
        clock.run(plans)
        return fmean(clock.sessions[t.id].history[-1].end - t.arrival for t in tasks)

    best = float("inf")
    for sequence in product(*choices.values()):
        clock = Fixed("expected", seed)
        clock.mapping = dict(zip(choices, sequence))
        seconds = evaluate(clock)
        if seconds < best:
            best = seconds
            winner = sequence
    expected = evaluate(IdealClock("expected", seed))
    cluster = evaluate(IdealClock("cluster", seed))
    assert best <= min(expected, cluster) + 1e-9
    return dict(
        seed=seed,
        ids=" ".join(str(t.id) for t in tasks),
        combinations=prod(map(len, choices.values())),
        oracle=best,
        expected=expected,
        cluster=cluster,
        winner=" ".join(HIGH_ACTIONS[i].name for i in winner),
    )


def main():
    with ProcessPoolExecutor(5) as pool:
        write("ideal_tiny.csv", list(pool.map(tiny, SEEDS)))
        jobs = list(product(RATES, SEEDS))
        write("ideal_bounds.csv", list(pool.map(floor, *zip(*jobs))))


if __name__ == "__main__":
    main()

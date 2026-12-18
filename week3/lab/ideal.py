"""Scheduler comparisons with exact difficulty and fixed common random numbers."""

from concurrent.futures import ProcessPoolExecutor
from hashlib import sha256
from itertools import product
from random import Random
from statistics import fmean
from week1.engine import percentile
from week2.lengths import sample, budget_key
from week2.predict.engine import (
    OnlineClock,
    Options,
    ACTIONS,
    Session,
    Routed,
    check_capacity,
    service,
)
from .calibrate import write
from .paired import config, SEEDS, RATES, BANK, DEFAULT_MIX, workload, LAB_TARGET

METHODS = ("random", "queue", "load", "expected", "cluster", "length_oracle")
# Keep the six original series intact for the W3 oracle study.
BASELINES = ("all10", "random", "feasible10")
POLICIES = ("queue", "load", "wait", "expected", "cluster")
HORIZON = 180


def stream_hash(tasks):
    return sha256(repr([(t.case, t.arrival) for t in tasks]).encode()).hexdigest()


class IdealClock(OnlineClock):
    def __init__(self, method, seed, horizon=HORIZON, *, router="ideal"):
        if method not in (*METHODS, *BASELINES, *POLICIES):
            raise ValueError(method)
        cfg = config(horizon)
        check_capacity(cfg)
        if method == "all10" and router != "ideal":
            raise ValueError("Unrestricted random does not consume router forecasts")
        opt = Options(
            router="simulated" if router == "ideal" else router,
            ideal=router == "ideal",
            target=0.0 if method == "all10" else LAB_TARGET / 100,
            external_weight=float(method == "cluster"),
        )
        super().__init__(cfg, opt, seed, False, True)
        self.method = method

    def submit(self, t, replica, item):
        if not isinstance(item, Routed):
            self.sessions[item.id] = Session(
                item, Random((self.seed << 32) + item.id), None, [], []
            )
        super().submit(t, replica, item)

    def select(self, state, prev, viable, first, retry, detail):
        if self.method in ("expected", "cluster"):
            return super().select(state, prev, viable, first, retry, detail)
        turn = len(state.status)
        if self.method in ("all10", "feasible10"):
            # No preference for short answers. Use a separate RNG per question.
            if self.method == "all10" and tuple(p.first for p in viable) != tuple(
                range(10)
            ):
                raise ValueError("All ten actions must be available")
            rng = Random((1 << 96) + (self.seed << 48) + (state.task.id << 12) + turn)
            return rng.choice(viable)
        if self.method == "wait":
            return min(
                viable,
                key=lambda p: (
                    (1 + p.trigger) * detail[p.first][2],
                    p.expected(first, retry),
                    -p.p_final,
                ),
            )
        if self.method == "length_oracle":
            # Privileged access to realized token counts only. No answer labels,
            # future queue state, or knowledge of whether a retry occurs.
            def key(p):
                i = p.first
                a = ACTIONS[i]
                r = detail[a.model][0]
                batch = min(self.cfg.limit(a.model), r.load() + 1)

                def duration(repeated):
                    output = sum(
                        sample(
                            self.seed,
                            state.task.id,
                            turn,
                            repeated,
                            budget_key(self.cfg, a.model, a.level),
                            state.belief.index(1.0),
                            self.cfg.visible,
                            self.cfg.styles,
                            self.cfg.extended,
                        )
                    )
                    return service(i, detail[i][0], output, batch)

                raw = detail[i][5]
                return (
                    p.expected(first, retry)
                    + duration(False)
                    - raw
                    + p.trigger * (duration(True) - raw),
                    -p.p_final,
                )

            return min(viable, key=key)
        # Pick a model uniformly among ties, then its fastest feasible effort.
        # More supported effort levels must not buy more lottery tickets.
        rank = {}
        for p in viable:
            m = ACTIONS[p.first].model
            r = detail[m][0]
            if self.method == "random":
                rank[m] = 0
            elif self.method == "queue":
                rank[m] = len(r.waiting)
            else:
                rank[m] = r.load() / self.cfg.limit(m)
        tied = sorted(m for m in rank if rank[m] == min(rank.values()))
        winner = Random(
            (self.seed << 48) + (state.task.id << 12) + turn + (1 << 85)
        ).choice(tied)
        return min(
            (p for p in viable if ACTIONS[p.first].model == winner),
            key=lambda p: (p.expected(first, retry), -p.p_final),
        )


def replay(method, rate, seed, router="ideal"):
    tasks = workload(rate, seed, HORIZON, DEFAULT_MIX)
    clock = IdealClock(method, seed, router=router)
    clock.run([(t, [t]) for t in tasks])
    return tasks, clock


def run(job):
    method, rate, seed = job
    tasks, clock = replay(method, rate, seed)
    calls = clock.released
    n = len(tasks)
    final = [clock.sessions[t.id].history[-1] for t in tasks]
    lat = [c.end - t.arrival for t, c in zip(tasks, final)]
    first = [c for c in calls if not c.retry]
    assert len(first) == sum(len(BANK[t.case]) for t in tasks)
    assert all(c.end is not None for c in calls)
    assert not clock.counters["infeasible"]
    return dict(
        method=method,
        rate=rate,
        seed=seed,
        stream=stream_hash(tasks),
        n=n,
        steps=len(first),
        calls=len(calls),
        seconds=fmean(lat),
        p95=percentile(lat, 0.95),
        wait=sum(c.start - c.arrival for c in calls) / n,
        accuracy=fmean(c.correct for c in final),
        throughput=n / max(c.end for c in final),
        window=sum(c.end <= HORIZON for c in final) / HORIZON,
        tokens=sum(c.output for c in calls) / n,
        **{m: fmean(c.model == m for c in first) for m in "HML"}
    )


def main():
    with ProcessPoolExecutor(6) as pool:
        rows = list(pool.map(run, product(METHODS, RATES, SEEDS)))
    for rate, seed in product(RATES, SEEDS):
        g = [r for r in rows if (r["rate"], r["seed"]) == (rate, seed)]
        assert len({(r["stream"], r["n"], r["steps"], r["calls"]) for r in g}) == 1
    write("ideal_runs.csv", rows)
    print(len(rows), "runs")


if __name__ == "__main__":
    main()

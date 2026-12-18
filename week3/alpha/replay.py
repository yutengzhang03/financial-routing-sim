"""Offline simulation only. No router calls, fitting or look-ahead."""

from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
import csv
from functools import lru_cache
from itertools import product
from pathlib import Path
from statistics import fmean
from week2.predict.engine import ACTIONS
from week3.lab.ideal import (
    IdealClock,
    BANK,
    workload,
    DEFAULT_MIX,
    SEEDS,
    HORIZON,
    stream_hash,
    RATES as MULTI,
)
from week3.cross.common import DATASETS, read, quant
from week3.cross.experiment import RATES, stream, lengths
from week3.cross.measured import predictions
from week3.study import MEASURED

OUT = Path(__file__).parent / "results"
POLICIES = ("expected", "cluster", "double", "ramp", "guard", "boost")


def ramp(peers):
    # Most populated candidate replica, excluding the incoming request.
    return max(0.0, min(1.0, (peers - 1) / 2))


def weight(policy, peers, full, cached, extra_wait, occupancy):
    if policy == "double":
        return 2.0
    if policy == "boost":
        # Emphasize interference while there is headroom to move work.
        # At saturation the baseline weight is restored.
        u = min(1.0, occupancy)
        return (1.0 if cached else ramp(peers)) * (1.0 + 4 * u * (1 - u))
    if policy == "ramp":
        return ramp(peers) * (0.25 if full else 1.0)
    if policy == "guard":
        if extra_wait:
            return 0.0
        return 1.0 if cached else ramp(peers)
    raise ValueError(policy)


class Adaptive(IdealClock):
    def __init__(self, policy, seed, router):
        super().__init__(
            "expected" if policy == "expected" else "cluster", seed, router=router
        )
        self.policy = policy
        self.total = self.alpha_sum = self.zero = 0
        self.one = self.queued = self.changed = 0

    def select(self, state, prev, viable, first, retry, detail):
        if self.policy in ("expected", "cluster"):
            return super().select(state, prev, viable, first, retry, detail)
        effects = detail["effects"]
        values = [(p.expected(first, retry), -p.p_final, p) for p in viable]
        best = min(values, key=lambda v: v[:2])[2]

        def pick(a):
            return min(values, key=lambda v: (v[0] + a * effects[v[2].first], v[1]))[2]

        models = {ACTIONS[p.first].model for p in viable}
        peers = max(detail[m][0].load() for m in models)
        full = all(detail[m][1] > 0 for m in models)
        cached = any(detail[p.first][1] > 0 for p in viable)
        fixed = pick(1.0)
        extra = detail[fixed.first][2] > detail[best.first][2] + 1e-12
        occupancy = max(detail[m][0].load() / self.limits[m] for m in models)
        a = weight(self.policy, peers, full, cached, extra, occupancy)
        result = best if a == 0 else fixed if a == 1 else pick(a)
        self.total += 1
        self.alpha_sum += a
        self.zero += a == 0
        self.one += a == 1
        self.queued += extra
        self.changed += result.first != fixed.first
        return result


@lru_cache(None)
def items(ds):
    return [r for r in read("items.csv") if r["part"] == "eval" and r["dataset"] == ds]


def run(job):
    ds, q, router, z, policy = job
    multi = ds == "dialogue"
    clock = Adaptive(policy, z, router)
    if multi:
        tasks = workload(q, z, HORIZON, DEFAULT_MIX)
    else:
        rows = items(ds)
        tasks = stream(rows, "natural", q, z)
        clock.forecaster = predictions
    with nullcontext() if multi else lengths(rows):
        clock.run([(t, [t]) for t in tasks])
    calls = clock.released
    last = [clock.sessions[t.id].history[-1] for t in tasks]
    assert all(c.end is not None and c.next is None for c in last)
    n = len(tasks)
    steps = sum(not c.retry for c in calls)
    assert steps == sum(len(BANK[t.case]) if multi else 1 for t in tasks)
    tt = [c.end - t.arrival for c, t in zip(last, tasks)]
    if policy in ("expected", "cluster"):
        a = float(policy == "cluster")
        extra = dict(alpha=a, zero=1 - a, one=a, extra_wait="", changed_vs_one="")
    else:
        assert clock.total == steps
        extra = dict(
            alpha=clock.alpha_sum / steps,
            zero=clock.zero / steps,
            one=clock.one / steps,
            extra_wait=clock.queued / steps,
            changed_vs_one=clock.changed / steps,
        )
    return dict(
        dataset=ds,
        rate=q / 60 if multi else q,
        router=router,
        seed=z,
        policy=policy,
        stream=stream_hash(tasks),
        n=n,
        steps=steps,
        calls=len(calls),
        seconds=fmean(tt),
        p95=quant(tt),
        wait=sum(c.start - c.arrival for c in calls) / n,
        accuracy=fmean(c.correct for c in last),
        tokens=sum(c.output for c in calls) / n,
        **{m: sum(c.model == m and not c.retry for c in calls) / steps for m in "HML"},
        **extra
    )


def jobs():
    return [
        (ds, r, m, s, k)
        for ds in (*DATASETS, "dialogue")
        for r in (MULTI if ds == "dialogue" else RATES)
        for s, m, k in product(SEEDS, MEASURED, POLICIES)
    ]


def main(policies=POLICIES):
    OUT.mkdir(exist_ok=True)
    with ProcessPoolExecutor(8) as pool:
        for policy in policies:
            if policy not in POLICIES:
                raise ValueError(policy)
            todo = [t for t in jobs() if t[-1] == policy]
            path = OUT / (policy + ".csv")
            with path.with_suffix(".tmp").open("w", newline="") as f:
                for i, r in enumerate(pool.map(run, todo), 1):
                    if i == 1:
                        w = csv.DictWriter(f, fieldnames=r.keys(), lineterminator="\n")
                        w.writeheader()
                    w.writerow(r)
                    if i % 40 == 0:
                        print(policy, i, flush=True)
                        f.flush()
            path.with_suffix(".tmp").replace(path)


if __name__ == "__main__":
    import sys

    main(sys.argv[1:] or POLICIES)

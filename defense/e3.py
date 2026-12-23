"""Offline end-to-end replays. Use historical service medians or keyed observations."""

from dataclasses import replace
from itertools import product
from functools import lru_cache
from statistics import fmean
from week3.router import latency
from week3.lab.paired import SEEDS, MEASURED
from .common import Trial, OUT, run_grid, read


@lru_cache(None)
def timings():
    return {(r["case"], int(r["turn"]) - 1): r for r in read(OUT / "timing_ms.csv")}


class Keyed(Trial):
    def decide(self, state, prev):
        ms = float(timings()[state.task.case, len(state.status)][self.router])
        old = self.opt
        self.opt = replace(old, router_ms=ms)
        try:
            return super().decide(state, prev)
        finally:
            self.opt = old


def run(job):
    router, seed, policy, mode = job
    cls = Trial if mode == "median" else Keyed
    clock = cls(900, seed, policy, router, latency(router, True))
    row = clock.evaluate()
    assert all(x.routing_s == 0.008 for x in clock.released if x.retry)
    observed = [x.routing_s * 1000 for x in clock.released if not x.retry]
    if mode == "median":
        assert abs(fmean(observed) - row["ms"]) < 1e-7
    else:
        row["ms"] = fmean(observed)
    return dict(mode=mode, **row)


def grid(mode):
    routers = (
        MEASURED if mode == "median" else tuple(m for m in MEASURED if m != "routefm")
    )
    return run_grid(
        "e3_" + mode + ".csv",
        run,
        product(routers, SEEDS, ("expected", "cluster"), [mode]),
    )


if __name__ == "__main__":
    grid("median")
    grid("keyed")

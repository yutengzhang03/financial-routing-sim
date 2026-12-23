"""Factorial ablation of the two interference terms, without changing service."""

from itertools import product
from math import isclose
from week3.lab.paired import SEEDS
from .common import Trial, NAMES, run_grid

ROUTERS = ("decider12", "routefm")
RATES = (450, 900)


def split(cfg, i, detail):
    model = NAMES[i][0]
    r, _, _, prompt, speed = detail[model]
    # external.impact truncates the union of active + waiting to limit-1.
    peers = min(r.load(), cfg.limit(model) - 1)
    _, hit, _, _, prefill, _ = detail[i]
    p = cfg.regenerate
    warm = peers * prefill
    cold = peers * prompt / speed
    full = detail["effects"][i]
    # Cold regeneration changes prefill only. The decode term repeats.
    pre = warm + p * cold
    dec = full - pre
    assert dec >= -1e-9 and isclose(pre + dec, full, abs_tol=1e-12)
    first = (full - p * peers * hit / speed) / (1 + p)
    assert isclose(first, warm + dec / (1 + p), abs_tol=1e-9)
    return pre, max(0.0, dec), first


class Partial(Trial):
    def select(self, state, prev, viable, first, retry, detail):
        component = {"prefill": 0, "decode": 1}[self.method]

        def cost(p):
            delta = split(self.cfg, p.first, detail)[component]
            return p.expected(first, retry) + delta, -p.p_final

        return min(viable, key=cost)


def run(job):
    router, rate, seed, method = job
    return Partial(rate, seed, method, router).evaluate()


if __name__ == "__main__":
    run_grid("e2_runs.csv", run, product(ROUTERS, RATES, SEEDS, ("prefill", "decode")))

"""Compare one content-only policy and five cluster policies without modifying W2/3."""

from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import lru_cache
from itertools import product
from pathlib import Path
from statistics import fmean
import csv, json, sys, os, math
from defense.common import Trial, percentile, BANK

HERE = Path(__file__).parent
OUT = HERE / "results"
ROUTERS = ("word", "nb", "char", "forest", "distil", "bge", "routefm", "decider12")
POLICIES = ("direct", "queue", "wait", "expected", "cluster", "boost")


@lru_cache(None)
def load(name):
    data = json.loads((OUT / (name + ".json")).read_text())
    r = {
        (k, i): (tuple(prob), None if scores is None else tuple(scores), float(ms))
        for k, i, prob, scores, ms in data["turns"]
    }
    assert set(r) == {(k, i) for k, v in BANK.items() for i in range(len(v))}
    assert all(
        abs(sum(p) - 1) < 1e-6 and min(p) >= 0 and m > 0 and (s is None or len(s) == 10)
        for p, s, m in r.values()
    )
    return r


class Replay(Trial):
    def __init__(self, rate, seed, policy, router, unit=False):
        super().__init__(rate, seed, "expected" if policy == "direct" else policy)
        self.router = router
        self.unit = unit
        self.source = load(router)
        self.forecaster = lambda _, k, i, sig: self.source[k, i][:2]
        self.opt = replace(
            self.opt,
            router=router,
            target=0.95,
            predict_queue=policy != "direct",
            predict_cache=policy != "direct",
        )

    def decide(self, state, prev):
        # 8 ms dispatch for all cases; each actual prediction adds its measured delay.
        ms = 8.0 + (
            0 if self.unit else self.source[state.task.case, len(state.status)][2]
        )
        self.opt = replace(self.opt, router_ms=ms)
        return super().decide(state, prev)


def run(job):
    name, rate, seed, policy, unit = job
    if policy not in POLICIES and policy != "rule":
        raise ValueError(policy)
    c = (
        Trial(rate, seed, "rule")
        if name == "none"
        else Replay(rate, seed, policy, name, unit)
    )
    r = c.evaluate(check_archive=False)
    calls = c.released
    for field, seq in [
        ("ttft", [x.first - x.arrival + x.transfer + x.routing_s for x in calls]),
        ("ttlt", [x.end - x.arrival + x.transfer + x.routing_s for x in calls]),
    ]:
        r[field] = fmean(seq)
        r[field + "_p95"] = percentile(seq, 0.95)
    assert math.isclose(r["ttlt"] * len(calls), r["seconds"] * r["n"], rel_tol=1e-9)
    r["ms"] = fmean(x.routing_s * 1000 for x in calls if not x.retry)
    r.update(policy=policy, timing="uniform" if unit else "observed")
    return r


def grid(names, tag, unit=False):
    jobs = [
        (name, q, z, pol, unit)
        for name in names
        for pol in (
            ("rule",) if name == "none" else (("direct", "boost") if unit else POLICIES)
        )
        for q, z in product((450, 800, 900), range(301, 306))
    ]
    with ProcessPoolExecutor(max_workers=int(os.environ.get("JOBS", 5))) as pool, (
        OUT / (tag + ".csv")
    ).open("w") as fp:
        for i, r in enumerate(pool.map(run, jobs)):
            if not i:
                w = csv.DictWriter(fp, fieldnames=list(r))
                w.writeheader()
            w.writerow(r)
            fp.flush()
            if (i + 1) % 15 == 0:
                print(
                    i + 1,
                    len(jobs),
                    r["router"],
                    r["policy"],
                    round(r["seconds"], 3),
                    flush=True,
                )


if __name__ == "__main__":
    grid(sys.argv[2:], sys.argv[1], sys.argv[1].startswith("uniform"))

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
from statistics import fmean
import csv
import math
import os

from week1.engine import percentile
from week2.predict.engine import OnlineClock, Options, check_capacity
from week2.predict.solver import HIGH_ACTIONS
from week3.lab.baselines import path_probability
from week3.lab.ideal import (
    IdealClock,
    BANK,
    DEFAULT_MIX,
    HORIZON,
    config,
    stream_hash,
    workload,
)
from week3.lab.paired import LAB_TARGET
from week3.alpha.policy import choose_dynamic
from week3 import alpha

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results"
ARCHIVE = Path(alpha.__file__).resolve().parent / "results"
NAMES = tuple(a.name for a in HIGH_ACTIONS)
RULE = {"lookup": "L/off", "math": "M/high", "ratio": "H/high"}


def read(path):
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write(name, rows):
    rows = list(rows)
    assert rows
    OUT.mkdir(exist_ok=True)
    path = OUT / name
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


@lru_cache(None)
def archive(policy):
    data = {}
    for r in read(ARCHIVE / (policy + ".csv")):
        if r["dataset"] != "dialogue":
            continue
        k = (round(60 * float(r["rate"])), int(r["seed"]), r["router"])
        assert k not in data
        data[k] = r
    assert len(data) == 120
    return data


def run_grid(name, runner, jobs):
    jobs = list(jobs)
    rows = []
    with ProcessPoolExecutor(
        max_workers=int(os.environ.get("DEFENSE_WORKERS", "4"))
    ) as pool:
        for i, r in enumerate(pool.map(runner, jobs), 1):
            rows.append(r)
            if i % 5 == 0 or i == len(jobs):
                print(name, i, "/", len(jobs), flush=True)
    write(name, rows)
    return rows


class Trial(IdealClock):
    """Identical W3 scheduling and paired random draws, with extra read-only counters."""

    def __init__(self, rate, seed, policy, router="none", ms=8.0, cards=None):
        cfg = config(HORIZON)
        if cards is not None:
            cfg = replace(cfg, cards=cards)
        check_capacity(cfg)
        static = router == "none"
        opt = Options(
            router="simulated" if static else router,
            router_ms=ms,
            target=0.0 if static else LAB_TARGET / 100,
            external_weight=float(policy in ("cluster", "boost", "prefill", "decode")),
        )
        OnlineClock.__init__(self, cfg, opt, seed, False, True)
        # Keep the common execution machinery, but do not query any router for
        # static choices. The flat belief never participates in select().
        if static:
            self.forecaster = lambda *args: ((1 / 3,) * 3, None)
        self.method = policy
        self.router = router
        self.rate = rate
        self.ticks = 0
        self.generated = 0

    def finish(self, r, t, cut=False):
        phase = r.phase
        if phase["decode"] and not cut:
            self.ticks += phase["span"]
            self.generated += phase["span"] * len(phase["decode"])
        super().finish(r, t, cut)

    def select(self, state, prev, viable, first, retry, detail):
        if self.router == "none":
            name = self.method
            if name == "rule":
                name = RULE[BANK[state.task.case][len(state.status)]["signal"]]
            # Missing or unavailable actions fail the audit instead of falling back.
            return next(p for p in viable if NAMES[p.first] == name)
        if self.method == "boost":
            return choose_dynamic("boost", self.limits, viable, first, retry, detail)[0]
        return super().select(state, prev, viable, first, retry, detail)

    def evaluate(self, *, check_archive=True):
        tasks = workload(self.rate, self.seed, HORIZON, DEFAULT_MIX)
        self.run([(t, [t]) for t in tasks])
        histories = [self.sessions[t.id].history for t in tasks]
        last = [h[-1] for h in histories]
        assert all(x.end is not None and x.next is None for x in last)
        n = len(tasks)
        times = [x.end - t.arrival for t, x in zip(tasks, last)]
        calls = self.released
        counts = Counter(NAMES[x.action_id] for x in calls if not x.retry)
        steps = counts.total()
        assert steps == sum(len(BANK[t.case]) for t in tasks)
        assert all(x.model == NAMES[x.action_id][0] for x in calls)
        assert self.generated == sum(x.output - 1 for x in calls)
        if self.router == "none":
            for h, t in zip(histories, tasks):
                for x in h:
                    target = (
                        RULE[BANK[t.case][x.turn]["signal"]]
                        if self.method == "rule"
                        else self.method
                    )
                    assert NAMES[x.action_id] == target
        snapshot = dict(
            policy=self.method,
            router=self.router,
            rate=self.rate / 60,
            seed=self.seed,
            cards="/".join(map(str, self.cfg.cards)),
            ms=self.opt.router_ms,
            stream=stream_hash(tasks),
            n=n,
            steps=steps,
            calls=len(calls),
            retry_hash=sha256(
                repr(sorted((x.task, x.turn) for x in calls if x.retry)).encode()
            ).hexdigest(),
            accuracy=fmean(x.correct for x in last),
            expected_accuracy=fmean(
                path_probability(BANK[t.case], [x.action_id for x in h if not x.retry])
                for t, h in zip(tasks, histories)
            ),
            seconds=fmean(times),
            p95=percentile(times, 0.95),
            wait=sum(x.start - x.arrival for x in calls) / n,
            late=sum(x.end > HORIZON for x in last),
            tokens=sum(x.output for x in calls) / n,
            hit=sum(x.cached for x in calls) / sum(x.prompt for x in calls),
            batch=self.generated / self.ticks,
            route_s=sum(x.routing_s for x in calls) / n,
            switches=sum(x.switch for x in calls) / n,
            fallback=self.counters["infeasible"],
            **{
                m: sum(v for k, v in counts.items() if k.startswith(m)) / steps
                for m in "HML"
            },
            **{name: counts[name] for name in NAMES}
        )
        if not check_archive:
            return snapshot
        ref = archive("expected")[
            self.rate, self.seed, self.router if self.router != "none" else "luna"
        ]
        for key in ("stream", "n", "steps", "calls"):
            assert str(snapshot[key]) == ref[key], key
        if (
            self.router != "none"
            and self.opt.router_ms == 8
            and self.method in ("cluster", "expected", "boost")
        ):
            saved = archive(self.method)[self.rate, self.seed, self.router]
            for key in ("accuracy", "seconds", "p95", "wait", "tokens", "H", "M", "L"):
                assert math.isclose(
                    snapshot[key], float(saved[key]), abs_tol=1e-9, rel_tol=0
                ), (key, snapshot[key], saved[key])
        return snapshot

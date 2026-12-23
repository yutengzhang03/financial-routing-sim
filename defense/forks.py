"""Paired local intervention on 100 eligible first attempts from the full policy."""

from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product
import pickle
import os
from random import Random

from week2.predict.engine import Routed
from week2.switch.engine import Clock, Replica
from week3.lab.branch import EventSequence
from week3.lab.paired import SEEDS
from .common import Trial, NAMES, write
from .e2 import ROUTERS, RATES, split


def key(call):
    return call.task, call.turn


class Probe(Trial):
    def __init__(self, rate, seed, router, targets=None):
        super().__init__(rate, seed, "cluster", router)
        self.serial = EventSequence()
        self.targets = targets
        self.eligible = {}
        self.snapshots = {}

    def select(self, state, prev, viable, first, retry, detail):
        chosen = super().select(state, prev, viable, first, retry, detail)
        marker = (state.task.id, len(state.status))
        if len(viable) > 1 and (self.targets is None or marker in self.targets):
            i = chosen.first
            r = detail[NAMES[i][0]][0]
            self.eligible[marker] = (
                len(viable),
                i,
                r.index,
                split(self.cfg, i, detail)[2],
            )
        return chosen

    def submit(self, t, replica, item):
        if (
            self.targets
            and isinstance(item, Routed)
            and not item.retry
            and key(item) in self.targets
        ):
            r = replica or min(self.pools[item.model], key=Replica.load)
            deadline = None
            if r.phase:
                deadline = next(
                    when for when, s, _, _ in self.events if s == r.phase["serial"]
                )
            # Preserve identity of a pending cache entry and requests in r.phase.
            self.snapshots[key(item)] = (
                t,
                deadline,
                len(self.released),
                pickle.dumps((r, item), protocol=5),
            )
        super().submit(t, replica, item)


class Isolated(Clock):
    def successor(self, c, now):
        return None


def branch(cfg, snapshot, future, admit):
    now, deadline, _, data = snapshot
    # Only deserialize the in-memory checkpoint made by this very process.
    r, item = pickle.loads(data)
    clock = Isolated(cfg, 64, True)
    clock.serial = EventSequence()
    clock.pools = {r.model: [r]}
    if deadline is not None:
        r.phase["serial"] = clock.push(deadline, r)
    peers = tuple(r.active) + tuple(r.waiting)
    if admit:
        clock.submit(now, r, item)
    for c in future:
        job = replace(
            c,
            next=None,
            processed=0,
            generated=0,
            cached=0,
            start=None,
            first=None,
            end=None,
        )
        clock.push(c.arrival, r, job)
    clock.run([])
    assert all(p.end is not None for p in peers)
    return [p.end for p in peers]


def measure(job):
    router, rate, seed = job
    base = Probe(rate, seed, router)
    stats = base.evaluate()
    # Preselect by eligibility and keys alone. No correctness or cost filter.
    targets = Random((rate << 32) + seed + 1729).sample(sorted(base.eligible), 5)
    rep = Probe(rate, seed, router, set(targets))
    replayed = rep.evaluate()
    assert stats == replayed
    assert set(rep.snapshots) == set(targets)
    out = []
    for marker in targets:
        viable, i, forecast_rep, pred = base.eligible[marker]
        snap = rep.snapshots[marker]
        t, _, n, data = snap
        r, item = pickle.loads(data)
        actual = rep.released[n]
        assert (r.index, key(actual), actual.action_id) == (actual.replica, marker, i)
        # Freeze exogenous first questions at their original placement/time.
        # Exclude later endogenous followups in both arms to isolate local impact.
        future = [
            c
            for c in rep.released[n + 1 :]
            if c.turn == 0
            and not c.retry
            and (c.model, c.replica) == (r.model, r.index)
        ]
        ends = branch(rep.cfg, snap, future, True)
        withheld = branch(rep.cfg, snap, future, False)
        deltas = [x - y for x, y in zip(ends, withheld, strict=True)]
        delta = sum(deltas[: len(r.active)])
        prior_total = sum(deltas)
        no_future = sum(
            x - y
            for x, y in zip(
                branch(rep.cfg, snap, [], True)[: len(r.active)],
                branch(rep.cfg, snap, [], False)[: len(r.active)],
                strict=True,
            )
        )
        out.append(
            dict(
                router=router,
                rate=rate / 60,
                seed=seed,
                task=marker[0],
                turn=marker[1] + 1,
                at=t,
                action=NAMES[i],
                choices=viable,
                predicted_replica=forecast_rep,
                replica=r.index,
                peers=len(r.active),
                waiting=len(r.waiting),
                future=len(future),
                predicted=pred,
                actual=delta,
                error=pred - delta,
                isolated=no_future,
                including_waiting=prior_total,
            )
        )
    return out


if __name__ == "__main__":
    with ProcessPoolExecutor(int(os.environ.get("DEFENSE_WORKERS", "4"))) as pool:
        rows = []
        for group in pool.map(measure, product(ROUTERS, RATES, SEEDS)):
            rows += group
            print("forks", len(rows), flush=True)
    write("e2_forks.csv", rows)

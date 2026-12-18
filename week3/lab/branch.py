"""Exhaustive one-decision interventions under identical future exogenous arrivals."""

from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product
import pickle
from random import Random
from week2.predict.engine import ACTIONS
from .ideal import IdealClock, HORIZON, RATES, SEEDS, workload, DEFAULT_MIX, BANK
from .calibrate import write

SAMPLE = 20
POLICIES = ("expected", "cluster")


class EventSequence:
    """Same tie order as itertools.count(), with a portable checkpoint state."""

    def __init__(self):
        self.next_id = 0

    def __next__(self):
        current = self.next_id
        self.next_id += 1
        return current


class Completed(Exception):
    pass


class Replay(IdealClock):
    def __init__(self, method, seed, horizon, targets):
        super().__init__(method, seed, horizon)
        self.serial = EventSequence()
        self.targets = targets
        self.serial_event = 0
        self.markers = {}
        self.intervene = {}
        self.force = None
        self.target_wait = 0.0
        self.records = []

    def __getstate__(self):
        # Only live sessions influence the future. Recreate the per-dialogue
        # outcome RNG lazily, using the exact number of consumed random draws.
        data = vars(self).copy()
        data.update(
            records=[],
            released=[],
            intervene={},
            markers={},
            targets=set(),
            sessions={
                k: replace(s, outcome_rng=None)
                for k, s in self.sessions.items()
                if s.history[-1].end is None
            },
        )
        return data

    def decide(self, state, prev):
        if state.outcome_rng is None:
            state.outcome_rng = Random((self.seed << 32) + state.task.id)
            for _ in range(6 * len(state.status)):
                state.outcome_rng.random()
        return super().decide(state, prev)

    def select(self, state, prev, viable, first, retry, detail):
        key = (state.task.id, len(state.status))
        if self.force and self.force[0] == key:
            return next(p for p in viable if p.first == self.force[1])
        plan = super().select(state, prev, viable, first, retry, detail)
        if key in self.targets:
            self.markers.setdefault(self.serial_event, []).append(
                (key, plan.first, tuple(p.first for p in viable))
            )
        return plan

    def successor(self, c, now):
        if self.force and (c.task, c.turn) == self.force[0]:
            self.target_wait += c.start - c.arrival
            if c.retry or not self.sessions[c.task].flagged:
                raise Completed(c.end)
        return super().successor(c, now)

    def submit(self, *args):
        self.before("submit", args)
        super().submit(*args)

    def finish(self, *args, **kwargs):
        if kwargs:
            raise ValueError("Only complete replays are supported")
        self.before("finish", args)
        super().finish(*args)

    def before(self, method, args):
        self.serial_event += 1
        if self.serial_event not in self.intervene:
            return
        # The triggering event has just been popped, but has not mutated the
        # replica or consumed draws. Preserve heap, serials, caches and batches.
        start = args[0] if method == "submit" else args[1]
        checkpoint = pickle.dumps((self, args), protocol=5)
        for key, chosen, actions in self.intervene[self.serial_event]:
            durations = {}
            waits = {}
            for i in actions:
                branch, trigger = pickle.loads(checkpoint)
                branch.force = (key, i)
                try:
                    getattr(branch, method)(*trigger)
                    branch.run([])
                except Completed as end:
                    durations[i] = end.args[0] - start
                    waits[i] = branch.target_wait
                else:
                    raise AssertionError("Forced decision was not reached")
            best = min(durations, key=durations.get)
            loss = durations[chosen] - durations[best]
            self.records.append(
                dict(
                    task=key[0],
                    turn=key[1],
                    start=start,
                    choices=len(actions),
                    chosen=ACTIONS[chosen].name,
                    best=ACTIONS[best].name,
                    actual=durations[chosen],
                    oracle=durations[best],
                    regret=loss,
                    hit=int(loss < 1e-8),
                    chosen_wait=waits[chosen],
                    minimum_wait=min(waits.values()),
                    wait_gap=waits[chosen] - min(waits.values()),
                    wait_hit=int(waits[chosen] - min(waits.values()) < 1e-8),
                    fastest_wait=waits[best],
                    **{
                        "wait_" + a.name: waits.get(i, "")
                        for i, a in enumerate(ACTIONS)
                    },
                    **{a.name: durations.get(i, "") for i, a in enumerate(ACTIONS)}
                )
            )


def trial(job):
    method, rate, seed, size, horizon = job
    tasks = workload(rate, seed, horizon, DEFAULT_MIX)
    universe = [(t.id, j) for t in tasks for j in range(len(BANK[t.case]))]
    targets = set(
        Random((rate << 32) + seed + 1729).sample(universe, min(size, len(universe)))
    )
    plans = [(t, [t]) for t in tasks]
    a = Replay(method, seed, horizon, targets)
    a.run(plans)
    markers = a.markers
    baseline = {(c.task, c.turn): c for c in a.released if not c.retry}
    b = Replay(method, seed, horizon, set())
    b.intervene = markers
    b.run(plans)
    assert len(b.records) == len(targets)
    out = []
    for row in b.records:
        key = row["task"], row["turn"]
        c = baseline[key]
        last = c.next if c.next and c.next.retry else c
        wait = c.start - c.arrival
        if last is not c:
            wait += last.start - last.arrival
        assert abs(wait - row["chosen_wait"]) < 1e-8
        assert ACTIONS[c.action_id].name == row["chosen"]
        assert abs(last.end - row["start"] - row["actual"]) < 1e-8
        out.append(
            dict(
                method=method,
                rate=rate,
                seed=seed,
                population=len(universe),
                difficulty=BANK[tasks[c.task].case][c.turn]["difficulty"],
                retry=int(last.retry),
                **row
            )
        )
    return out


def main():
    jobs = product(POLICIES, RATES, SEEDS, [SAMPLE], [HORIZON])
    out = []
    with ProcessPoolExecutor(6) as pool:
        for n, rows in enumerate(pool.map(trial, jobs), 1):
            out.extend(rows)
            print(n, len(out), sum(r["choices"] for r in out), flush=True)
    write("ideal_branches.csv", out)


if __name__ == "__main__":
    main()

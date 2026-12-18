"""Finite-source users. Follow-up decisions occur at submission, not at the previous EOS."""

from collections import Counter
from dataclasses import dataclass
from random import Random
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from week2.baseline.day3 import CASES
from week2.baseline.day4 import TTL
from week2.baseline.replay import Task
from week2.predict.engine import OnlineClock, Session, check_capacity
from week2.switch.mix import DEFAULT_MIX, GROUPS
from week2.switch.policy import BANK
from .paired import config, options
from .calibrate import write


@dataclass(frozen=True)
class Pace:
    read_wpm: float = 238.0
    type_wpm: float = 52.0
    words_per_token: float = 0.75
    think_s: float = 20.0
    idle_s: float = 60.0

    def __post_init__(self):
        if (
            min(self.read_wpm, self.type_wpm, self.words_per_token) <= 0
            or min(self.idle_s, self.think_s) < 0
        ):
            raise ValueError("Invalid user pace")


@dataclass
class Person:
    user: int
    rng: Random
    speed: float
    seq: int = 0
    completed: int = 0
    active: bool = False


@dataclass
class Start:
    person: Person
    typing: float
    thinking: float
    idle: float
    task: Task


@dataclass
class Next:
    prev: object


@dataclass
class Record:
    start: Start
    paused: float = 0.0
    reading: float = 0.0
    thinking: float = 0.0
    typing: float = 0.0


class HumanClock(OnlineClock):
    def __init__(self, cfg, opt, seed, pace, warmup, stop, mix=DEFAULT_MIX):
        check_capacity(cfg)
        super().__init__(cfg, opt, seed, False, True)
        self.tasks = []
        self.mix = mix
        self.pace = pace
        self.warmup = warmup
        self.stop = stop
        self.records = {}
        self.totals = Counter()
        self.arrivals = []

    def compose(self, who, k, t):
        # Measure only the user's question, not the document or serialized history.
        tokens = int(CASES[k, "H"][t]["question"])
        typing = (
            tokens * self.pace.words_per_token * 60 / (self.pace.type_wpm * who.speed)
        )
        thinking = self.pace.think_s * who.rng.lognormvariate(-0.125, 0.5)
        return typing, thinking

    # The standard lab experiment keeps a constant population. The W3 demo
    # may inject a schedule for temporary absences, in simulated seconds.
    offline_time = None

    def start_task(self, who, at, first=False):
        assert not who.active
        grp = who.rng.choices(range(3), weights=self.mix)[0]
        k = who.rng.choice(GROUPS[grp])
        typing, thinking = self.compose(who, k, 0)
        idle = 0 if first else self.pace.idle_s * who.rng.expovariate(1)
        when = at + idle + typing + thinking
        if self.offline_time:
            when += self.offline_time(who.user, at, when, self.warmup, self.stop)
        if when >= self.stop:
            return
        tid = who.seq * 65536 + who.user
        task = Task(tid, k, "H", when)
        who.seq += 1
        self.push(when, None, Start(who, typing, thinking, idle, task))

    def submit(self, t, replica, item):
        if isinstance(item, Start):
            who = item.person
            assert not who.active
            who.active = True
            task = item.task
            self.tasks.append(task)
            self.records[task.id] = Record(
                item, typing=item.typing, thinking=item.thinking
            )
            self.sessions[task.id] = Session(
                task,
                Random((self.seed << 32) + task.id),
                Random(((self.seed + 10000) << 32) + task.id),
                [],
                [],
            )
            if self.warmup <= t < self.stop:
                self.arrivals.append((who.user, t, task.id, task.case))
            return super().submit(t, None, task)
        if isinstance(item, Next):
            c = item.prev
            r = self.pools[c.model][c.replica]
            # One idle prefix slot per replica. New cache entries may have replaced it.
            alive = r.cache and r.cache[0] is c and t - c.end < TTL
            c.reuse_age = t - c.end if alive else float("inf")
            child = super().successor(c, t)
            if child is None:
                raise RuntimeError("Missing follow-up")
            if child.shared and alive:
                r.cache = (child, c.end, child.shared)
            self.push(
                t + child.routing_s + child.transfer, None if child.switch else r, child
            )
            return
        if self.warmup <= t < self.stop:
            self.totals["calls"] += 1
            self.totals["retries"] += int(item.retry)
            self.totals["turns"] += int(not item.retry)
        super().submit(t, replica, item)

    def successor(self, c, now):
        # Defer choosing the next action until human work has elapsed.
        state = self.sessions[c.task]
        rec = self.records[c.task]
        who = rec.start.person
        review = not c.retry and state.flagged
        read = (
            c.visible
            * self.pace.words_per_token
            * 60
            / (self.pace.read_wpm * who.speed)
        )
        if review:
            read = min(5.0, read)
        rec.reading += read
        if self.warmup <= now < self.stop:
            self.totals["responses"] += 1
            self.totals["system_turn"] += now - c.arrival + c.transfer + c.routing_s
            self.totals["queue_turn"] += c.start - c.arrival
        if review or c.turn + 1 < len(BANK[state.task.case]):
            typing, thinking = (
                (0.0, 0.0) if review else self.compose(who, state.task.case, c.turn + 1)
            )
            rec.typing += typing
            rec.thinking += thinking
            if self.cfg.cache and not review and not c.retry:
                self.pools[c.model][c.replica].cache = (c, now, 0)
            ready = now + read + typing + thinking
            if self.offline_time:
                pause = self.offline_time(who.user, now, ready, self.warmup, self.stop)
                rec.paused += pause
                ready += pause
            self.push(ready, None, Next(c))
        else:
            # Count completions in real time and score the entire arrival cohort separately.
            if self.warmup <= now < self.stop:
                self.totals["done"] += 1
                who.completed += 1
            if state.task.arrival >= self.warmup:
                calls = state.history
                machine = sum(
                    v.end - v.arrival + v.transfer + v.routing_s for v in calls
                )
                elapsed = now - state.task.arrival
                assert (
                    abs(
                        elapsed
                        - machine
                        - rec.paused
                        - (rec.reading - read)
                        - (rec.typing - rec.start.typing)
                        - (rec.thinking - rec.start.thinking)
                    )
                    < 1e-5
                )
                self.totals.update(
                    dict(
                        n=1,
                        correct=int(c.correct),
                        machine=machine,
                        dialogue=elapsed,
                        read=rec.reading,
                        type=rec.typing,
                        think=rec.thinking,
                        idle=rec.start.idle,
                        steps=len(calls),
                        cached=sum(v.cached for v in calls),
                        prompt=sum(v.prompt for v in calls),
                        queued=sum(v.start - v.arrival for v in calls),
                    )
                )
            who.active = False
            del self.records[c.task], self.sessions[c.task]
            self.start_task(who, now + read)
        return None

    def experiment(self, n):
        if not 1 <= n <= 65536 or not 0 <= self.warmup < self.stop:
            raise ValueError("invalid population/window")
        self.users = []
        for uid in range(n):
            rng = Random((self.seed << 32) + uid + 2**79)
            who = Person(uid, rng, rng.uniform(0.8, 1.2))
            self.users.append(who)
            self.start_task(who, rng.uniform(0, min(240.0, self.warmup)), True)
        self.run([])
        a = self.totals
        dt = self.stop - self.warmup
        assert a["n"] == len(self.arrivals) and not self.records and not self.sessions
        if not a["n"] or not a["responses"]:
            return dict(users=n, rate=a["n"] / dt, call_rate=a["calls"] / dt, n=a["n"])
        q = sum(
            max(0, min(self.stop, c.start) - max(self.warmup, c.arrival))
            for c in self.released
        )
        return dict(
            users=n,
            rate=a["n"] / dt,
            turn_rate=a["turns"] / dt,
            call_rate=a["calls"] / dt,
            completed_rate=a["done"] / dt,
            cycle=n * dt / a["n"],
            n=a["n"],
            queue=q / dt,
            turn_wait=a["queue_turn"] / a["responses"],
            turn_latency=a["system_turn"] / a["responses"],
            accuracy=a["correct"] / a["n"],
            cache=a["cached"] / a["prompt"],
            **{
                k: a[k] / a["n"]
                for k in (
                    "machine",
                    "queued",
                    "dialogue",
                    "read",
                    "type",
                    "think",
                    "idle",
                    "steps",
                )
            }
        )


PACES = {
    "normal": Pace(),
    "fast": Pace(300, 65, 0.75, 10, 30),
    "careful": Pace(180, 40, 0.75, 35, 120),
}


def run(job):
    method, mode, pop, pace, seed = job
    clock = HumanClock(
        config(1500), options(method, mode), seed, PACES[pace], 600, 1500
    )
    return dict(router=method, mode=mode, pace=pace, seed=seed, **clock.experiment(pop))


def main():
    # Fixed 800 as a reference; larger head counts are synthetic stress scenarios.
    seeds = range(401, 404)
    jobs = list(
        product(
            ["decider12", "luna"],
            ["original", "calibrated", "combined"],
            [800, 2400, 4000, 5600],
            ["normal"],
            seeds,
        )
    )
    jobs += list(
        product(["decider12"], ["combined"], [800, 4000], ["fast", "careful"], seeds)
    )
    with ProcessPoolExecutor(4) as pool:
        rows = []
        for i, row in enumerate(pool.map(run, jobs), 1):
            rows.append(row)
            if i % 3 == 0:
                print(
                    i,
                    len(jobs),
                    row["router"],
                    row["mode"],
                    row["users"],
                    row["pace"],
                    round(row["rate"], 2),
                    flush=True,
                )
                write("people.csv", rows)


if __name__ == "__main__":
    main()


def interactive(cfg, opt, people, pace, seed, mix, warmup, *, offline_time=None):
    clock = HumanClock(cfg, opt, seed, PACES[pace], warmup, cfg.horizon, mix)
    clock.offline_time = offline_time
    return interactive_payload(clock, people)


def interactive_payload(clock, people):
    cfg = clock.cfg
    metrics = clock.experiment(people)
    # Compact event indices for the web client. Preserve user-keyed RNG throughout execution.
    indices = {task.id: i for i, task in enumerate(clock.tasks)}
    calls = [c for c in clock.released if c.arrival < cfg.horizon]
    totals = [0.0] * len(clock.tasks)
    for c in calls:
        c.task = indices[c.task]
        if c.end > cfg.horizon:
            if c.start > cfg.horizon:
                c.start = None
            c.end = None
        else:
            totals[c.task] += c.end - c.arrival + c.routing_s + c.transfer
    return clock.tasks, calls, metrics, totals

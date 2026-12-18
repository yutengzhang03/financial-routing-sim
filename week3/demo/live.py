"""W3 event clocks for per-decision alpha replay, independent of the UI clock."""

from random import Random
from week2.predict.engine import OnlineClock, Session, check_capacity
from .traffic import dialogue_stream, offline_time
from week2.switch.pressure import Feedback
from week3.alpha.policy import choose_dynamic
from week3.lab.people import HumanClock, PACES, interactive_payload


class Decisions:
    def __init__(self, *args, mode):
        super().__init__(*args)
        self.mode = mode
        self.trace = []

    def submit(self, t, replica, item):
        # First prompts and follow-ups after human reading/typing.
        self.at = t
        super().submit(t, replica, item)

    def successor(self, c, now):
        # Immediate follow-ups in open and fixed-concurrency workloads.
        self.at = now
        return super().successor(c, now)

    def select(self, state, prev, viable, first, retry, detail):
        plan, alpha, _, _ = choose_dynamic(
            self.mode, self.limits, viable, first, retry, detail
        )
        # Regeneration reuses the chosen plan and never enters select().
        if self.at <= self.cfg.horizon:
            self.trace.append((round(self.at * 1e6), alpha))
        return plan


class PeopleReplay(Decisions, HumanClock):
    pass


class TrafficReplay(Decisions, OnlineClock):
    def begin(self, task):
        state = Session(
            task,
            Random((self.seed << 32) + task.id),
            Random(((self.seed + 10000) << 32) + task.id),
            [],
            [],
        )
        self.sessions[task.id] = state
        return state.history, task


class ConcurrencyReplay(Feedback, TrafficReplay):
    pass


def dynamic_run(cfg, opt, users, seed, mix, warmup, fixed, pace, mode, wave=False):
    if pace:
        clock = PeopleReplay(
            cfg, opt, seed, PACES[pace], warmup, cfg.horizon, mix, mode=mode
        )
        if wave:
            clock.offline_time = offline_time
        return (*interactive_payload(clock, users), clock.trace)

    check_capacity(cfg)
    cls = ConcurrencyReplay if fixed else TrafficReplay
    clock = cls(cfg, opt, seed, False, False, mode=mode)
    if fixed:
        plans, calls = clock.start(users, seed, mix)
        tasks = [t for t, _ in plans]
    else:
        tasks = dialogue_stream(users, seed, cfg, mix, warmup, wave)
        for task in tasks:
            clock.begin(task)
        clock.run([(t, [t]) for t in tasks])
        calls = clock.released

    done = [c for c in calls if c.end is not None and c.next is None]
    correct = sum(c.correct for c in done)
    metrics = dict(
        tasks=len(tasks),
        complete=len(done),
        correct=correct,
        accuracy=correct / len(done) if done else None,
        mean_s=(
            sum(c.end - tasks[c.task].arrival for c in done) / len(done)
            if done
            else None
        ),
        steps=len(clock.trace),
        retries=sum(c.retry for c in calls),
        pending=len(tasks) - len(done),
        waiting=sum(c.start is None for c in calls),
    )
    return tasks, calls, metrics, None, clock.trace

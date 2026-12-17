"""Closed-loop stress test. No queue feedback is passed to the workload sampler."""

from random import Random
from week2.baseline.replay import Task
from .engine import Clock
from .policy import chain
from .mix import GROUPS, validate
from .conversation import generate as make_dialogue

RAMP = 30
NEW = object()


def case_source(seed, mix):
    """Shuffle stratified blocks. One random sequence for all routing policies."""
    mix = validate(mix)
    rng = Random(seed + 81200)
    block = [k for k, n in enumerate(mix) for _ in range(n)]
    while True:
        rng.shuffle(block)
        for group in block:
            yield rng.choice(GROUPS[group])


class Feedback:
    def start(self, users, seed, mix, cases=None):
        self.mix = validate(mix)
        self.cases = cases if cases is not None else case_source(seed, mix)
        self.plans = []
        self.seed = seed
        for i in range(users):
            self.push(i * RAMP / users, None, NEW)
        self.run([])
        return self.plans, self.released

    def submit(self, t, replica, item):
        if item is not NEW:
            return super().submit(t, replica, item)
        if t >= self.cutoff:
            return
        task = Task(len(self.plans), next(self.cases), "H", t)
        if self.cfg.synthetic:
            task = make_dialogue(task, self.seed, self.mix)
        history, first = self.begin(task)
        self.plans.append((task, history))
        super().submit(t, None, first)

    def successor(self, c, now):
        child = super().successor(c, now)
        if child is None and now < self.cutoff:
            self.push(now, None, NEW)
        return child


class RuleLoad(Feedback, Clock):
    def begin(self, task):
        calls = chain(task, self.seed, self.cfg, self.cfg.layout)
        return calls, calls[0]


def pressure(cfg, users, seed, mix, opt=None):
    from week2.predict.engine import OnlineClock, Session, check_capacity

    check_capacity(cfg)
    if opt is None:
        clock = RuleLoad(cfg, 64, False)
    else:

        class PredictLoad(Feedback, OnlineClock):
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

        clock = PredictLoad(cfg, opt, seed, False, False)
    if opt is not None and opt.router.startswith("pilot-"):
        from week3.pilot import case_source as matched

        return clock.start(users, seed, mix, matched(seed))
    return clock.start(users, seed, mix)


def replay_data(cfg, users, seed, mix, opt=None):
    plans, calls = pressure(cfg, users, seed, mix, opt)
    tasks = [t for t, _ in plans]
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
        steps=sum(not c.retry for c in calls),
        retries=sum(c.retry for c in calls),
        pending=len(tasks) - len(done),
        waiting=sum(c.start is None for c in calls),
    )
    return tasks, plans, calls, metrics


def load_mode(params):
    fixed = params.get("fixed", False)
    if type(fixed) is not bool:
        raise ValueError("请指定有效的请求模式")
    return fixed

"""Continuous console session. The finite experiment remains a separate snapshot."""

import heapq
from collections import defaultdict
from dataclasses import replace
from random import Random

from week2.switch.pressure import NEW, RAMP, case_source
from week2.switch.policy import steps_for
from week3.lab import people
from .config import MODELS, validate, replica_map
from .engine import OpenClock, ClosedClock, ReaderClock, router_options, stream
from .report import series_rows, step_detail

HISTORY = 150
CHUNK = 30
LEAD = 4  # allows the schematic return rails to start before the next frame


class Track:
    def decide(self, state, prev):
        if prev is None:
            self.jobs[state.task.id] = (self.sequence, state.task, [])
            self.sequence += 1
        return super().decide(state, prev)

    def successor(self, call, now):
        child = super().successor(call, now)
        # ReaderClock keeps its session while the user reads or types.
        if child is None and not isinstance(self, ReaderClock):
            self.sessions.pop(call.task, None)
        return child


class Open(Track, OpenClock):
    pass


class Fixed(Track, ClosedClock):
    pass


class Readers(Track, ReaderClock):
    pass


class PlanCount:
    """Feedback needs a monotone ID, not an unbounded list of old plans."""

    n = 0

    def __len__(self):
        return self.n

    def append(self, _):
        self.n += 1


class Live:
    """Run inside engine.environment, in one isolated worker per viewing session."""

    def __init__(self, c):
        cfg = validate(c)
        self.c = c
        self.w = c["warmup"]
        self.duration = cfg.horizon - self.w
        self.cfg = cfg
        self.mapping = replica_map(c)
        self.until = self.cycle = self.scheduled = self.seq = 0
        opt = router_options(c)
        seed = c["seed"]
        mix = tuple(c["mix"])
        if c["flow"] == "people":
            clock = Readers(
                cfg, opt, seed, people.PACES[c["pace"]], self.w, float("inf"), mix
            )
        else:
            clock = (Fixed if c["flow"] == "fixed" else Open)(
                cfg, opt, seed, False, True
            )
        self.clock = clock
        clock.configure(c)
        clock.jobs = {}
        clock.sequence = 0
        clock.cfg = clock.base_config = replace(cfg, horizon=float("inf"))
        clock.sec = {m: defaultdict(lambda: [0, 0, 0, 0]) for m in MODELS}
        if isinstance(clock, Fixed):
            clock.mix = mix
            clock.cases = case_source(seed, mix)
            clock.plans = PlanCount()
            for i in range(c["parallel"]):
                clock.push(i * RAMP / c["parallel"], None, NEW)
        if isinstance(clock, Readers):
            for uid in range(c["people"]):
                rng = Random((seed << 32) + uid + 2**79)
                person = people.Person(uid, rng, rng.uniform(0.8, 1.2))
                clock.start_task(person, rng.uniform(0, min(240.0, self.w)), True)

    def schedule_arrivals(self, stop):
        # Only arrivals repeat their rate pattern. Use the archive's first draw,
        # then independent seeds, globally unique IDs, and no further warm-up.
        clock = self.clock
        while self.scheduled < stop:
            cfg = (
                self.cfg if not self.cycle else replace(self.cfg, horizon=self.duration)
            )
            c = (
                self.c
                if not self.cycle
                else dict(self.c, warmup=0, seed=self.c["seed"] + self.cycle)
            )
            for task in stream(c, cfg):
                t = replace(task, id=self.seq, arrival=task.arrival + self.scheduled)
                clock.push(t.arrival, None, t)
                self.seq += 1
            self.scheduled += cfg.horizon
            self.cycle += 1

    def advance(self, until):
        clock = self.clock
        stop = self.w + until + LEAD
        if isinstance(clock, Open):
            self.schedule_arrivals(stop)
        # Unlike Clock.run a page boundary never finalizes a decode phase.
        clock.decisions = 0
        while clock.events and clock.events[0][0] < stop:
            t, serial, r, item = heapq.heappop(clock.events)
            if item is not None:
                if isinstance(clock, Open) and r is None and hasattr(item, "case"):
                    clock.begin(item)
                clock.submit(t, r, item)
            elif r.phase and r.phase["serial"] == serial:
                clock.finish(r, t)
        for x in clock.released:
            clock.jobs[x.task][2].append(x)
        clock.released.clear()
        if isinstance(clock, Readers):
            clock.arrivals.clear()
            clock.tasks.clear()
        self.until = until
        # Leave an extra page for trace requests in flight on slow clients.
        keep = self.w + until - HISTORY - CHUNK
        for tid, (_, _, calls) in list(clock.jobs.items()):
            if (
                tid not in clock.sessions
                and calls
                and calls[-1].end is not None
                and calls[-1].end < keep
            ):
                del clock.jobs[tid]
        for sec in clock.sec.values():
            for stamp in list(sec):
                if stamp < keep:
                    del sec[stamp]

    def trace(self, i):
        for uid, t, calls in self.clock.jobs.values():
            if uid == i:
                steps = steps_for(t)
                return dict(
                    id=i,
                    case=t.case,
                    steps=[
                        step_detail(x, steps, self.mapping, self.w)
                        for x in calls
                        if x.end is not None
                    ],
                )
        raise ValueError("该请求已离开实况窗口")

    def snapshot(self):
        clock = self.clock
        base = max(0, self.until - HISTORY)
        origin = self.w + base
        size = self.until - base
        samples = [{m: [0] * 7 for m in MODELS} for _ in range(size)]
        alphas = [[] for _ in samples]
        counts = [0] * size
        events = []
        rows = []
        for tid, (uid, t, calls) in clock.jobs.items():
            if not calls:
                continue
            done = tid not in clock.sessions
            end = calls[-1].end if done else None
            if end is not None and end < origin:
                continue
            idx = int(t.arrival) - origin
            if 0 <= idx < size:
                counts[idx] += 1
            for j, x in enumerate(calls):
                m = x.model
                when = int(x.arrival) - origin
                at = int(x.arrival - x.routing_s - x.transfer) - origin
                if x.decision and 0 <= at < size:
                    alphas[at].append(x.decision["alpha"])
                if 0 <= when < size:
                    row = samples[when][m]
                    for k, v in enumerate(
                        (1, x.cached, x.prompt, int(x.switch), int(x.retry)), 2
                    ):
                        row[k] += v
                finish = x.end if x.end is not None else float("inf")
                start = x.start if x.start is not None else float("inf")
                if finish < origin:
                    continue
                for slot, lo, hi in ((0, start, finish), (1, x.arrival, start)):
                    if lo < origin + size:
                        samples[max(0, int(lo) - origin)][m][slot] += 1
                    if hi < origin + size:
                        samples[max(0, int(hi) - origin)][m][slot] -= 1
                events.append(
                    [
                        uid,
                        MODELS.index(m),
                        x.replica,
                        round(x.arrival - self.w, 4),
                        None if x.start is None else round(x.start - self.w, 4),
                        None if x.end is None else round(x.end - self.w, 4),
                        x.action_id,
                        int(x.retry),
                        int(x.switch),
                        j,
                    ]
                )
            title = (
                getattr(t, "topic", None) or t.case.split("_", 1)[-1].split("/page")[0]
            )
            rows.append(
                [
                    uid,
                    title,
                    round(t.arrival - self.w, 4),
                    round(end - self.w, 4) if done else None,
                    (
                        round(
                            sum(
                                x.end - x.arrival + x.transfer + x.routing_s
                                for x in calls
                            ),
                            4,
                        )
                        if done
                        else None
                    ),
                    round(sum(x.start - x.arrival for x in calls), 4) if done else None,
                    int(calls[-1].correct) if done else None,
                    len(steps_for(t)),
                    "".join(x.model for x in calls),
                    sum(x.retry for x in calls),
                    sum(x.switch for x in calls),
                    sum(x.output for x in calls if x.end is not None),
                    sum(x.cached for x in calls),
                ]
            )
        series = series_rows(samples, rows, counts, alphas, clock, origin, base)
        return dict(
            offset=base,
            series=series,
            tasks=rows,
            events=sorted(events, key=lambda x: x[3]),
        )


def serve(pipe, c):
    """Own all patched timing profiles in the child; stop when the client disappears."""
    from .engine import environment
    from .report import encode
    import traceback
    import signal

    signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        with environment(c):
            live = Live(c)
            while pipe.poll(300):
                op, value = pipe.recv()
                if op == "trace":
                    try:
                        result = live.trace(value)
                    except ValueError as error:
                        result = dict(error=str(error))
                elif op == "ping":
                    result = {}
                else:
                    target = 90 if not live.until else live.until + CHUNK
                    live.advance(target)
                    result = live.snapshot()
                pipe.send_bytes(encode(result))
    except (EOFError, BrokenPipeError, ConnectionResetError):
        pass
    except Exception:
        traceback.print_exc()
        pipe.send_bytes(encode(dict(error="连续仿真未完成，请检查本机服务日志")))
    finally:
        pipe.close()

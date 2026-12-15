"""Event-driven decode-first batching for the W2 switching experiment."""

import heapq
import itertools
import math
from collections import deque
from functools import lru_cache
from statistics import fmean

from demo.three_tier import step_time
from week1.engine import percentile
from week1.profiles import decode_tps
from week1_batch.service import state_bytes
from week2.day4 import PREFIX_SLOT, TTL
from week2.replay import profiles
from .policy import chain

PROFILES = profiles()


@lru_cache(maxsize=65536)
def decode_time(model, batch, context):
    if model == "L":
        return step_time(PROFILES[model], [], [context] * batch)["decode_s"]
    return batch / decode_tps(PROFILES[model], batch, context)


class Replica:
    def __init__(self, model, index):
        self.model = model
        self.index = index
        self.profile = PROFILES[model]
        self.waiting = deque()
        self.active = []
        self.cache = None
        self.busy = 0.0
        self.phase = None

    def load(self):
        return len(self.waiting) + len(self.active)


class Clock:
    def __init__(self, cfg, span):
        self.cfg = cfg
        self.span = span
        self.events = []
        self.serial = itertools.count()
        self.pools = {m: [Replica(m, i) for i in range(n)] for m, n in cfg.layout.items()}
        self.released = []

    def push(self, now, replica, call=None):
        # A new serial invalidates an earlier speculative decode boundary.
        serial = next(self.serial)
        heapq.heappush(self.events, (now, serial, replica, call))
        return serial

    def submit(self, t, replica, c):
        if replica is None:
            replica = min(self.pools[c.model], key=Replica.load)
        c.replica = replica.index
        c.arrival = t
        self.released.append(c)
        replica.waiting.append(c)
        phase = replica.phase
        if phase is None:
            self.schedule(replica, t)
        elif phase["span"] > 1 and len(replica.active) < self.cfg.concurrency:
            # New arrivals can join at the next single-token boundary.
            ticks = max(1, math.ceil((t - phase["start"]) / phase["tick"]))
            if ticks < phase["span"]:
                phase["span"] = ticks
                phase["serial"] = self.push(phase["start"] + ticks * phase["tick"], replica)

    def schedule(self, r, t):
        if t >= self.cfg.horizon or not (r.waiting or r.active):
            return
        prefill = []
        decode = []
        left = self.cfg.batch
        for c in r.active:
            if c.processed == c.prompt:
                decode.append(c)
                left -= 1
        for c in r.active:
            if c.processed < c.prompt and left:
                count = min(left, c.prompt - c.processed)
                prefill.append((c, count))
                left -= count
        while left and r.waiting and len(r.active) < self.cfg.concurrency:
            c = r.waiting.popleft()
            if r.cache and r.cache[0] is c and t - r.cache[1] <= TTL:
                c.cached = c.processed = r.cache[2]
                r.cache = None
            c.start = t
            r.active.append(c)
            count = min(left, c.prompt - c.processed)
            prefill.append((c, count))
            left -= count
        # Every supported job fits even if all 16 slots hold the largest context.
        # Coalesce pure decode only; stop at the earliest possible completion.
        span = 1
        if not prefill:
            span = min(self.span, min(c.output - c.generated for c in decode))
        tick = sum(n for _, n in prefill) / r.profile["prefill_tokens_per_second"]
        if decode:
            context = sum(c.prompt + c.generated for c in decode) / len(decode)
            tick += decode_time(r.model, len(decode), context + (span - 1) / 2)
        r.phase = dict(
            start=t,
            tick=tick,
            span=span,
            prefill=prefill,
            decode=decode,
            serial=self.push(t + tick * span, r),
        )

    def finish(self, r, t, cut=False):
        p = r.phase
        elapsed = t - p["start"]
        r.busy += elapsed
        span = int(elapsed / p["tick"]) if cut else p["span"]
        if not cut:
            for c, n in p["prefill"]:
                c.processed += n
                if c.processed == c.prompt:
                    c.first = t
                    c.generated = 1
        for c in p["decode"]:
            c.generated += span
        if cut:
            return
        r.phase = None
        for c in r.active.copy():
            if c.generated != c.output:
                continue
            c.end = t
            r.active.remove(c)
            child = c.next
            if not child:
                continue
            if child.shared:
                length = min(c.prompt, child.prompt - 1, child.shared) // 16 * 16
                if length and state_bytes(r.profile, length, 16) <= PREFIX_SLOT:
                    r.cache = (child, t, length)
            self.push(t + child.transfer, None if child.switch else r, child)
        self.schedule(r, t)

    def run(self, plans):
        for task, calls in plans:
            self.push(task.arrival, None, calls[0])
        while self.events:
            t, serial, r, c = heapq.heappop(self.events)
            if t > self.cfg.horizon:
                break
            if c is not None:
                self.submit(t, r, c)
            elif r.phase and r.phase["serial"] == serial:
                self.finish(r, t)
        for pool in self.pools.values():
            for r in pool:
                if r.phase:
                    self.finish(r, self.cfg.horizon, cut=True)


def simulate(tasks, seed, cfg, *, span=64, trace=False):
    layout = cfg.layout
    if not tasks or not 1 <= cfg.concurrency <= cfg.batch or span < 1:
        raise ValueError("Invalid workload or scheduler limits")
    plans = [(t, chain(t, seed, cfg, layout)) for t in tasks]
    largest = {m: 0 for m in layout}
    for _, calls in plans:
        for c in calls:
            largest[c.model] = max(largest[c.model], c.prompt + c.output)
    for m, n in largest.items():
        p = PROFILES[m]
        if (
            n
            and cfg.concurrency * state_bytes(p, n, 16) + (PREFIX_SLOT if cfg.cache else 0)
            > p["kv_budget_bytes"]
        ):
            raise ValueError("本组参数超出状态显存预算，请降低并发或输入长度")
    clock = Clock(cfg, span)
    clock.run(plans)
    calls = clock.released
    n = len(tasks)
    finished = [(t, cs[-1]) for t, cs in plans if cs[-1].end is not None]
    latency = [c.end - t.arrival for t, c in finished]
    correct = sum(c.correct for t, c in finished)
    mature = sum(t.arrival + cfg.deadline <= cfg.horizon for t in tasks)
    due = [
        c
        for t, c in finished
        if t.arrival + cfg.deadline <= cfg.horizon and c.end <= t.arrival + cfg.deadline
    ]
    met = sum(c.correct for c in due)
    waits = [(c.start if c.start is not None else cfg.horizon) - c.arrival for c in calls]
    first = [cs[0].first - t.arrival for t, cs in plans if cs[0].first is not None]
    switches = [c for c in calls if c.switch]
    busy = sum(r.busy * r.profile["gpus"] for pool in clock.pools.values() for r in pool)
    result = dict(
        tasks=n,
        complete=len(finished),
        pending=n - len(finished),
        correct=correct,
        mature=mature,
        ontime=len(due),
        met=met,
        accuracy=correct / len(finished) if finished else None,
        coverage=len(finished) / n,
        ontime_rate=len(due) / mature if mature else None,
        good_rate=met / mature if mature else None,
        throughput=len(finished) / cfg.horizon,
        goodput=correct / cfg.horizon,
        mean_s=fmean(latency) if latency else None,
        p95_s=percentile(latency, 0.95),
        ttft_p95_s=percentile(first, 0.95),
        ttft_coverage=len(first) / n,
        wait_per_offered_s=sum(waits) / n,
        waiting=sum(c.start is None for c in calls),
        calls=len(calls),
        switches=len(switches),
        retries=sum(c.retry for c in calls),
        switch_prefill=sum(c.processed for c in switches),
        transfer_s=sum(c.transfer for c in switches),
        cached=sum(c.cached for c in calls),
        prefill=sum(c.processed - c.cached for c in calls),
        generated=sum(c.generated for c in calls),
        gpu_s=busy,
        gpu_s_per_correct=busy / correct if correct else None,
        inherited_errors=sum(c.inherited and c.end is not None for c in calls),
        offered_accuracy=sum(cs[-1].correct for t, cs in plans) / n,
    )
    assert met <= correct <= len(finished) <= n and met <= len(due) <= mature
    assert all(not c.cached for c in switches)
    if trace:
        return result, plans, calls
    return result

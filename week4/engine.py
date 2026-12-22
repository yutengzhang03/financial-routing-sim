"""One isolated process per experiment. No external model calls."""

from contextlib import contextmanager
from dataclasses import replace
from random import Random

from week2 import lengths
import week2.predict.engine as pe
import week2.switch.engine as se
from week2.switch.pressure import Feedback, NEW
from week2.switch.conversation import incoming
from week2.switch.policy import steps_for, BANK
from week2.predict.solver import choices, choose
from week3.lab import external, people
from week3.lab.ideal import IdealClock
from week3.demo.live import TrafficReplay
from week3.alpha.policy import choose_dynamic
from week3.router import latency
from .config import (
    MODELS,
    PROFILES,
    NAMES,
    GIB,
    decode_time,
    check,
    groups,
    replica_map,
)


def adjusted_decode(m, spec):
    """Preserve the W3 batch/context curve, or interpolate measured step times."""
    table = [(b, b / tps) for b, tps in spec["curve"]]
    factor = (1 / decode_time(m, 1, 2048)) / spec["decode"]
    if factor == 1 and not table:
        return lambda b, n: decode_time(m, b, n)

    def evaluate(b, n):
        if not table:
            return factor * decode_time(m, b, n)
        step = table[-1][1]
        for (a, x), (d, y) in zip(table, table[1:]):
            if b <= d:
                step = x + (y - x) * (b - a) / (d - a)
                break
        return step * decode_time(m, b, n) / decode_time(m, b, 2048)

    return evaluate


def profile(m, p):
    return dict(
        PROFILES[m],
        prefill_tokens_per_second=p["prefill"],
        gpus=p["size"],
        kv_budget_bytes=int(p["kv"] * GIB),
        step=adjusted_decode(m, p),
        slots=p["limit"],
    )


@contextmanager
def environment(c):
    # These aliases are process-local. The HTTP server never imports a worker's
    # settings. Restore them for deterministic tests and sequential CLI batches.
    devices = groups(c)
    mapping = replica_map(c)
    profiles = {
        m: profile(m, devices[mapping[m][0] if mapping[m] else 0]["pools"][m])
        for m in MODELS
    }

    def decode(m, b, n):
        return profiles[m]["step"](b, n)

    def service(action, prompt, output, batch):
        # The W2 cache key omits the device. Bypass that cache for mixed runs.
        n = output - 1
        return n * decode(NAMES[action][0], batch, prompt + 1 + max(n - 1, 0) / 2)

    def scale(pair):
        return pair[0], round(pair[1] * c["thinking"] / 100)

    def forecast(*args):
        return scale(lengths.forecast(*args))

    def sample(*args):
        return scale(lengths.sample(*args))

    changes = [
        (pe, "forecast", forecast),
        (pe, "sample", sample),
        (
            pe,
            "max_context",
            lambda cfg: lengths.max_context(cfg)
            + round(lengths.MAX_THINKING * (c["thinking"] / 100 - 1)),
        ),
    ]
    if c.get("extra"):
        changes.append((pe, "service", service))
    for lib in (pe, se):
        changes.append((lib, "PROFILES", profiles))
    for lib in (pe, se, external):
        changes.append((lib, "decode_time", decode))
    for lib in (pe, se, people):
        changes.append((lib, "TTL", c["ttl"]))
    old = [(o, k, getattr(o, k)) for o, k, x in changes]
    pe.service.cache_clear()
    try:
        for o, k, x in changes:
            setattr(o, k, x)
        yield
    finally:
        for o, k, x in old:
            setattr(o, k, x)
        pe.service.cache_clear()


def stream(c, cfg):
    seed = c["seed"]
    mix = tuple(c["mix"])
    if c["flow"] == "steady":
        return incoming(c["rate"] * 60, seed, cfg.horizon, mix, cfg.synthetic)
    segments = [(s["rate"], s["seconds"]) for s in c["steps"]]
    segments.insert(0, (segments[0][0], c["warmup"]))
    tasks = incoming(60, seed, sum(r * t for r, t in segments), mix, cfg.synthetic)
    offset = index = at = 0
    for rate, span in segments:
        boundary = offset + rate * span
        while index < len(tasks) and tasks[index].arrival < boundary:
            task = tasks[index]
            tasks[index] = replace(task, arrival=at + (task.arrival - offset) / rate)
            index += 1
        offset = boundary
        at += span
    assert index == len(tasks)
    return tasks


def round4(x):
    return round(x, 5)


class Record:
    def configure(self, c):
        self.settings = c
        self.mixed = bool(c.get("extra"))
        if self.mixed:
            devices = groups(c)
            for m, indices in replica_map(c).items():
                profiles = {j: profile(m, devices[j]["pools"][m]) for j in set(indices)}
                for replica, j in zip(self.pools[m], indices, strict=True):
                    replica.profile = profiles[j]
                    replica.device = j
                    replica.pending = 0
        self.base_config = self.cfg
        self.method = c["method"]
        self.available = tuple(i for i in self.available if NAMES[i] in c["enabled"])
        if c["router"] == "custom":
            self.forecaster = lambda name, k, j, s: (
                (1 / 3,) * 3,
                tuple(c["custom"][k][j]),
            )
        self.sec = {m: [[0, 0, 0, 0] for _ in range(self.cfg.horizon)] for m in MODELS}
        self.decisions = 0

    def finish(self, r, t, cut=False):
        # Count tokens when the corresponding service quantum completes.
        phase = r.phase
        if phase["start"] < self.cfg.horizon and not cut:
            b = len(phase["decode"])
            span = phase["span"]
            if t < self.cfg.horizon:
                row = self.sec[r.model][int(t)]
                row[0] += sum(v for _, v in phase["prefill"])
                row[1] += sum(c.processed + v == c.prompt for c, v in phase["prefill"])
            if b:
                # Split coalesced decode spans at second boundaries.
                start = phase["start"]
                taken = 0
                for second in range(int(start), min(int(t) + 1, self.cfg.horizon)):
                    upto = (
                        span
                        if second == int(t)
                        else min(span, int((second + 1 - start) / phase["tick"]))
                    )
                    target = self.sec[r.model][second]
                    target[1] += (upto - taken) * b
                    target[2] += (upto - taken) * b
                    target[3] += upto - taken
                    taken = upto
        super().finish(r, t, cut)

    def lengths_for(self, task, turn):
        # Sampling is keyed to the turn, never the action or the outcome.
        def value(key, salt, default):
            rows = self.settings[key]
            if not rows:
                return default
            rng = Random((self.seed << 80) + (task << 12) + turn * 2 + salt)
            lo, hi, _ = rng.choices(rows, [r[2] for r in rows])[0]
            return rng.randint(lo, hi)

        base = self.base_config
        return replace(
            base,
            prompt=value("inputBands", 0, base.prompt),
            visible=value("answerBands", 1, base.visible),
        )

    def make_call(self, state, prev, turn, i, retry, correct, inherited):
        if retry and (self.settings["inputBands"] or self.settings["answerBands"]):
            self.cfg = self.lengths_for(state.task.id, turn)
        return super().make_call(state, prev, turn, i, retry, correct, inherited)

    def schedule(self, r, t):
        if not getattr(self, "mixed", False):
            return super().schedule(r, t)
        # The inherited continuous batcher reads the profile of the executing
        # replica. Bind only for this synchronous step in the isolated worker.
        m = r.model
        old, limit = se.PROFILES[m], self.limits[m]
        se.PROFILES[m] = r.profile
        self.limits[m] = r.profile["slots"]
        try:
            return super().schedule(r, t)
        finally:
            se.PROFILES[m], self.limits[m] = old, limit

    def submit(self, t, replica, item):
        if not (getattr(self, "mixed", False) and isinstance(item, pe.Routed)):
            return super().submit(t, replica, item)
        if not item.retry:
            replica = self.pools[item.model][item.replica]
            replica.pending -= 1
        if replica is None:
            # Regeneration on a different model has no sticky replica.
            replica = self.best_replica(
                self.pools[item.model], item.prompt, item.estimated_tokens
            )
        limit = self.limits[item.model]
        self.limits[item.model] = replica.profile["slots"]
        try:
            return super().submit(t, replica, item)
        finally:
            self.limits[item.model] = limit

    @staticmethod
    def best_replica(pool, prompt, expected):
        # Mixed groups only. Compare physical replicas before the existing
        # quality filter / objective. Never use sampled outputs or future turns.
        def score(r):
            p = r.profile
            n = r.load() + r.pending + 1
            b = min(n, p["slots"])
            seconds = prompt / p["prefill_tokens_per_second"] + max(
                0, expected - 1
            ) * p["step"](b, prompt + expected / 2)
            return seconds * n / b, n, r.index

        return min(pool, key=score)

    def decide(self, state, prev):
        if self.settings["inputBands"] or self.settings["answerBands"]:
            self.cfg = self.lengths_for(state.task.id, len(state.status))
        if not self.mixed:
            call = super().decide(state, prev)
            call.decision = self.last
            return call
        # Pick a physical replica for each model first. Same-model continuations
        # retain the previous replica, which owns the cached prefix.
        pools, limits, cfg = self.pools, self.limits, self.cfg
        self.limits = limits.copy()
        self.pools = pools.copy()
        turn = len(state.status)
        expected = lengths.expected_answer(cfg, self.seed, state.task.id, turn)
        targets = {}
        original_profiles = pe.PROFILES.copy()
        for m, pool in pools.items():
            if not pool:
                continue
            if prev and m == prev.model:
                r = pool[prev.replica]
            else:
                prompt = lengths.prompt_length(
                    cfg, state.task.case, m, turn, state.history_tokens
                )
                r = self.best_replica(pool, prompt, expected)
                self.pools[m] = [r]
            targets[m] = r
            pe.PROFILES[m] = r.profile
            self.limits[m] = r.profile["slots"]
        self.cfg = replace(cfg, concurrency=tuple(self.limits[m] for m in MODELS))
        try:
            call = super().decide(state, prev)
            call.decision = self.last
            selected = targets[call.model]
            selected.pending += 1
            call.replica = selected.index
            return call
        finally:
            self.pools, self.limits, self.cfg = pools, limits, cfg
            pe.PROFILES.update(original_profiles)

    def select(self, state, prev, viable, first, retry, detail):
        self.decisions += 1
        check(self.decisions <= 120000, "调用量过大，请缩短时长或减小并发")
        opt, cfg = self.opt, self.cfg
        turn = len(state.status)
        step = steps_for(state.task)[turn]
        scores = None
        if self.forecaster:
            _, scores = self.forecaster(
                opt.router, state.task.case, turn, step["signal"]
            )
            if opt.calibrate:
                from week3.lab.calibrate import calibrated

                scores = calibrated(opt.router, state.task.case, turn)
        plans, _ = choices(
            state.belief,
            0.0,
            cfg.detection,
            cfg.false_alarm,
            cfg.correlation,
            self.available,
            opt.target,
            cfg.revised,
            cfg.regenerate,
            cfg.tuned,
            cfg.refined,
            cfg.optimized,
            scores,
        )
        a = 0.0
        if self.method == "cluster":
            if self.settings["dynamic"]:
                selected, a, _, _ = choose_dynamic(
                    "boost", self.limits, viable, first, retry, detail
                )
            else:
                a = self.settings["alpha"]
                selected = min(
                    viable,
                    key=lambda p: (
                        p.expected(first, retry) + a * detail["effects"][p.first],
                        -p.p_final,
                    ),
                )
        elif self.method == "strong":
            selected = next(p for p in plans if NAMES[p.first] == "H/max")
        elif self.method == "rule":
            name = {"lookup": "L/off", "math": "M/high", "ratio": "H/high"}[
                step["signal"]
            ]
            selected = next(
                (p for p in plans if NAMES[p.first] == name), None
            ) or choose(viable, first, retry)
        elif self.method == "all10":
            selected = Random((self.seed << 96) + (state.task.id << 12) + turn).choice(
                plans
            )
        elif self.method == "expected":
            selected = choose(viable, first, retry)
        else:
            selected = IdealClock.select(
                self, state, prev, viable, first, retry, detail
            )
        # Compact by default; expand only the selected task in the trace inspector.
        options = []
        for p in plans:
            i = p.first
            _, cached, w, transfer, prefill, dec = detail[i]
            replica, _, batch, _, _ = detail[NAMES[i][0]]
            duration = p.expected(first, retry)
            impact = detail["effects"][i]
            options.append(
                [
                    i,
                    round4(p.p_final),
                    p in viable,
                    round4(duration),
                    round4(impact),
                    round4(duration + a * impact),
                    round4(w),
                    round4(prefill),
                    round4(dec),
                    round4(transfer),
                    cached,
                    replica.index,
                    len(replica.waiting),
                    replica.load(),
                    batch,
                    getattr(replica, "device", 0),
                ]
            )
        self.last = dict(
            alpha=round4(a),
            options=options,
            belief=None if scores is not None else state.belief,
            fallback=not any(p.p_final + 1e-12 >= opt.target for p in plans),
            signal=step["signal"],
        )
        return selected


class OpenClock(Record, pe.OnlineClock):
    begin = TrafficReplay.begin


class ClosedClock(Feedback, OpenClock):
    def submit(self, t, replica, item):
        if item is NEW and t >= self.cfg.horizon:
            return
        super().submit(t, replica, item)


class ReaderClock(Record, people.HumanClock):
    pass


def router_options(c):
    source = c["router"]
    return pe.Options(
        router=source if source != "custom" else "simulated",
        reliability=0.9,
        calibrate=c["calibrate"],
        target=c["target"] / 100,
        external_weight=1.0,
        router_ms=(
            latency(source, True)
            if c["historical"] and source not in ("custom", "simulated")
            else 8.0
        ),
    )


def execute(c, cfg):
    seed = c["seed"]
    mix = tuple(c["mix"])
    opt = router_options(c)
    if c["flow"] == "people":
        clock = ReaderClock(
            cfg, opt, seed, people.PACES[c["pace"]], c["warmup"], cfg.horizon, mix
        )
        clock.configure(c)
        clock.experiment(c["people"])
        tasks = clock.tasks
    else:
        fixed = c["flow"] == "fixed"
        clock = (ClosedClock if fixed else OpenClock)(cfg, opt, seed, False, True)
        clock.configure(c)
        if fixed:
            plans, _ = clock.start(c["parallel"], seed, mix)
            tasks = [t for t, _ in plans]
        else:
            tasks = stream(c, cfg)
            for task in tasks:
                clock.begin(task)
            clock.run([(t, [t]) for t in tasks])
    return tasks, clock

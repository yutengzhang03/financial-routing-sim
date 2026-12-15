"""Online predicted and ideal-probability policies on the shared W2 clock."""

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from random import Random
from statistics import fmean

from week1_batch.service import state_bytes
from week2.day4 import PREFIXES, PREFIX_SLOT, TTL
from week2.day3 import CASES
from week2.switch.engine import Clock, Replica, PROFILES, decode_time
from week2.switch.policy import BANK, Call, Config
from .solver import ACTIONS, VISIBLE, posterior, choices, choose


@dataclass(frozen=True)
class Options:
    target: float = 0.95
    reliability: float = 0.80
    ideal: bool = False
    predict_queue: bool = True
    predict_cache: bool = True
    router_ms: float = 8.0
    six_only: bool = False


@dataclass(slots=True)
class Routed(Call):
    action_id: int = -1
    routing_s: float = 0.0
    decision: dict | None = None


@dataclass(slots=True)
class Session:
    task: object
    outcome_rng: Random
    signal_rng: Random
    status: list
    history: list
    last_risk: float = 0.0
    backup: int | None = None
    flagged: bool = False
    backup_correct: bool = False
    next_risk: float = 0.0


@lru_cache(maxsize=32)
def available_actions(cards, six_only):
    return tuple(
        i
        for i, a in enumerate(ACTIONS)
        if cards["HML".index(a.model)]
        and (
            not six_only
            or a.level in ("on_short", "on_long", "low", "high")
            or (a.model == "H" and a.level == "off")
        )
    )


@lru_cache(maxsize=32768)
def service(i, prompt, visible, batch):
    a = ACTIONS[i]
    n = a.tokens + visible - 1
    return n * decode_time(a.model, batch, prompt + 1 + max(n - 1, 0) / 2)


def transfer(cfg, prompt):
    return cfg.transfer_ms / 1000 + prompt * 4 / 1e9


def shared_length(cfg, prev, a, case, turn, prompt):
    if not cfg.cache or not prev or prev.retry or ACTIONS[prev.action_id] != a:
        return 0
    shared = PREFIXES[a.model, case, turn + 1]
    if cfg.prompt or cfg.visible:
        shared = max(0, prompt - max(32, prev.visible + 16))
    length = min(prev.prompt, prompt - 1, shared) // 16 * 16
    return length if state_bytes(PROFILES[a.model], length, 16) <= PREFIX_SLOT else 0


def costs(pools, cfg, opt, prev, case, turn, available):
    """Snapshot forecast, with no access to output draws, reference answers or future steps."""
    first = [float("inf")] * len(ACTIONS)
    retry = [float("inf")] * len(ACTIONS)
    detail = {}
    dispatch = opt.router_ms / 1000
    for m, pool in pools.items():
        if not pool:
            continue
        sticky = prev and m == prev.model
        replica = pool[prev.replica] if sticky else min(pool, key=Replica.load)
        count = replica.load()
        batch = min(cfg.concurrency, count + 1) if opt.predict_queue else 1
        prompt = cfg.prompt or int(CASES[case, m][turn]["input"])
        visible = cfg.visible or VISIBLE[m]
        speed = PROFILES[m]["prefill_tokens_per_second"]
        # One occupied slot frees after about one average job divided by batch width.
        # Estimate from observed progress, public budgets and a small sample of waiting jobs.
        wait = 0.0
        if opt.predict_queue and count >= cfg.concurrency:
            remaining = sum(max(1, c.thinking + visible - c.generated) for c in replica.active)
            queued = len(replica.waiting)
            if queued:
                remaining += queued * (replica.waiting[0].thinking + visible)
            wait = (
                (remaining / count * decode_time(m, batch, prompt) + prompt / speed)
                * (count - batch + 1)
                / batch
            )
        detail[m] = (replica, wait, batch, prompt, visible, speed)
    for i in available:
        a = ACTIONS[i]
        replica, wait, batch, prompt, visible, speed = detail[a.model]
        cached = 0
        if opt.predict_cache and not replica.waiting and wait + dispatch < TTL:
            cached = shared_length(cfg, prev, a, case, turn, prompt)
        switch = prev is not None and a.model != prev.model
        send = transfer(cfg, prompt) if switch else 0.0
        prefill = (prompt - cached) / speed
        decode = service(i, prompt, visible, batch)
        first[i] = dispatch + wait + send + prefill + decode
        retry[i] = dispatch + wait + (prompt + 16) / speed + service(i, prompt + 16, visible, batch)
        detail[i] = (prompt, cached, wait, send, prefill, decode)
    # A retry uses a new diagnostic prompt, so its prefix is always cold.
    retry_by_pool = {
        m: [
            retry[j]
            + (
                transfer(cfg, detail[ACTIONS[j].model][3] + 16)
                if m != ACTIONS[j].model and j in available
                else 0.0
            )
            for j in range(len(ACTIONS))
        ]
        for m in detail
        if isinstance(m, str)
    }
    return first, [retry_by_pool.get(a.model, ()) for a in ACTIONS], detail


class OnlineClock(Clock):
    def __init__(self, cfg, opt, seed, details, finish_all):
        super().__init__(cfg, 64, finish_all)
        self.opt = opt
        self.seed = seed
        self.details = details
        self.sessions = {}
        self.available = available_actions(cfg.cards, opt.six_only)
        self.counters = Counter()

    def submit(self, t, replica, item):
        if isinstance(item, Routed):
            super().submit(t, replica, item)
            return
        state = self.sessions[item.id]
        first = self.decide(state, None)
        self.push(t + first.routing_s, None, first)

    def successor(self, c, now):
        state = self.sessions[c.task]
        if not c.retry and state.flagged and state.backup is not None:
            child = self.make_call(state, c, c.turn, state.backup, True, state.backup_correct, False)
        else:
            state.status.append(c.correct)
            state.last_risk = state.next_risk
            if c.turn + 1 == len(BANK[state.task.case]):
                return None
            child = self.decide(state, c)
        c.next = child
        return child

    def make_call(self, state, prev, turn, i, retry, correct, inherited):
        a = ACTIONS[i]
        row = CASES[state.task.case, a.model][turn]
        prompt = (self.cfg.prompt or int(row["input"])) + 16 * retry
        switch = prev is not None and prev.model != a.model
        shared = 0 if retry else shared_length(self.cfg, prev, a, state.task.case, turn, prompt)
        c = Routed(
            state.task.id,
            turn,
            a.model,
            a.tokens >= 400,
            retry,
            correct,
            inherited,
            prompt,
            self.cfg.visible or int(row["reference"]),
            a.tokens,
            shared,
            switch,
            transfer(self.cfg, prompt) if switch else 0.0,
            action_id=i,
            routing_s=self.opt.router_ms / 1000,
        )
        state.history.append(c)
        return c

    def decide(self, state, prev):
        task = state.task
        turn = len(state.status)
        step = BANK[task.case][turn]
        difficulty = step["difficulty"]
        inherited = any(not state.status[j] for j in step["parents"])
        opt, cfg = self.opt, self.cfg
        if opt.ideal:
            belief = tuple(float(d == difficulty) for d in range(3))
            risk = float(inherited)
        else:
            # Only this simulated sensor sees the latent class. The selector receives
            # a noisy signal, not the hidden class, dependency labels or answer.
            sensor = state.signal_rng
            observed = (
                difficulty if sensor.random() < opt.reliability else (difficulty + sensor.choice((1, 2))) % 3
            )
            belief = posterior(step["signal"], observed, opt.reliability)
            risk = round(state.last_risk, 2)
        first, retry, detail = costs(self.pools, cfg, opt, prev, task.case, turn, self.available)
        all_plans, viable = choices(
            belief, risk, cfg.detection, cfg.false_alarm, cfg.correlation, self.available, opt.target
        )
        plan = choose(viable, first, retry)
        i, j = plan.first, plan.backup
        # Draw only after choosing both actions. Same six random numbers as W2 rules.
        u, check, shared, independent, _, _ = [state.outcome_rng.random() for _ in range(6)]
        correct = not inherited and u < ACTIONS[i].success[difficulty]
        state.flagged = check < (cfg.false_alarm if correct else cfg.detection)
        state.backup = j
        if j is not None and state.flagged:
            draw = u if shared < cfg.correlation else independent
            state.backup_correct = draw < ACTIONS[j].success[difficulty]
            state.next_risk = 1 - plan.p_recovery
        elif j is not None:
            state.next_risk = 1 - plan.p_first * (1 - cfg.false_alarm) / max(1e-12, 1 - plan.trigger)
        else:
            state.next_risk = 1 - plan.p_first
        call = self.make_call(state, prev, turn, i, False, correct, inherited)
        counts = self.counters
        counts["steps"] += 1
        counts["infeasible"] += plan.p_final + 1e-12 < opt.target
        counts["predicted_correct"] += plan.p_final
        counts["predicted_s"] += plan.expected(first, retry)
        counts["cached_estimate"] += detail[i][1]
        counts["confidence"] += max(belief)
        if prev and plan.p_final + 1e-12 >= opt.target:
            stay = min(
                (p.expected(first, retry) for p in viable if ACTIONS[p.first].model == prev.model),
                default=None,
            )
            if stay is not None and call.switch:
                counts["faster_switches"] += 1
                counts["switch_gain"] += max(0.0, stay - plan.expected(first, retry))
            elif stay is None:
                counts["quality_switches"] += 1

        if self.details:

            def describe(p):
                prompt, hit, wait, send, prefill, decode = detail[p.first]
                return dict(
                    action=ACTIONS[p.first].name,
                    backup=ACTIONS[p.backup].name if p.backup is not None else None,
                    p_first=p.p_first,
                    p_final=p.p_final,
                    trigger=p.trigger,
                    recovery=p.p_recovery,
                    expected_s=p.expected(first, retry),
                    first_s=first[p.first],
                    backup_s=retry[p.first][p.backup] if p.backup is not None else 0,
                    input=prompt,
                    cache=hit,
                    wait_s=wait,
                    transfer_s=send,
                    prefill_s=prefill,
                    decode_s=decode,
                )

            candidates = []
            for k in self.available:
                group = [p for p in all_plans if p.first == k]
                possible = [p for p in group if p.p_final + 1e-12 >= opt.target]
                if not possible:
                    best = max(p.p_final for p in group)
                    possible = [p for p in group if p.p_final >= best - 1e-12]
                candidates.append(describe(choose(possible, first, retry)))
            stay_options = [
                c["expected_s"]
                for c in candidates
                if prev and c["action"].split("/")[0] == prev.model and c["p_final"] + 1e-12 >= opt.target
            ]
            stay_time = min(stay_options, default=None)
            call.decision = dict(
                **describe(plan),
                candidates=candidates,
                confidence=max(belief),
                stay_s=stay_time,
                switch_gain_s=stay_time - plan.expected(first, retry) if stay_time is not None else None,
                difficulty_weights=belief,
                inherited_risk=risk,
                previous=ACTIONS[prev.action_id].name if prev else None,
                target=opt.target,
                options=len(all_plans)
            )
        return call


def simulate(tasks, seed, opt=Options(), cfg=Config(), *, details=False, finish_all=True):
    if not tasks or not 0 < opt.target <= 1 or not 0 <= opt.reliability <= 1 or opt.router_ms < 0:
        raise ValueError("Invalid prediction parameters")
    if cfg.gap != 1 or not cfg.retry:
        raise ValueError("Predictive routing uses the frozen quality matrix with optional retries")
    if not 1 <= cfg.concurrency <= cfg.batch:
        raise ValueError("Invalid batch settings")
    for model, count in cfg.layout.items():
        if not count:
            continue
        p = PROFILES[model]
        longest = (cfg.prompt or 8192) + (cfg.visible or 512) + 800 + 16
        if (
            cfg.concurrency * state_bytes(p, longest, 16) + (PREFIX_SLOT if cfg.cache else 0)
            > p["kv_budget_bytes"]
        ):
            raise ValueError("配置超出单卡状态显存预算")
    clock = OnlineClock(cfg, opt, seed, details, finish_all)
    plans = []
    for t in tasks:
        state = Session(t, Random((seed << 32) + t.id), Random(((seed + 10000) << 32) + t.id), [], [])
        clock.sessions[t.id] = state
        plans.append((t, [t]))
    clock.run(plans)
    histories = [(t, clock.sessions[t.id].history) for t in tasks]
    finished = [(t, cs[-1]) for t, cs in histories if cs and cs[-1].end is not None and cs[-1].next is None]
    if finish_all:
        assert len(finished) == len(tasks)
    counts = clock.counters
    steps = counts["steps"]
    completed_steps = [
        c for c in clock.released if c.end is not None and (c.next is None or not c.next.retry)
    ]
    correct = sum(c.correct for _, c in finished)
    metrics = dict(
        tasks=len(tasks),
        complete=len(finished),
        correct=correct,
        accuracy=correct / len(finished) if finished else None,
        mean_s=fmean(c.end - t.arrival for t, c in finished) if finished else None,
        steps=steps,
        step_accuracy=fmean(c.correct for c in completed_steps) if completed_steps else None,
        fallback=counts["infeasible"] / steps if steps else None,
        predicted_accuracy=counts["predicted_correct"] / steps if steps else None,
        expected_s=counts["predicted_s"] / steps if steps else None,
        cache_est=counts["cached_estimate"],
        faster_switches=counts["faster_switches"],
        quality_switches=counts["quality_switches"],
        predicted_gain_s=counts["switch_gain"],
        confidence=counts["confidence"] / steps if steps else None,
        cached=sum(c.cached for c in clock.released),
        switches=sum(c.switch for c in clock.released),
        retries=sum(c.retry for c in clock.released),
        generated=sum(c.generated for c in clock.released),
        calls=len(clock.released),
    )
    return metrics, histories, clock.released

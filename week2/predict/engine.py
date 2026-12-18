"""Online predicted and ideal-probability policies on the shared W2 clock."""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from random import Random
from statistics import fmean

from week1.batch.service import state_bytes
from week2.baseline.day4 import PREFIXES, PREFIX_SLOT, TTL
from week2.lengths import (
    HIGH,
    max_context,
    budget_key,
    forecast,
    expected_answer,
    sample,
    prompt_length,
    prefix_length,
)
from week2.switch.engine import Clock, Replica, PROFILES, decode_time
from week2.switch.policy import BANK, Call, Config, steps_for
from .solver import ACTIONS, posterior, choices, choose, action_table


@dataclass(frozen=True)
class Options:
    target: float = 0.95
    reliability: float = 0.80
    ideal: bool = False
    predict_queue: bool = True
    predict_cache: bool = True
    router_ms: float = 8.0
    six_only: bool = False
    router: str = "simulated"
    calibrate: bool = False
    external_weight: float = 0.0
    # Optional online wait estimator (pool, load, capacity, original seconds).
    wait_predictor: Callable[[str, int, int, float], float] | None = None

    # Optional cost-only transform: action, batch, visible, thinking, raw seconds.
    decode_predictor: Callable[[int, int, int, int, float], float] | None = None

    # Regeneration reuses the first decision, so it only incurs W2 dispatch.
    @property
    def repeat_ms(self):
        return self.router_ms if self.router == "simulated" else 8.0


@dataclass(slots=True)
class Routed(Call):
    action_id: int = -1
    routing_s: float = 0.0
    decision: dict | None = None
    estimated_tokens: int = 0
    wait_snapshot: tuple[int, int, float, float] | None = None
    decode_snapshot: tuple[int, int, int, float, float] | None = None
    peer_prefill_s: float = 0.0
    observed: int | None = None
    # In the human loop, a follow-up is decided later than its predecessor.
    reuse_age: float = 0.0


@dataclass(slots=True)
class Session:
    task: object
    outcome_rng: Random
    signal_rng: Random
    status: list
    history: list
    history_tokens: int = 0
    belief: tuple = ()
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
def service(i, prompt, output, batch):
    a = ACTIONS[i]
    n = output - 1
    return n * decode_time(a.model, batch, prompt + 1 + max(n - 1, 0) / 2)


def transfer(cfg, prompt):
    return cfg.transfer_ms / 1000 + prompt * 4 / 1e9


def shared_length(cfg, prev, a, case, turn, prompt):
    if (
        not cfg.cache
        or not prev
        or prev.retry
        or prev.reuse_age >= TTL
        or ACTIONS[prev.action_id] != a
    ):
        return 0
    shared = PREFIXES[a.model, case, turn + 1]
    shared = prefix_length(cfg, prev, case, a.model, turn, prompt, shared)
    length = min(prev.prompt, prompt - 1, shared) // 16 * 16
    return length if state_bytes(PROFILES[a.model], length, 16) <= PREFIX_SLOT else 0


def costs(
    pools, cfg, opt, prev, case, turn, available, belief, history, requested=None
):
    """Snapshot forecast, with no access to output draws, reference answers or future steps."""
    first = [float("inf")] * len(ACTIONS)
    retry = [float("inf")] * len(ACTIONS)
    detail = {}
    if opt.external_weight:
        from week3.lab.external import impact

        detail["effects"] = {}
    dispatch = opt.router_ms / 1000
    for m, pool in pools.items():
        if not pool:
            continue
        sticky = prev and m == prev.model
        replica = pool[prev.replica] if sticky else min(pool, key=Replica.load)
        count = replica.load()
        limit = cfg.limit(m)
        batch = min(limit, count + 1) if opt.predict_queue else 1
        prompt = prompt_length(cfg, case, m, turn, history)
        speed = PROFILES[m]["prefill_tokens_per_second"]
        # One occupied slot frees after about one average job divided by batch width.
        # Estimate from observed progress, public budgets and a small sample of waiting jobs.
        wait = 0.0
        if opt.predict_queue and count >= limit:
            remaining = sum(
                max(1, c.estimated_tokens - c.generated) for c in replica.active
            )
            queued = len(replica.waiting)
            if queued:
                remaining += queued * (replica.waiting[0].estimated_tokens)
            wait = (
                (remaining / count * decode_time(m, batch, prompt) + prompt / speed)
                * (count - batch + 1)
                / batch
            )
        if opt.wait_predictor is not None:
            if not opt.predict_queue:
                raise ValueError("Wait calibration requires queue prediction")
            raw = wait
            wait = opt.wait_predictor(m, count, limit, raw)
            if not 0 <= wait < float("inf"):
                raise ValueError("Invalid wait forecast")
            detail["wait", m] = (count, limit, raw, wait)
        detail[m] = (replica, wait, batch, prompt, speed)
    for i in available:
        a = ACTIONS[i]
        replica, wait, batch, prompt, speed = detail[a.model]
        visible, thinking = forecast(
            budget_key(cfg, a.model, a.level), belief, requested or cfg.visible
        )
        cached = 0
        if (
            opt.predict_cache
            and not replica.waiting
            and wait + dispatch + (prev.reuse_age if prev else 0) < TTL
        ):
            cached = shared_length(cfg, prev, a, case, turn, prompt)
        switch = prev is not None and a.model != prev.model
        send = transfer(cfg, prompt) if switch else 0.0
        prefill = (prompt - cached) / speed
        decode = service(i, prompt, visible + thinking, batch)
        if opt.decode_predictor is not None:
            raw = decode
            decode = opt.decode_predictor(i, batch, visible, thinking, raw)
            if not 0 <= decode < float("inf"):
                raise ValueError("Invalid decode forecast")
            detail["decode", i] = (batch, visible, thinking, raw, decode)
        first[i] = dispatch + wait + send + prefill + decode
        retry_prompt = prompt + (16 if cfg.regenerate is None else 0)
        retry[i] = (
            opt.repeat_ms / 1000
            + wait
            + retry_prompt / speed
            + (decode if retry_prompt == prompt else service(i, retry_prompt, visible + thinking, batch))
        )
        detail[i] = (prompt, cached, wait, send, prefill, decode)
        if opt.external_weight:
            # User regeneration repeats the same action with cold prefill.
            first_effect = impact(
                a.model,
                replica,
                cfg.limit(a.model),
                prompt=prompt,
                new_tokens=visible + thinking,
                prefill=prefill,
            )
            repeat_effect = (
                first_effect
                + min(replica.load(), cfg.limit(a.model) - 1) * cached / speed
            )
            detail["effects"][i] = first_effect + cfg.regenerate * repeat_effect
    # Conservatively reserve a cold prefill for regenerated answers.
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
        if m in pools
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
        self.forecaster = None
        if opt.router != "simulated":
            from week3.router import forecast, available

            if (
                not available(opt.router)
                or opt.ideal
                or cfg.synthetic
                or not cfg.optimized
                or cfg.regenerate is None
            ):
                raise ValueError(
                    "离线 Router 仅支持 ConvFinQA 原题、高档优化和用户重新生成模式"
                )
            self.forecaster = forecast
        if not 0 <= opt.external_weight <= 10 or (
            opt.external_weight and (cfg.regenerate is None or not opt.predict_queue)
        ):
            raise ValueError(
                "Cluster cost needs queue prediction and user regeneration mode"
            )
        if opt.decode_predictor is not None and cfg.regenerate is None:
            raise ValueError("Decode calibration requires user regeneration mode")
        if opt.calibrate:
            from week3.study import MEASURED

            if opt.router not in MEASURED or not cfg.local:
                raise ValueError(
                    "Calibration requires a measured router, local scores and benchmark tasks"
                )
        self.counters = Counter()

    def finish(self, r, t, cut=False):
        # Diagnostic accounting only. Never feed realized times back into costs.
        if self.opt.decode_predictor is not None and not cut:
            phase = r.phase
            if phase["prefill"] and phase["decode"]:
                tokens = sum(n for _, n in phase["prefill"])
                seconds = tokens / r.profile["prefill_tokens_per_second"]
                for c in phase["decode"]:
                    c.peer_prefill_s += seconds
        super().finish(r, t, cut)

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
            child = self.make_call(
                state,
                c,
                c.turn,
                state.backup,
                True,
                state.backup_correct,
                c.inherited if self.cfg.regenerate is not None else False,
            )
        else:
            state.history_tokens += c.visible
            state.status.append(c.correct)
            state.last_risk = state.next_risk
            if c.turn + 1 == len(steps_for(state.task, BANK)):
                return None
            child = self.decide(state, c)
        c.next = child
        return child

    def make_call(self, state, prev, turn, i, retry, correct, inherited):
        a = ACTIONS[i]
        case = state.task.case
        prompt = prompt_length(
            self.cfg,
            case,
            a.model,
            turn,
            state.history_tokens,
            retry and self.cfg.regenerate is None,
        )
        visible, thinking = sample(
            self.seed,
            state.task.id,
            turn,
            retry,
            budget_key(self.cfg, a.model, a.level),
            steps_for(state.task, BANK)[turn]["difficulty"],
            self.cfg.visible,
            self.cfg.styles,
            self.cfg.extended,
        )
        switch = prev is not None and prev.model != a.model
        shared = (
            0
            if retry
            else shared_length(self.cfg, prev, a, state.task.case, turn, prompt)
        )
        c = Routed(
            state.task.id,
            turn,
            a.model,
            a.level in HIGH,
            retry,
            correct,
            inherited,
            prompt,
            visible,
            thinking,
            shared,
            switch,
            transfer(self.cfg, prompt) if switch else 0.0,
            history_tokens=state.history_tokens,
            estimated_tokens=sum(
                forecast(
                    budget_key(self.cfg, a.model, a.level),
                    state.belief,
                    expected_answer(self.cfg, self.seed, state.task.id, turn),
                )
            ),
            action_id=i,
            routing_s=(self.opt.repeat_ms if retry else self.opt.router_ms) / 1000,
        )
        state.history.append(c)
        return c

    def select(self, state, prev, viable, first, retry, detail):
        """Policy hook after quality filtering, before any outcome draw."""
        opt = self.opt
        plan = choose(viable, first, retry)
        effects = detail.get("effects", {})
        if opt.external_weight:
            original = plan
            plan = min(
                viable,
                key=lambda p: (
                    p.expected(first, retry) + opt.external_weight * effects[p.first],
                    -p.p_final,
                ),
            )
            self.counters["changed_now"] += int(plan.first != original.first)
            self.counters["external_s"] += effects[plan.first]
        return plan

    def decide(self, state, prev):
        task = state.task
        turn = len(state.status)
        step = steps_for(task, BANK)[turn]
        difficulty = step["difficulty"]
        inherited = any(not state.status[j] for j in step["parents"])
        opt, cfg = self.opt, self.cfg
        scores = None
        if self.forecaster is not None:
            belief, scores = self.forecaster(
                opt.router, task.case, turn, step["signal"]
            )
            if opt.calibrate:
                from week3.lab.calibrate import calibrated

                scores = calibrated(opt.router, task.case, turn)
            observed = None
            risk = round(state.last_risk, 2)
        elif opt.ideal:
            belief = tuple(float(d == difficulty) for d in range(3))
            risk = float(inherited)
        else:
            # Only this simulated sensor sees the latent class. The selector receives
            # a noisy signal, not the hidden class, dependency labels or answer.
            sensor = state.signal_rng
            observed = (
                difficulty
                if sensor.random() < opt.reliability
                else (difficulty + sensor.choice((1, 2))) % 3
            )
            belief = posterior(step["signal"], observed, opt.reliability)
            risk = round(state.last_risk, 2)
        # Conditional scoring isolates what changing the current action can fix.
        # The realized answer still fails if a required predecessor was wrong.
        if cfg.local:
            risk = 0.0
        state.belief = belief
        requested = expected_answer(cfg, self.seed, task.id, turn)
        first, retry, detail = costs(
            self.pools,
            cfg,
            opt,
            prev,
            task.case,
            turn,
            self.available,
            belief,
            state.history_tokens,
            requested,
        )
        all_plans, viable = choices(
            belief,
            risk,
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
        plan = self.select(state, prev, viable, first, retry, detail)
        effects = detail.get("effects", {})
        actions = action_table(cfg.revised, cfg.tuned, cfg.refined, cfg.optimized)
        i, j = plan.first, plan.backup
        # Draw only after choosing both actions. Same six random numbers as W2 rules.
        u, check, shared, independent, _, _ = [
            state.outcome_rng.random() for _ in range(6)
        ]
        correct = not inherited and u < actions[i].success[difficulty]
        state.backup = j
        if cfg.regenerate is not None:
            # Only release the second call on completion of the first one.
            state.flagged = check < cfg.regenerate
            draw = u if shared < cfg.correlation else independent
            state.backup_correct = (
                not inherited and draw < actions[i].success[difficulty]
            )
            state.next_risk = 1 - plan.p_first
        else:
            state.flagged = check < (cfg.false_alarm if correct else cfg.detection)
            if j is not None and state.flagged:
                draw = u if shared < cfg.correlation else independent
                state.backup_correct = draw < actions[j].success[difficulty]
                state.next_risk = 1 - plan.p_recovery
            elif j is not None:
                state.next_risk = 1 - plan.p_first * (1 - cfg.false_alarm) / max(
                    1e-12, 1 - plan.trigger
                )
            else:
                state.next_risk = 1 - plan.p_first
        call = self.make_call(state, prev, turn, i, False, correct, inherited)
        call.wait_snapshot = detail.get(("wait", call.model))
        call.decode_snapshot = detail.get(("decode", i))
        call.observed = difficulty if opt.ideal else observed
        counts = self.counters
        counts["steps"] += 1
        counts["infeasible"] += plan.p_final + 1e-12 < opt.target
        counts["predicted_correct"] += plan.p_final
        counts["predicted_s"] += plan.expected(first, retry)
        counts["cached_estimate"] += detail[i][1]
        counts["confidence"] += max(belief)
        if prev and plan.p_final + 1e-12 >= opt.target:
            stay = min(
                (
                    p.expected(first, retry)
                    for p in viable
                    if ACTIONS[p.first].model == prev.model
                ),
                default=None,
            )
            if stay is not None and call.switch and plan.expected(first, retry) < stay:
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
                    predicted_visible=forecast(
                        budget_key(cfg, ACTIONS[p.first].model, ACTIONS[p.first].level),
                        belief,
                        requested,
                    )[0],
                    predicted_thinking=forecast(
                        budget_key(cfg, ACTIONS[p.first].model, ACTIONS[p.first].level),
                        belief,
                        requested,
                    )[1],
                    p_final=p.p_final,
                    trigger=p.trigger,
                    recovery=p.p_recovery,
                    expected_s=p.expected(first, retry),
                    **(
                        dict(
                            external_s=effects[p.first],
                            objective_s=p.expected(first, retry)
                            + opt.external_weight * effects[p.first],
                        )
                        if opt.external_weight
                        else {}
                    ),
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
                if prev
                and c["action"].split("/")[0] == prev.model
                and c["p_final"] + 1e-12 >= opt.target
            ]
            stay_time = min(stay_options, default=None)
            call.decision = dict(
                **describe(plan),
                candidates=candidates,
                confidence=None if scores is not None else max(belief),
                stay_s=stay_time,
                switch_gain_s=(
                    stay_time - plan.expected(first, retry)
                    if stay_time is not None
                    else None
                ),
                difficulty_weights=belief,
                inherited_risk=risk,
                previous=ACTIONS[prev.action_id].name if prev else None,
                target=opt.target,
                options=len(all_plans),
            )
        return call


def check_capacity(cfg):
    cfg.check_limits()
    for model, count in cfg.layout.items():
        if not count:
            continue
        p = PROFILES[model]
        longest = max_context(cfg)
        if (
            cfg.limit(model) * state_bytes(p, longest, 16)
            + (PREFIX_SLOT if cfg.cache else 0)
            > p["kv_budget_bytes"]
        ):
            raise ValueError("配置超出单卡状态显存预算")


def simulate(
    tasks, seed, opt=Options(), cfg=Config(), *, details=False, finish_all=True
):
    if (
        not tasks
        or not 0 < opt.target <= 1
        or not 0 <= opt.reliability <= 1
        or opt.router_ms < 0
    ):
        raise ValueError("Invalid prediction parameters")
    if cfg.gap != 1 or not cfg.retry:
        raise ValueError(
            "Predictive routing uses the frozen quality matrix with optional retries"
        )
    check_capacity(cfg)
    clock = OnlineClock(cfg, opt, seed, details, finish_all)
    plans = []
    for t in tasks:
        state = Session(
            t,
            Random((seed << 32) + t.id),
            Random(((seed + 10000) << 32) + t.id),
            [],
            [],
        )
        clock.sessions[t.id] = state
        plans.append((t, [t]))
    clock.run(plans)
    histories = [(t, clock.sessions[t.id].history) for t in tasks]
    finished = [
        (t, cs[-1])
        for t, cs in histories
        if cs and cs[-1].end is not None and cs[-1].next is None
    ]
    if finish_all:
        assert len(finished) == len(tasks)
    counts = clock.counters
    steps = counts["steps"]
    completed_steps = [
        c
        for c in clock.released
        if c.end is not None and (c.next is None or not c.next.retry)
    ]
    correct = sum(c.correct for _, c in finished)
    metrics = dict(
        tasks=len(tasks),
        complete=len(finished),
        correct=correct,
        accuracy=correct / len(finished) if finished else None,
        mean_s=fmean(c.end - t.arrival for t, c in finished) if finished else None,
        steps=steps,
        step_accuracy=(
            fmean(c.correct for c in completed_steps) if completed_steps else None
        ),
        fallback=counts["infeasible"] / steps if steps else None,
        predicted_accuracy=counts["predicted_correct"] / steps if steps else None,
        expected_s=counts["predicted_s"] / steps if steps else None,
        cache_est=counts["cached_estimate"],
        faster_switches=counts["faster_switches"],
        quality_switches=counts["quality_switches"],
        predicted_gain_s=counts["switch_gain"],
        confidence=(
            counts["confidence"] / steps
            if steps and opt.router not in ("routefm", "pilot-routefm")
            else None
        ),
        cached=sum(c.cached for c in clock.released),
        switches=sum(c.switch for c in clock.released),
        retries=sum(c.retry for c in clock.released),
        generated=sum(c.generated for c in clock.released),
        calls=len(clock.released),
    )
    if opt.external_weight:
        metrics.update(
            changed_now=counts["changed_now"], external_s=counts["external_s"]
        )
    return metrics, histories, clock.released

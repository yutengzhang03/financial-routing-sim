"""W2 rules and synthetic quality. Only the visible signal reaches the policy."""

import json
import random
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from week2.baseline.day3 import SETTINGS
from week2.batching import DEFAULT_CAPS
from week2.lengths import sample, prompt_length, prefix_length, budget_key
from week2.baseline.day4 import PREFIXES, RATES
from week2.baseline.replay import Task

ROOT = Path(__file__).parent
BANK = json.loads((ROOT / "cases.json").read_text())
IDS = tuple(BANK)
# Lookup / single operation / compound program. Rows are hypotheses.
# W2 v2: six combinations shared with the expectation router.
QUALITY = {
    "L": ((0.96, 0.72, 0.40), (0.97, 0.80, 0.52)),
    "M": ((0.97, 0.88, 0.63), (0.985, 0.94, 0.81)),
    "H": ((0.97, 0.82, 0.60), (0.99, 0.97, 0.95)),
}
# Scenario sensitivity only. All models use the same performance estimates as v2.
REVISED_QUALITY = {
    "L": ((0.97, 0.85, 0.53), (0.98, 0.91, 0.70)),
    "M": ((0.97, 0.90, 0.68), (0.99, 0.96, 0.88)),
    "H": QUALITY["H"],
}
# Interactive scenario. These are hypotheses, not measured improvements.
TUNED_QUALITY = {
    "L": ((0.98, 0.89, 0.58), (0.99, 0.94, 0.76)),
    "M": ((0.98, 0.925, 0.70), (0.99, 0.965, 0.90)),
    "H": REVISED_QUALITY["H"],
}
# Independent sensitivity scenario. No request quotas or measured model claims.
REFINED_QUALITY = {
    "L": ((0.99, 0.935, 0.61), (0.99, 0.955, 0.775)),
    "M": ((0.985, 0.955, 0.725), (0.99, 0.97, 0.93)),
    "H": TUNED_QUALITY["H"],
}
# Joint high-effort scenario, not measured scores. Do not mutate historical tables.
HIGH_QUALITY = {
    "L": ((0.99, 0.94, 0.63), (0.99, 0.965, 0.80)),
    "M": (REFINED_QUALITY["M"][0], (0.99, 0.97, 0.94)),
    "H": REFINED_QUALITY["H"],
}
RULE = {"lookup": "L", "math": "M", "ratio": "H"}
POLICIES = {
    "entry": "首问定模型＋轻档",
    "entry_step": "首问定模型＋逐步选档",
    "fixed": "按容量绑定＋轻档",
    "step": "按容量绑定＋逐步选档",
    "model": "逐步选模型＋轻档",
    "joint": "模型与档位联合切换",
    "task": "首轮定模型与档位",
    "cascade": "失败级联",
    "random": "随机路由",
    "H": "全大模型高档",
    "M": "全中模型高档",
    "L": "全小模型高档",
}


@dataclass(frozen=True)
class Config:
    policy: str = "joint"
    cards: tuple = (36, 9, 3)
    horizon: int = 180
    concurrency: tuple[int, int, int] | int = DEFAULT_CAPS
    batch: int = 2048
    prompt: int | None = None
    visible: int | None = None
    detection: float = 0.8
    false_alarm: float = 0.05
    correlation: float = 0.5
    gap: float = 1.0
    cache: bool = True
    transfer_ms: float = 2.0
    retry: bool = True
    styles: bool = False
    extended: bool = False
    revised: bool = False
    # None preserves the archived automatic verification experiments only.
    regenerate: float | None = None
    tuned: bool = False
    refined: bool = False
    optimized: bool = False
    local: bool = False
    synthetic: bool = False

    def limit(self, model):
        # An explicit scalar preserves old comparison runs.
        return (
            self.concurrency
            if type(self.concurrency) is int
            else self.concurrency["HML".index(model)]
        )

    def check_limits(self):
        if self.regenerate is not None and not 0 <= self.regenerate <= 1:
            raise ValueError("Invalid regeneration probability")
        caps = self.concurrency
        if type(caps) is int:
            caps = (caps,) * 3
        if (
            not isinstance(caps, tuple)
            or len(caps) != 3
            or type(self.batch) is not int
            or any(type(n) is not int or not 1 <= n <= self.batch for n in caps)
        ):
            raise ValueError("每个副本的序列上限须为正整数，且不超过每步 token 预算")

    @property
    def layout(self):
        h, m, l = self.cards
        if sum(self.cards) != 48 or h % 4 or min(self.cards) < 0:
            raise ValueError("GPU 分配需合计 48 卡，大模型以 4 卡为单位")
        return dict(H=h // 4, M=m, L=l)


@lru_cache(maxsize=24)
def stream(users, seed, horizon=180):
    """Poisson superposition, one task/user/minute. Preserve IDs across strategies."""
    arrival, sample, binding = (random.Random(seed + n) for n in (0, 1000, 2000))
    tasks = []
    now = arrival.expovariate(users / 60)
    while now < horizon:
        model = binding.choices(list(RATES), weights=list(RATES.values()))[0]
        tasks.append(Task(len(tasks), sample.choice(IDS), model, now))
        now += arrival.expovariate(users / 60)
    return tasks


def action(policy, signal, initial, first_signal, random_model, random_high):
    if policy in QUALITY:
        return policy, True
    if policy == "random":
        return random_model, random_high
    if policy == "cascade":
        return "L", False
    if policy in ("entry", "entry_step"):
        return RULE[first_signal], policy == "entry_step" and signal != "lookup"
    if policy == "task":
        return RULE[first_signal], first_signal != "lookup"
    if policy not in POLICIES:
        raise ValueError("Unknown policy")
    model = RULE[signal] if policy in ("joint", "model") else initial
    high = policy in ("step", "joint") and signal != "lookup"
    return model, high


def available(model, layout):
    return next(m for m in {"L": "LMH", "M": "MHL", "H": "HML"}[model] if layout[m])


def probability(
    model,
    high,
    difficulty,
    gap,
    revised=False,
    tuned=False,
    refined=False,
    optimized=False,
):
    rows = TUNED_QUALITY if tuned else REVISED_QUALITY if revised else QUALITY
    if refined:
        rows = REFINED_QUALITY
    if optimized:
        rows = HIGH_QUALITY
    p = rows[model][high][difficulty]
    anchor = rows["M"][high][difficulty]
    return max(0.0, min(1.0, anchor + gap * (p - anchor)))


@dataclass(slots=True)
class Call:
    task: int
    turn: int
    model: str
    high: bool
    retry: bool
    correct: bool
    inherited: bool
    prompt: int
    visible: int
    thinking: int
    shared: int
    switch: bool
    transfer: float
    arrival: float = 0.0
    start: float | None = None
    first: float | None = None
    end: float | None = None
    replica: int = -1
    cached: int = 0
    processed: int = 0
    generated: int = 0
    next: "Call | None" = None
    history_tokens: int = 0

    @property
    def output(self):
        return self.thinking + self.visible


def steps_for(task, bank=BANK):
    return task.turns if hasattr(task, "turns") else bank[task.case]


def chain(task, seed, cfg, layout):
    """Pre-sample paired potential outcomes. The scheduler sees only released calls."""
    steps = steps_for(task)
    status = []
    history = 0
    calls = []
    rng = random.Random((seed << 32) + task.id)
    for i, step in enumerate(steps):
        # Draw a fixed-size tuple even when no retry will be requested.
        u, check, shared, independent, choice, effort = [rng.random() for _ in range(6)]
        model, high = action(
            cfg.policy,
            step["signal"],
            task.model,
            steps[0]["signal"],
            "HML"[int(3 * choice)],
            effort < 0.5,
        )
        model = available(model, layout)
        inherited = any(not status[j] for j in step["parents"])
        for retry in (False, True):
            if retry and cfg.regenerate is None:
                if cfg.policy in ("joint", "model", "cascade"):
                    model = available({"L": "M", "M": "H", "H": "H"}[model], layout)
                if cfg.policy in ("entry_step", "step", "joint", "cascade"):
                    high = True
            # A user regenerates against the same accepted context.
            diagnosis = retry and cfg.regenerate is None
            draw = u if not retry or shared < cfg.correlation else independent
            correct = draw < probability(
                model,
                high,
                step["difficulty"],
                cfg.gap,
                cfg.revised,
                cfg.tuned,
                cfg.refined,
                cfg.optimized,
            ) and (diagnosis or not inherited)
            prompt = prompt_length(cfg, task.case, model, i, history, diagnosis)
            level = SETTINGS["models"][model]["roles"]["review" if high else "light"]
            visible, thinking = sample(
                seed,
                task.id,
                i,
                retry,
                budget_key(cfg, model, level),
                step["difficulty"],
                cfg.visible,
                cfg.styles,
                cfg.extended,
            )
            prev = calls[-1] if calls else None
            switch = bool(prev and prev.model != model)
            transfer = cfg.transfer_ms / 1000 + prompt * 4 / 1e9 if switch else 0.0
            prefix = 0
            if (
                cfg.cache
                and prev
                and not switch
                and prev.high == high
                and not retry
                and not prev.retry
            ):
                prefix = PREFIXES[model, task.case, i + 1]
                prefix = prefix_length(cfg, prev, task.case, model, i, prompt, prefix)
            c = Call(
                task.id,
                i,
                model,
                high,
                retry,
                correct,
                inherited and not diagnosis,
                prompt,
                visible,
                thinking,
                prefix,
                switch,
                transfer,
                history_tokens=history,
            )
            if prev:
                prev.next = c
            calls.append(c)
            if (
                retry
                or not cfg.retry
                or check
                >= (
                    cfg.regenerate
                    if cfg.regenerate is not None
                    else (cfg.false_alarm if correct else cfg.detection)
                )
            ):
                break
        history += c.visible
        status.append(correct)
    return calls

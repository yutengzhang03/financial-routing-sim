"""W2 rules and synthetic quality. Only the visible signal reaches the policy."""

import json
import random
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from week2.day3 import CASES, SETTINGS
from week2.day4 import PREFIXES, RATES
from week2.replay import Task

ROOT = Path(__file__).parent
BANK = json.loads((ROOT / "cases.json").read_text())
IDS = tuple(BANK)
# Lookup / single operation / compound program. Rows are hypotheses.
QUALITY = {
    "L": ((0.94, 0.65, 0.30), (0.98, 0.80, 0.50)),
    "M": ((0.97, 0.82, 0.55), (0.99, 0.93, 0.80)),
    "H": ((0.98, 0.90, 0.75), (0.99, 0.97, 0.95)),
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
    cards: tuple = (32, 12, 4)
    horizon: int = 180
    deadline: int = 60
    concurrency: int = 16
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


def probability(model, high, difficulty, gap):
    p = QUALITY[model][high][difficulty]
    anchor = QUALITY["M"][high][difficulty]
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

    @property
    def output(self):
        return self.thinking + self.visible


def chain(task, seed, cfg, layout):
    """Pre-sample paired potential outcomes. The scheduler sees only released calls."""
    steps = BANK[task.case]
    status = []
    calls = []
    rng = random.Random((seed << 32) + task.id)
    for i, step in enumerate(steps):
        # Draw a fixed-size tuple even when no retry will be requested.
        u, check, shared, independent, choice, effort = [rng.random() for _ in range(6)]
        model, high = action(
            cfg.policy, step["signal"], task.model, steps[0]["signal"], "HML"[int(3 * choice)], effort < 0.5
        )
        model = available(model, layout)
        inherited = any(not status[j] for j in step["parents"])
        for retry in (False, True):
            if retry:
                if cfg.policy in ("joint", "model", "cascade"):
                    model = available({"L": "M", "M": "H", "H": "H"}[model], layout)
                if cfg.policy in ("entry_step", "step", "joint", "cascade"):
                    high = True
            # A flagged retry rereads the source and can repair an inherited error.
            draw = u if not retry or shared < cfg.correlation else independent
            correct = draw < probability(model, high, step["difficulty"], cfg.gap) and (
                retry or not inherited
            )
            raw = CASES[task.case, model][i]
            prompt = (cfg.prompt or int(raw["input"])) + (16 if retry else 0)
            visible = cfg.visible or int(raw["reference"])
            profile = SETTINGS["models"][model]
            level = profile["roles"]["review" if high else "light"]
            budget = profile["levels"][level]
            thinking = min(budget["demand"], budget["cap"])
            prev = calls[-1] if calls else None
            switch = bool(prev and prev.model != model)
            transfer = cfg.transfer_ms / 1000 + prompt * 4 / 1e9 if switch else 0.0
            prefix = 0
            if cfg.cache and prev and not switch and prev.high == high and not retry and not prev.retry:
                prefix = PREFIXES[model, task.case, i + 1]
                if cfg.prompt or cfg.visible:
                    # Resize the common document, keeping a suffix for the next Q/A.
                    suffix = max(32, int(raw["input"]) - prefix, prev.visible + 16)
                    prefix = max(0, prompt - suffix)
            c = Call(
                task.id,
                i,
                model,
                high,
                retry,
                correct,
                inherited and not retry,
                prompt,
                visible,
                thinking,
                prefix,
                switch,
                transfer,
            )
            if prev:
                prev.next = c
            calls.append(c)
            if retry or not cfg.retry or check >= (cfg.false_alarm if correct else cfg.detection):
                break
        status.append(correct)
    return calls

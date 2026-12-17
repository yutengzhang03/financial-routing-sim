"""Local, bounded W2 simulations for settings outside the recorded matrix."""

from dataclasses import replace
from functools import lru_cache
from random import Random
from threading import Lock

from week2.baseline.day4 import BASE_ERROR, CASES, FACTORS, LAYOUT, RATES, SETTINGS, Scenario, cohort, execute
from week2.baseline.replay import profiles
from week2.batching import DEFAULT_CAPS, REFERENCE_CONTEXT, RESERVE_CONTEXT, STEP_SECONDS, decode_time, memory_limit

from .build import SEED, pack

LIMITS = {
    "input": (256, 8192),
    "visible": (1, 1024),
    "concurrency": (1, 32),
    "rate": (1, 30),
    "detection": (0, 100),
    "risk": (0, 40),
}
LOCK = Lock()


def validate(params):
    if type(params) is not dict or set(params) != set(LIMITS) | {"policy", "load", "batch", "horizon"}:
        raise ValueError("请检查仿真参数。")
    if params["policy"] not in ("light", "task", "step", "cascade") or params["load"] not in tuple(FACTORS):
        raise ValueError("请选择支持的负载与策略。")
    for key, (low, high) in LIMITS.items():
        value = params[key]
        if value is None and key in ("input", "visible", "rate"):
            continue
        if key == "rate" and type(value) is float and low <= value <= high and round(value, 2) == value:
            continue
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{key} 需为 {low} 至 {high} 的整数。")
    for key, choices in (("batch", (1024, 2048, 4096, 8192)), ("horizon", (90, 120, 180))):
        if type(params[key]) is not int or params[key] not in choices:
            raise ValueError("请选择支持的调度预算与时长。")


def reference_lengths(tasks):
    # Weight all offered benchmark turns equally, before cutoff or retries.
    count = inputs = visible = 0
    for task in tasks:
        for turn in CASES[task.case, task.model]:
            count += 1
            inputs += int(turn["input"])
            visible += int(turn["reference"])
    return {"input": round(inputs / count), "visible": round(visible / count)}


@lru_cache(maxsize=1)
def preset_defaults():
    return {
        load: dict(rate=round(sum(RATES.values()) * factor, 2), **reference_lengths(cohort(load, SEED)))
        for load, factor in FACTORS.items()
    }


def allocation(cards):
    if (
        type(cards) not in (tuple, list)
        or len(cards) != 3
        or any(type(n) is not int or n < 0 for n in cards)
        or sum(cards) != 48
        or cards[0] % 4
    ):
        raise ValueError("共需分配 48 张卡，大模型每 4 张卡组成一个副本。")
    return dict(H=cards[0] // 4, M=cards[1], L=cards[2])


def bind_available(tasks, layout):
    # Keep each task on its original model unless the entire pool is offline.
    if all(layout.values()):
        return tasks
    enabled = [m for m in layout if layout[m]]
    weights = [RATES[m] * layout[m] / LAYOUT[m] for m in enabled]
    rng = Random(SEED + 3000)
    return [
        t if layout[t.model] else replace(t, model=rng.choices(enabled, weights=weights)[0]) for t in tasks
    ]


def generate(params):
    if not isinstance(params, dict):
        raise ValueError("请检查仿真参数。")
    params = params.copy()
    cards = params.pop("cards", SETTINGS["assumptions"]["gpu_allocation_H_M_L"])
    layout = allocation(cards)
    validate(params)
    with LOCK:
        return _run(**params, replicas=tuple(layout.values()))


@lru_cache(maxsize=12)
def _run(*, load, policy, risk, rate, input, visible, concurrency, batch, horizon, detection, replicas):
    rate = rate or sum(RATES.values()) * FACTORS[load]
    layout = dict(zip("HML", replicas, strict=True))
    tasks = bind_available(cohort(load, SEED, rate=rate, horizon=horizon), layout)
    reduction = 0 if policy == "light" else round(BASE_ERROR - risk / 100, 2)
    result = execute(
        tasks,
        SEED,
        Scenario(policy, True, reduction),
        horizon=horizon,
        keep_trace=True,
        layout=layout,
        input_tokens=input,
        visible_tokens=visible,
        concurrency=concurrency,
        batch_tokens=batch,
        detection=detection / 100,
    )
    return pack(tasks, result, load, rate, horizon, concurrency, reference=reference_lengths(tasks))


def model_table(layout=LAYOUT):
    rows = []
    for tier, profile in profiles().items():
        cap = DEFAULT_CAPS["HML".index(tier)]
        budget = SETTINGS["models"][tier]

        def thinking(role):
            return budget["roles"][role]

        rows.append(
            dict(
                name=budget["name"],
                cards=profile["gpus"] * layout[tier],
                replicas=layout[tier],
                prefill=round(profile["prefill_tokens_per_second"]),
                decode=[round(b / decode_time(tier, b, REFERENCE_CONTEXT)) for b in (1, cap)],
                limit=cap,
                memory_limit=memory_limit(tier),
                reserve=RESERVE_CONTEXT,
                step_ms=round(STEP_SECONDS * 1000),
                kv=profile["kv_budget_bytes"] // 2**30,
                low=thinking("light"),
                high=thinking("review"),
            )
        )
    return rows

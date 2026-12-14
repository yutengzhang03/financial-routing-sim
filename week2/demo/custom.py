"""Local, bounded W2 simulations for settings outside the recorded matrix."""

from functools import lru_cache
from threading import Lock

from demo.three_tier import step_time
from week2.day4 import BASE_ERROR, CASES, FACTORS, LAYOUT, RATES, SETTINGS, Scenario, cohort, execute
from week2.replay import profiles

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


def generate(params):
    validate(params)
    with LOCK:
        return _run(**params)


@lru_cache(maxsize=12)
def _run(*, load, policy, risk, rate, input, visible, concurrency, batch, horizon, detection):
    rate = rate or sum(RATES.values()) * FACTORS[load]
    tasks = cohort(load, SEED, rate=rate, horizon=horizon)
    reduction = 0 if policy == "light" else round(BASE_ERROR - risk / 100, 2)
    result = execute(
        tasks,
        SEED,
        Scenario(policy, True, reduction),
        horizon=horizon,
        keep_trace=True,
        input_tokens=input,
        visible_tokens=visible,
        concurrency=concurrency,
        batch_tokens=batch,
        detection=detection / 100,
    )
    return pack(tasks, result, load, rate, horizon, concurrency, reference=reference_lengths(tasks))


def model_table():
    rows = []
    for tier, profile in profiles().items():
        budget = SETTINGS["models"][tier]

        def thinking(role):
            level = budget["levels"][budget["roles"][role]]
            return min(level["demand"], level["cap"])

        rows.append(
            dict(
                name=budget["name"],
                cards=profile["gpus"] * LAYOUT[tier],
                replicas=LAYOUT[tier],
                prefill=round(profile["prefill_tokens_per_second"]),
                decode=[round(b / step_time(profile, [], [2048] * b)["decode_s"]) for b in (1, 16)],
                kv=profile["kv_budget_bytes"] // 2**30,
                low=thinking("light"),
                high=thinking("review"),
            )
        )
    return rows

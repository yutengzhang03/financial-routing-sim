"""Offline forecasts keyed by ConvFinQA dialogue ID and zero-based turn."""

import json
from functools import lru_cache
from math import isfinite
from pathlib import Path

from week2.predict.solver import HIGH_ACTIONS
from week2.switch.policy import BANK

MODES = ("simulated", "keyword", "jev", "routefm")
PATH = Path(__file__).with_name("fixtures") / "router.json"


def normalized(values):
    if (
        len(values) != 3
        or not all(isfinite(x) and x >= 0 for x in values)
        or not sum(values)
    ):
        raise ValueError("无效的难度分布")
    return tuple(x / sum(values) for x in values)


def validate(data):
    if data["actions"] != [a.name for a in HIGH_ACTIONS] or data["quality"] != [
        list(a.success) for a in HIGH_ACTIONS
    ]:
        raise ValueError("执行模型假设已变化，请重新校准 Router")
    cases = data["cases"]
    if set(cases) != set(BANK) or any(len(cases[k]) != len(BANK[k]) for k in BANK):
        raise ValueError("Router 回放未完整覆盖 ConvFinQA 题库")
    for turns in cases.values():
        for diff, scores in turns:
            normalized(diff)
            if len(scores) != len(HIGH_ACTIONS) or not all(0 <= p <= 1 for p in scores):
                raise ValueError("无效的十档预测")
    return data


@lru_cache(maxsize=1)
def load():
    return validate(json.loads(PATH.read_text()))


def latency(name, historical):
    if not isinstance(name, str) or name not in MODES or type(historical) is not bool:
        raise ValueError("无效的 Router 模型或延迟设置")
    return load()["latency_ms"].get(name, 8.0) if historical else 8.0


def forecast(name, case, turn, signal):
    data = load()
    if (
        name not in MODES[1:]
        or case not in data["cases"]
        or not 0 <= turn < len(data["cases"][case])
    ):
        raise ValueError("找不到对应的逐轮预测")
    diff, scores = data["cases"][case][turn]
    if name == "jev":
        return normalized(diff), None
    # For RouteFM only length estimation needs a prior. Success uses ten scores.
    prior = normalized(data["calibration_counts"][signal])
    return prior, tuple(scores) if name == "routefm" else None

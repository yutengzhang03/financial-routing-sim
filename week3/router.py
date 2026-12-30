"""Offline forecasts keyed by ConvFinQA dialogue ID and zero-based turn."""

import json
from functools import lru_cache
from math import isfinite
from pathlib import Path

from week2.predict.solver import HIGH_ACTIONS
from week2.switch.policy import BANK

from . import pilot

EXPANDED = ("drex", "joey", "decider12", "flash12", "nemotron", "luna")
MODES = ("simulated", "keyword", "jev", "routefm", *EXPANDED)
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


def validate_expanded(models):
    if set(models) != set(EXPANDED):
        raise ValueError("全量回放模型与记录不符")
    for model in models.values():
        cases = model["cases"]
        if set(cases) != set(BANK) or any(len(cases[k]) != len(BANK[k]) for k in BANK):
            raise ValueError("全量预测必须覆盖 427 轮")
        if not 0 < model["ms"] < 120000:
            raise ValueError("无效的路由中位耗时")
        for turns in cases.values():
            for p in turns:
                if (
                    len(p) != 3
                    or not all(0 <= v <= 1 for v in p)
                    or abs(sum(p) - 1) > 0.061
                ):
                    raise ValueError("预测分布异常")
    return models


@lru_cache(maxsize=1)
def expanded():
    return validate_expanded(json.loads(PATH.with_name("expanded.json").read_text()))


def available(name):
    return isinstance(name, str) and (
        name in MODES
        or (name.startswith(pilot.PREFIX) and name in pilot.load()["models"])
    )


def latency(name, historical):
    if not available(name) or type(historical) is not bool:
        raise ValueError("无效的 Router 模型或延迟设置")
    if historical and name in EXPANDED:
        return expanded()[name]["ms"]
    if historical and name.startswith(pilot.PREFIX):
        return pilot.load()["models"][name]["ms"]
    if not historical or name == "simulated":
        return 8.0
    return load()["latency_ms"].get(name, 8.0)


def forecast(name, case, turn, signal):
    data = load()
    if (
        name == "simulated"
        or not available(name)
        or case not in data["cases"]
        or not 0 <= turn < len(data["cases"][case])
    ):
        raise ValueError("找不到对应的逐轮预测")
    if name in EXPANDED:
        return normalized(expanded()[name]["cases"][case][turn]), None
    if name.startswith(pilot.PREFIX):
        batch = pilot.load()
        if case not in batch["cases"]:
            raise ValueError("该轮不属于共同样本")
        if name != "pilot-routefm":
            return (
                normalized(batch["models"][name]["turns"][case][turn]["difficulty"]),
                None,
            )
        name = "routefm"
    diff, scores = data["cases"][case][turn]
    if name == "jev":
        return normalized(diff), None
    # For RouteFM only length estimation needs a prior. Success uses ten scores.
    prior = normalized(data["calibration_counts"][signal])
    return prior, tuple(scores) if name == "routefm" else None


def full_menu():
    """Expose only routers that cover all questions, with measured latency."""
    if not PATH.is_file() or not PATH.with_name("expanded.json").is_file():
        return {}
    labels = {"jev": ("Jev", "jev-1.14.0"), "routefm": ("RouteFM", "RouteFM-BGE")}
    labels.update({k: (v["label"], v["version"]) for k, v in expanded().items()})
    return {
        name: dict(label=label, version=version, ms=latency(name, True))
        for name, (label, version) in labels.items()
    }

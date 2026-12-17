"""Isolated matched benchmark. Repeating a dialogue is not extra evidence."""

from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from random import Random
import json
from week2.switch.policy import BANK, stream

FILE = Path(__file__).with_name("fixtures") / "pilot.json"
PREFIX = "pilot-"


def validate(data):
    cases = data["cases"]
    if (
        len(cases) != 4
        or len(set(cases)) != 4
        or any(len(BANK.get(k, ())) != 3 for k in cases)
    ):
        raise ValueError("小样本需要四段不同的完整三轮对话")
    for key, row in data["models"].items():
        if not key.startswith(PREFIX) or not 0 < row["ms"] < 60000:
            raise ValueError("无效的 Router 或耗时")
        if key == "pilot-routefm":
            continue
        if set(row["turns"]) != set(cases):
            raise ValueError("模型缺少对话")
        for c, turns in row["turns"].items():
            if len(turns) != len(BANK[c]):
                raise ValueError("缺少逐轮记录")
            for turn in turns:
                p = turn["difficulty"]
                if (
                    len(p) != 3
                    or not all(0 <= x <= 1 for x in p)
                    or abs(sum(p) - 1) > 0.061
                ):
                    raise ValueError("无效的难度分布")
    return data


@lru_cache(maxsize=1)
def load():
    return validate(json.loads(FILE.read_text()))


def menu():
    return {
        key: dict(label=x["label"], ms=x["ms"]) for key, x in load()["models"].items()
    }


def case_source(seed):
    rng = Random(seed + 81200)
    pool = list(load()["cases"])
    while True:
        rng.shuffle(pool)
        yield from pool


def workload(rate, seed, horizon):
    cases = case_source(seed)
    return [replace(t, case=next(cases)) for t in stream(rate, seed, horizon)]

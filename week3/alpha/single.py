"""Replay individual ConvFinQA turns using W2 reference histories and lengths."""

from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from random import Random

from week2.baseline.day3 import CASES
from week2.switch.policy import BANK
from week3.router import forecast

RATES = (7.5, 15, 45, 60)
# Keep original identifiers so the hash of each W3 input stream stays stable.
PREFIX = "cross/ConvFinQA/"


@dataclass(frozen=True)
class Turn:
    id: int
    case: str
    arrival: float
    turns: tuple


@lru_cache(None)
def turns():
    # CASES follows W2 source order, while BANK is sorted by dialogue ID.
    return {
        f"{PREFIX}{case}@{j+1}": (
            case,
            j,
            dict(signal=step["signal"], difficulty=step["difficulty"], parents=()),
        )
        for case, m in CASES
        if m == "H" and case in BANK
        for j, step in enumerate(BANK[case])
    }


def stream(rate, seed, horizon):
    if rate not in RATES:
        raise ValueError(rate)
    arrivals, selection = Random(seed), Random(seed + 1000)
    now = arrivals.expovariate(rate)
    keys = tuple(turns())
    tasks = []
    while now < horizon:
        k = selection.choice(keys)
        tasks.append(Turn(len(tasks), k, now, (turns()[k][2],)))
        now += arrivals.expovariate(rate)
    return tasks


@contextmanager
def lengths():
    added = []
    try:
        for k, (case, j, _) in turns().items():
            for m in "HML":
                if (k, m) in CASES:
                    raise ValueError("duplicate turn")
                CASES[k, m] = [CASES[case, m][j]]
                added.append((k, m))
        yield
    finally:
        for key in added:
            del CASES[key]


@lru_cache(None)
def predictions(router, key, turn, signal):
    if turn != 0:
        raise ValueError("One turn per independent request")
    case, j, _ = turns()[key]
    return forecast(router, case, j, signal)

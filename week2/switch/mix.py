"""Scenario composition is set before routing. Draw complete benchmark dialogues."""

from dataclasses import replace
from random import Random
from .policy import BANK, stream

CARDS = (36, 10, 2)
DEFAULT_MIX = (39, 33, 28)


def category(steps):
    score = sum(step["difficulty"] for step in steps)
    return 0 if score < len(steps) else 2 if score > len(steps) else 1


CLASS = {case: category(steps) for case, steps in BANK.items()}
GROUPS = tuple(tuple(k for k, c in CLASS.items() if c == d) for d in range(3))


def validate(mix):
    if (
        not isinstance(mix, (tuple, list))
        or len(mix) != 3
        or any(type(x) is not int or x < 0 for x in mix)
        or sum(mix) != 100
    ):
        raise ValueError("简单、中等、困难三类任务比例必须为非负整数，合计 100%")
    return tuple(mix)


def workload(users, seed, horizon, mix):
    mix = validate(mix)
    tasks = stream(users, seed, horizon)
    rng = Random(500000 + seed)
    sizes = [len(tasks) * v // 100 for v in mix]
    order = sorted(range(3), key=lambda i: len(tasks) * mix[i] % 100, reverse=True)
    for i in order[: len(tasks) - sum(sizes)]:
        sizes[i] += 1
    # Keep the original arrivals, IDs, and in-stratum cases wherever possible.
    indices = [[] for _ in GROUPS]
    for t in tasks:
        indices[CLASS[t.case]].append(t.id)
    result = list(tasks)
    surplus, needed = [], []
    for i, ids in enumerate(indices):
        rng.shuffle(ids)
        surplus.extend(ids[sizes[i] :])
        needed.extend([i] * max(0, sizes[i] - len(ids)))
    rng.shuffle(surplus)
    for index, i in zip(surplus, needed, strict=True):
        result[index] = replace(tasks[index], case=rng.choice(GROUPS[i]))
    return result

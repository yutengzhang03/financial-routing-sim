"""A single uninterrupted peak / trough / medium replay, including warm-up."""

from dataclasses import replace
from week2.switch.conversation import incoming

OPEN = (945, 240, 800)  # New dialogues per minute, not individual calls.
PEOPLE = (4000, 800, 3200)


def stages(wave, people, horizon):
    if not wave:
        return []
    return [
        dict(start=i * horizon // 3, end=(i + 1) * horizon // 3, count=count)
        for i, count in enumerate(PEOPLE if people else OPEN)
    ]


def dialogue_stream(users, seed, cfg, mix, warmup, wave):
    if not wave:
        return incoming(users, seed, cfg.horizon, mix, cfg.synthetic)
    # Time-change a unit-rate Poisson process. One seed, one global mix and
    # unique IDs throughout. Changing intensity does not reset any queues.
    period = stages(True, False, cfg.horizon - warmup)
    span = (
        sum((p["end"] - p["start"]) * p["count"] / 60 for p in period)
        + warmup * OPEN[0] / 60
    )
    tasks = incoming(60, seed, span, mix, cfg.synthetic)
    offset = 0.0
    index = 0
    for p in period:
        start = 0 if p["start"] == 0 else p["start"] + warmup
        end = p["end"] + warmup
        rate = p["count"] / 60
        boundary = offset + (end - start) * rate
        while index < len(tasks) and tasks[index].arrival < boundary:
            task = tasks[index]
            tasks[index] = replace(task, arrival=start + (task.arrival - offset) / rate)
            index += 1
        offset = boundary
    assert index == len(tasks)
    return tasks


def offline_time(user, start, ready, warmup, stop):
    """Only pause users' clocks. Submitted calls keep running and KV ages."""
    if user < PEOPLE[1]:
        return 0.0
    third = (stop - warmup) / 3
    leave = warmup + third
    resume = warmup + 2 * third if user < PEOPLE[2] else stop
    if ready < leave or start >= resume:
        return 0.0
    return resume - max(start, leave)

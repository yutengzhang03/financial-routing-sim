"""Read-only aggregates of released calls. Difficulty is never a routing input."""

from week2.predict.solver import (
    REVISED_ACTIONS as ACTIONS,
    TUNED_ACTIONS,
    REFINED_ACTIONS,
    HIGH_ACTIONS,
)
from week2.switch.policy import steps_for


def assumptions(tuned=True, refined=False, optimized=False):
    return [
        dict(model=a.model, level=a.level, success=a.success)
        for a in (
            HIGH_ACTIONS
            if optimized
            else REFINED_ACTIONS if refined else TUNED_ACTIONS if tuned else ACTIONS
        )
    ]


def distribution(tasks, events):
    counts = {a.name: [[0, 0, 0], [0, 0, 0]] for a in ACTIONS}
    for event in events:
        task, turn, model = event[:3]
        step = steps_for(tasks[task])[turn - 1]
        counts[model + "/" + event[13]][event[10]][step["difficulty"]] += 1
    return counts


def answer_means(tasks, events):
    """Mean realized visible answer length by true difficulty, separate from thinking."""
    sums = [[0] * 3 for _ in range(2)]
    totals = [[0] * 3 for _ in range(2)]
    for e in events:
        d = steps_for(tasks[e[0]])[e[1] - 1]["difficulty"]
        sums[e[10]][d] += e[14]
        totals[e[10]][d] += 1
    return [
        [round(n / t) if t else None for n, t in zip(row, counts)]
        for row, counts in zip(sums, totals)
    ]

"""One-step constrained policy search. No access to execution draws or future arrivals."""

from dataclasses import dataclass
from functools import lru_cache

from week2.switch.policy import (
    QUALITY,
    REVISED_QUALITY,
    TUNED_QUALITY,
    REFINED_QUALITY,
    HIGH_QUALITY,
    SETTINGS,
)
from week2.lengths import BASE

# Additional rows are explicit scenario assumptions, never model scores.
EXTRA = {
    ("L", "off"): (0.94, 0.58, 0.22),
    ("M", "off"): (0.96, 0.74, 0.43),
    ("M", "xhigh"): (0.99, 0.96, 0.87),
    ("H", "max"): (0.995, 0.985, 0.975),
}
# Signal x operation count, from 93 disjoint calibration dialogues.
PRIOR = {"lookup": (81, 19, 9), "math": (23, 81, 47), "ratio": (1, 20, 50)}


@dataclass(frozen=True)
class Action:
    model: str
    level: str
    single_operation_center: int
    success: tuple

    @property
    def name(self):
        return self.model + "/" + self.level


def actions(revised=False, tuned=False, refined=False, optimized=False):
    rows = REVISED_QUALITY if revised else QUALITY
    extra = (
        {**EXTRA, ("L", "off"): (0.96, 0.68, 0.32), ("M", "xhigh"): (0.995, 0.97, 0.92)}
        if revised
        else EXTRA
    )
    if tuned or refined:
        rows = REFINED_QUALITY if refined else TUNED_QUALITY
        extra = {
            **EXTRA,
            ("L", "off"): (0.97, 0.72, 0.35),
            ("M", "off"): (0.97, 0.77, 0.46),
            ("M", "xhigh"): (0.995, 0.98, 0.94),
        }
    if optimized:
        rows = HIGH_QUALITY
        extra["M", "xhigh"] = (0.995, 0.98, 0.945)
    for model in "LMH":
        profile = SETTINGS["models"][model]
        for level in profile["levels"]:
            if (model, level) in extra:
                success = extra[model, level]
            else:
                success = rows[model][level == profile["roles"]["review"]]
            yield Action(
                model,
                level,
                BASE.get(f"{model}/{level}", BASE[level]) if optimized else BASE[level],
                success,
            )


ACTIONS = tuple(actions())
REVISED_ACTIONS = tuple(actions(True))
TUNED_ACTIONS = tuple(actions(True, True))


REFINED_ACTIONS = tuple(actions(True, True, True))


HIGH_ACTIONS = tuple(actions(True, True, True, True))


def action_table(revised, tuned, refined=False, optimized=False):
    if optimized:
        return HIGH_ACTIONS
    if refined:
        return REFINED_ACTIONS
    return TUNED_ACTIONS if tuned else REVISED_ACTIONS if revised else ACTIONS


@lru_cache(maxsize=256)
def posterior(signal, observation, reliability):
    # A virtual three-way classifier reports one class, confusion split evenly.
    weights = [
        n * (reliability if i == observation else (1 - reliability) / 2)
        for i, n in enumerate(PRIOR[signal])
    ]
    total = sum(weights)
    return tuple(w / total for w in weights)


@dataclass(frozen=True, slots=True)
class Plan:
    first: int
    backup: int | None
    p_first: float
    trigger: float
    p_final: float
    p_recovery: float

    def expected(self, first_times, retry_times):
        return first_times[self.first] + self.trigger * (
            retry_times[self.first][self.backup] if self.backup is not None else 0.0
        )


def plans(
    belief,
    inherited,
    detect,
    false_alarm,
    correlation,
    available,
    revised=False,
    tuned=False,
    refined=False,
    optimized=False,
):
    """Integrate over latent difficulties before conditioning on an alert."""
    candidates = action_table(revised, tuned, refined, optimized)
    for i in available:
        first = candidates[i]
        p = (1 - inherited) * sum(w * x for w, x in zip(belief, first.success))
        alert = detect * (1 - p) + false_alarm * p
        yield Plan(i, None, p, 0.0, p, 0.0)
        for j in available:
            if j == i:
                continue
            recovery = 0.0
            for w, x, y in zip(belief, first.success, candidates[j].success):
                both = (1 - inherited) * (
                    correlation * min(x, y) + (1 - correlation) * x * y
                )
                recovery += w * (detect * y + (false_alarm - detect) * both)
            yield Plan(
                i,
                j,
                p,
                alert,
                (1 - false_alarm) * p + recovery,
                recovery / alert if alert else 0.0,
            )


@lru_cache(maxsize=4096)
def choices(
    belief,
    inherited,
    detect,
    false_alarm,
    correlation,
    available,
    threshold,
    revised=False,
    regenerate=None,
    tuned=False,
    refined=False,
    optimized=False,
    action_scores=None,
):
    if regenerate is None:
        all_plans = tuple(
            plans(
                belief,
                inherited,
                detect,
                false_alarm,
                correlation,
                available,
                revised,
                tuned,
                refined,
                optimized,
            )
        )
    else:
        # Clicking is independent of latent correctness. Repeating the same
        # action preserves its marginal accuracy, even with correlated draws.
        candidates = action_table(revised, tuned, refined, optimized)

        def action(i):
            conditional = (
                action_scores[i]
                if action_scores is not None
                else sum(w * x for w, x in zip(belief, candidates[i].success))
            )
            p = (1 - inherited) * conditional
            return Plan(
                i, i if regenerate else None, p, regenerate, p, p if regenerate else 0.0
            )

        all_plans = tuple(action(i) for i in available)
    viable = [p for p in all_plans if p.p_final + 1e-12 >= threshold]
    if not viable:
        best = max(p.p_final for p in all_plans)
        viable = [p for p in all_plans if p.p_final >= best - 1e-12]
    return all_plans, tuple(viable)


def choose(viable, first_times, retry_times):
    # Stable ordering breaks equal-time ties by higher quality, then action order.
    return min(viable, key=lambda p: (p.expected(first_times, retry_times), -p.p_final))

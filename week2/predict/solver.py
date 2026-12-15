"""One-step constrained policy search. No access to execution draws or future arrivals."""

from dataclasses import dataclass
from functools import lru_cache

from week2.switch.policy import QUALITY, SETTINGS

# Additional rows are explicit scenario assumptions, never model scores.
EXTRA = {
    ("L", "off"): (0.90, 0.55, 0.20),
    ("M", "off"): (0.94, 0.74, 0.44),
    ("M", "xhigh"): (0.995, 0.95, 0.85),
    ("H", "max"): (0.995, 0.985, 0.975),
}
# Signal x operation count, from 93 disjoint calibration dialogues.
PRIOR = {"lookup": (81, 19, 9), "math": (23, 81, 47), "ratio": (1, 20, 50)}
VISIBLE = {"H": 4, "M": 6, "L": 6}


@dataclass(frozen=True)
class Action:
    model: str
    level: str
    tokens: int
    success: tuple

    @property
    def name(self):
        return self.model + "/" + self.level


def actions():
    for model in "LMH":
        profile = SETTINGS["models"][model]
        for level, spec in profile["levels"].items():
            if (model, level) in EXTRA:
                success = EXTRA[model, level]
            else:
                success = QUALITY[model][level == profile["roles"]["review"]]
            yield Action(model, level, min(spec["demand"], spec["cap"]), success)


ACTIONS = tuple(actions())


@lru_cache(maxsize=256)
def posterior(signal, observation, reliability):
    # A virtual three-way classifier reports one class, confusion split evenly.
    weights = [
        n * (reliability if i == observation else (1 - reliability) / 2) for i, n in enumerate(PRIOR[signal])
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


def plans(belief, inherited, detect, false_alarm, correlation, available):
    """Integrate over latent difficulties before conditioning on an alert."""
    for i in available:
        first = ACTIONS[i]
        p = (1 - inherited) * sum(w * x for w, x in zip(belief, first.success))
        alert = detect * (1 - p) + false_alarm * p
        yield Plan(i, None, p, 0.0, p, 0.0)
        for j in available:
            if j == i:
                continue
            recovery = 0.0
            for w, x, y in zip(belief, first.success, ACTIONS[j].success):
                both = (1 - inherited) * (correlation * min(x, y) + (1 - correlation) * x * y)
                recovery += w * (detect * y + (false_alarm - detect) * both)
            yield Plan(i, j, p, alert, (1 - false_alarm) * p + recovery, recovery / alert if alert else 0.0)


@lru_cache(maxsize=4096)
def choices(belief, inherited, detect, false_alarm, correlation, available, threshold):
    all_plans = tuple(plans(belief, inherited, detect, false_alarm, correlation, available))
    viable = [p for p in all_plans if p.p_final + 1e-12 >= threshold]
    if not viable:
        best = max(p.p_final for p in all_plans)
        viable = [p for p in all_plans if p.p_final >= best - 1e-12]
    return all_plans, tuple(viable)


def choose(viable, first_times, retry_times):
    # Stable ordering breaks equal-time ties by higher quality, then action order.
    return min(viable, key=lambda p: (p.expected(first_times, retry_times), -p.p_final))

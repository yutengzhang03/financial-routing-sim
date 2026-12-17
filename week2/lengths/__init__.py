"""W2 interactive generation lengths. No remote inference or future answer access."""

from functools import lru_cache
from random import Random
from week2.baseline.day3 import CASES

# Token counts from anchors.py (illustrative user-facing answers in Chinese).
VISIBLE_SAMPLES = ((31, 37, 46), (62, 62, 76), (74, 112, 120))
# Order-of-magnitude proxies for a single operation, not model measurements.
BASE = {
    "off": 0,
    "low": 99,
    "high": 360,
    "max": 921,
    "M/high": 280,
    "L/on_short": 140,
    "L/on_long": 280,
    "xhigh": 921,
    "on_short": 186,
    "on_long": 620,
}
COMPLEXITY = (0.5, 1.0, 1.6)
SPREAD = (0.4, 0.7, 0.9, 1.2, 1.8)
MAX_THINKING = round(max(BASE.values()) * max(COMPLEXITY) * max(SPREAD))
HIGH = {"high", "xhigh", "max", "on_long"}


@lru_cache(maxsize=128)
def distribution(level, difficulty):
    return tuple(round(BASE[level] * COMPLEXITY[difficulty] * x) for x in SPREAD)


@lru_cache(maxsize=1024)
def forecast(level, belief, fixed):
    """Expected lengths under the available posterior, before sampling execution."""
    v = fixed or round(
        sum(p * sum(a) / len(a) for p, a in zip(belief, VISIBLE_SAMPLES))
    )
    t = round(
        sum(p * sum(distribution(level, i)) / len(SPREAD) for i, p in enumerate(belief))
    )
    return v, t


@lru_cache(maxsize=131072)
def draw(seed, task, turn, retry):
    # Separate from the outcome stream. All policies draw the same quantiles.
    rng = Random((seed << 48) + (task << 12) + (turn << 1) + int(retry) + (1 << 75))
    return rng.randrange(3), rng.randrange(len(SPREAD))


# Visible format is sampled before routing, independently of solution difficulty.
# Short / standard / detailed with weights 60/30/10. The router knows the
# requested format, never the realized token count. Retry preserves format.
STYLES = ((48, 64, 80), (144, 192, 240), (384, 512, 640))

# Extra reference material stays at the start of every turn in the same dialogue.
# All lengths are simulated token counts. Short benchmark runs retain their old sizes.
MATERIAL_TOKENS = 1536
EXTENDED_STYLES = ((120, 160, 200), (330, 440, 550), (600, 800, 1000))


def formats(extended):
    return EXTENDED_STYLES if extended else STYLES


def max_context(cfg):
    visible = cfg.visible or (formats(cfg.extended)[-1][-1] if cfg.styles else 120)
    base = 4096 + (MATERIAL_TOKENS if cfg.extended else 0)
    return (cfg.prompt or (base + 7 * visible)) + visible + MAX_THINKING + 16


@lru_cache(maxsize=65536)
def style(seed, task, turn):
    n = Random((seed << 48) + (task << 12) + (turn << 1) + (1 << 78)).randrange(10)
    return 0 if n < 6 else 1 if n < 9 else 2


def expected_answer(cfg, seed, task, turn):
    if not cfg.styles or cfg.visible is not None:
        return cfg.visible
    return formats(cfg.extended)[style(seed, task, turn)][1]


def sample(
    seed, task, turn, retry, level, difficulty, fixed, styles=False, extended=False
):
    v, j = draw(seed, task, turn, retry)
    answers = (
        formats(extended)[style(seed, task, turn)]
        if styles
        else VISIBLE_SAMPLES[difficulty]
    )
    return fixed or answers[v], distribution(level, difficulty)[j]


@lru_cache(maxsize=4096)
def reference_history(case, model, turn):
    return sum(int(r["reference"]) for r in CASES[case, model][:turn])


def prompt_length(cfg, case, model, turn, history, retry=False):
    # history sums accepted visible outputs, excluding rejected attempts and hidden thinking.
    if cfg.prompt:
        return cfg.prompt + 16 * retry
    base = int(CASES[case, model][turn]["input"])
    if cfg.extended:
        base += MATERIAL_TOKENS
    return base - reference_history(case, model, turn) + history + 16 * retry


def prefix_length(cfg, prev, case, model, turn, current_prompt, original):
    if cfg.prompt:
        return max(0, current_prompt - max(32, prev.visible + 16))
    # Only history preceding the previous step can be in the common input prefix.
    if cfg.extended:
        original += MATERIAL_TOKENS
    delta = prev.history_tokens - reference_history(case, model, turn - 1)
    return max(0, min(original + delta, prev.prompt, current_prompt - 1))


def budget_key(cfg, model, level):
    override = f"{model}/{level}"
    return override if cfg.optimized and override in BASE else level


def guide(styles=False, extended=False, optimized=False):
    rows = [["可见回答", *(f"{min(v)}–{max(v)}" for v in VISIBLE_SAMPLES)]]
    if styles:
        sizes = formats(extended)
        rows[0] = ["可见回答", *([f"{sizes[0][0]}–{sizes[-1][-1]}"] * 3)]
    for name, key in (
        ("关闭思考", "off"),
        ("M · low", "low"),
        ("L · short", "on_short"),
        ("H / M · high", "high"),
        ("L · long", "on_long"),
        ("H · max / M · xhigh", "max"),
    ):
        if optimized and key in ("on_short", "on_long"):
            key = "L/" + key
        if optimized and key == "high":
            rows.append(
                [
                    "M · high",
                    *(
                        round(sum(distribution("M/high", i)) / len(SPREAD))
                        for i in range(3)
                    ),
                ]
            )
            name = "H · high"
        rows.append(
            [name, *(round(sum(distribution(key, i)) / len(SPREAD)) for i in range(3))]
        )
    return rows

"""W2 scheduling caps. These are scenario choices, not vLLM defaults."""

from functools import lru_cache

from week1.demo.three_tier import step_time
from week1.profiles import decode_tps
from week1.batch.service import state_bytes
from week2.baseline.day4 import PREFIX_SLOT
from week2.baseline.replay import profiles

PROFILES = profiles()
# Conservative memory envelope vs. typical short-context decode service.
RESERVE_CONTEXT = 16384
REFERENCE_CONTEXT = 2048
STEP_SECONDS = 0.040
CANDIDATES = (1, 2, 4, 8, 16, 24, 32, 48, 64, 96, 128)


@lru_cache(maxsize=65536)
def decode_time(model, batch, context):
    if model == "L":
        return step_time(PROFILES[model], [], [context] * batch)["decode_s"]
    return batch / decode_tps(PROFILES[model], batch, context)


def memory_limit(model, context=RESERVE_CONTEXT):
    p = PROFILES[model]
    return (p["kv_budget_bytes"] - PREFIX_SLOT) // state_bytes(p, context, 16)


def suggested_limit(model, seconds=STEP_SECONDS, reserve=RESERVE_CONTEXT):
    limit = memory_limit(model, reserve)
    return max(
        n
        for n in CANDIDATES
        if n <= limit and decode_time(model, n, REFERENCE_CONTEXT) <= seconds
    )


DEFAULT_CAPS = tuple(suggested_limit(m) for m in "HML")

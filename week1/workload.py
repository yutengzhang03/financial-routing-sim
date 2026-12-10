"""Source-anchored, single-turn financial workload proxies.

Input means come from BizFinBench.v2; mix proportions and dispersion are scenario
assumptions. Output lengths are explicitly proxy/hypothesis values, not observed
DeepSeek-V4-Flash or Qwen4 generation lengths. No model, tokenizer or API is run.
"""
from __future__ import annotations

from functools import lru_cache
import hashlib
import math
import random
import statistics

# Source-reported means, not medians or measured target-tokenizer distributions.
TASKS = {
    "FQC": 1984,
    "ELR": 437,
    "CI": 2267,
    "FDD": 3577,
    "AIT": 8679,
    "FRA": 19681,
}
MIXES = {
    "short": {"FQC": .40, "ELR": .30, "CI": .30, "FDD": 0, "AIT": 0, "FRA": 0},
    "production": {"FQC": .20, "ELR": .10, "CI": .10, "FDD": .25, "AIT": .20, "FRA": .15},
    "doc_heavy": {"FQC": .10, "ELR": .05, "CI": .05, "FDD": .20, "AIT": .20, "FRA": .40},
}
# FQC/ELR/CI: equally average existing DS-V4.1 and Qwen3.8 pilot task means.
# The other three are explicit exploratory assumptions. These are total outputs
# reported by the provider, so reasoning tokens must not be added a second time.
OUTPUT_MEANS = {"FQC": 1246.2, "ELR": 2291.4, "CI": 1659.55,
                "FDD": 512.0, "AIT": 1024.0, "FRA": 2048.0}
OUTPUT_SIGMA = .6
INPUT_CAP = 262144
INPUT_MIN = 16
OUTPUT_MIN = 16


def _stream(seed: int, name: str) -> random.Random:
    digest = hashlib.sha256(f"gf2-week1:{seed}:{name}".encode()).digest()
    return random.Random(int.from_bytes(digest, "big"))


def _positive(value, name, *, allow_zero=False):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"{name} must be finite numeric")
    if value < 0 or (value == 0 and not allow_zero):
        raise ValueError(f"{name} must be {'nonnegative' if allow_zero else 'positive'}")


def _task(rng: random.Random, weights: dict[str, float]) -> str:
    u = rng.random()
    cumulative = 0.0
    for task in TASKS:
        cumulative += weights[task]
        if u < cumulative:
            return task
    return next(reversed(TASKS))  # Floating point roundoff only.


def _mean_lognormal(rng: random.Random, mean: float, sigma: float) -> float:
    # E[exp(N(-sigma²/2,sigma))] = 1. A reported mean is not a lognormal median.
    return mean * math.exp(rng.gauss(-.5 * sigma * sigma, sigma))


def generate(mix: str, seed: int, rate_rps: float, n: int = 800,
             output_scale: float = 1.0, tail_sigma: float = .7,
             output_budget: int = 8192, deadline_s: float = 120.0) -> list[dict]:
    """Return identical workload demand for all policies/model profiles.

    Changing rate only stretches arrival times; changing output_scale/budget
    cannot resample task types or inputs. n is arrival count, not a batch size.
    Output capping is visible in flags and raw lengths. The model-specific memory
    admission policy must handle oversize contexts; this generator never rejects.
    """
    if mix not in MIXES:
        raise ValueError(f"Unknown workload mix: {mix}")
    if type(seed) is not int or type(n) is not int or n <= 0:
        raise ValueError("seed must be integer and n must be a positive integer")
    _positive(rate_rps, "rate_rps")
    _positive(output_scale, "output_scale")
    _positive(tail_sigma, "tail_sigma", allow_zero=True)
    _positive(deadline_s, "deadline_s")
    if type(output_budget) is not int or output_budget < OUTPUT_MIN:
        raise ValueError("output_budget must be an integer >= 16")
    weights = MIXES[mix]
    if not math.isclose(sum(weights.values()), 1.0) or any(w < 0 for w in weights.values()):
        raise ValueError("Task proportions must be nonnegative and sum to one")
    arrival_rng = _stream(seed, "arrival")
    task_rng = _stream(seed, "task")
    input_rng = _stream(seed, "input")
    output_rng = _stream(seed, "output")
    result = []
    arrival = 0.0
    for index in range(n):
        arrival += arrival_rng.expovariate(rate_rps)
        task = _task(task_rng, weights)
        raw_input = max(1, int(round(_mean_lognormal(input_rng, TASKS[task], tail_sigma))))
        raw_output = max(1, int(round(_mean_lognormal(output_rng, OUTPUT_MEANS[task] * output_scale, OUTPUT_SIGMA))))
        incoming = max(INPUT_MIN, min(INPUT_CAP, raw_input))
        outgoing = max(OUTPUT_MIN, min(output_budget, raw_output))
        result.append({
            "id": f"{mix}-s{seed}-r{index:06d}",
            "arrival": arrival,
            "task": task,
            "input_tokens": incoming,
            "output_tokens": outgoing,
            "output_budget": output_budget,
            "deadline_s": float(deadline_s),
            "raw_input_tokens": raw_input,
            "raw_output_tokens": raw_output,
            "truncated_input": raw_input > INPUT_CAP,
            "floored_input": raw_input < INPUT_MIN,
            "capped_output": raw_output > output_budget,
            "floored_output": raw_output < OUTPUT_MIN,
        })
    return result


def make_reference_jobs(seed: int = 9000, n: int = 256,
                        mix: str = "production", **kwargs) -> list[dict]:
    """A reproducible independent calibration workload, with all arrivals at t=0."""
    rows = generate(mix, seed, 1.0, n=n, **kwargs)
    for row in rows:
        row["arrival"] = 0.0
    return rows


@lru_cache(maxsize=16)
def median_input(mix: str, tail_sigma: float = .7) -> float:
    """Synthetic median of 5,000 calibration draws; never call it a paper median."""
    rows = generate(mix, 9001, 1.0, n=5000, tail_sigma=tail_sigma)
    return float(statistics.median(row["input_tokens"] for row in rows))

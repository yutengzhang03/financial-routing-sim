"""A small, auditable M/G/c-style queue simulation.

This is deliberately NOT a token-level vLLM emulator. Each replica exposes B
effective FIFO concurrency slots, calibrated to a reference batch. The model
exposes this approximation instead of claiming continuous-batching fidelity.
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass
from typing import Any

H100_FP8_TFLOPS = 1979.0


@dataclass(frozen=True)
class Deployment:
    name: str
    replicas: int
    gpus_per_replica: int
    prefill_tokens_per_second: float
    tpot_seconds: float
    overhead_seconds: float
    reference_concurrency: int


@dataclass(frozen=True)
class Request:
    request_id: int
    arrival: float
    task: str
    routine: bool
    input_tokens: int
    output_tokens: int
    quality_uniform: float
    route_uniform: float


@dataclass
class Replica:
    """FCFS pool of identical effective servers; times are known completion times."""

    finish_times: list[float]

    def __post_init__(self) -> None:
        heapq.heapify(self.finish_times)

    def estimated_wait(self, now: float) -> float:
        # A free slot means no wait. Only when every slot is busy does FCFS put
        # the new arrival behind the latest of the current completion times.
        residuals = sorted(max(0.0, finish - now) for finish in self.finish_times)
        return 0.0 if residuals[0] == 0.0 else residuals[-1]

    def start_and_finish(self, arrival: float, service: float) -> tuple[float, float]:
        begin = max(arrival, self.finish_times[0])
        finish = begin + service
        heapq.heapreplace(self.finish_times, finish)
        return begin, finish


@dataclass
class Result:
    arrivals: int
    completed: int
    on_time: int
    timed_out: int
    correct: int
    correct_on_time: int
    waits: list[float]
    latencies: list[float]
    output_tokens: int
    routed: dict[str, int]
    overflow_requests: int = 0


def mean_workload(config: dict[str, Any]) -> tuple[float, float, float]:
    """Return mean input, mean output and routine fraction under the lognormal model."""
    tasks = config["workload"]["tasks"]
    input_mean = sum(t["weight"] * t["input_tokens_mean"] for t in tasks.values())
    # E[exp(sigma Z)] = exp(sigma^2 / 2), for Z ~ N(0, 1).
    output_mean = sum(
        t["weight"] * t["output_tokens_median"] * math.exp(t["output_tokens_sigma"] ** 2 / 2)
        for t in tasks.values()
    )
    routine = sum(t["weight"] for t in tasks.values() if t["routine"])
    return input_mean, output_mean, routine


def make_deployments(config: dict[str, Any], qwen_efficiency: float, pool: str) -> dict[str, Deployment]:
    raw = config["deployments"]
    counts = config["pools"][pool]
    if sum(counts[m] * raw[m]["gpus_per_replica"] for m in counts) != config["total_h100_gpus"]:
        raise ValueError(f"Pool {pool} violates the fixed GPU budget")
    q = raw["qwen"]
    compute_rate = H100_FP8_TFLOPS * 1e12 * q["prefill_efficiency"]
    prefill = compute_rate / (2 * q["active_params_billion"] * 1e9)
    # Decode compute scales with active batch; calibrate to the same B=30 as DeepSeek.
    compute_tpot = q["reference_concurrency"] * 2 * q["active_params_billion"] * 1e9 / (H100_FP8_TFLOPS * 1e12 * qwen_efficiency)
    memory_efficiency = q["decode_memory_efficiency"] * qwen_efficiency / 0.2
    memory_tpot = q["weight_memory_gb"] / (q["h100_memory_bandwidth_gb_s"] * memory_efficiency)
    tpot = max(compute_tpot, memory_tpot)
    d = raw["deepseek"]
    return {
        "qwen": Deployment("qwen", counts["qwen"], q["gpus_per_replica"], prefill, tpot, q["overhead_seconds"], q["reference_concurrency"]),
        "deepseek": Deployment(
            "deepseek", counts["deepseek"], d["gpus_per_replica"], d["prefill_tokens_per_second"],
            d["tpot_seconds"], max(0.0, d["ttft_seconds"] - 1000 / d["prefill_tokens_per_second"]), d["reference_concurrency"],
        ),
    }


def service_seconds(request: Request, deployment: Deployment) -> float:
    return (
        request.input_tokens / deployment.prefill_tokens_per_second
        + request.output_tokens * deployment.tpot_seconds
        + deployment.overhead_seconds
    )


def reference_capacity(config: dict[str, Any], qwen_efficiency: float) -> float:
    input_mean, output_mean, _ = mean_workload(config)
    proxy = Request(0, 0, "", False, round(input_mean), round(output_mean), 0, 0)
    deployments = make_deployments(config, qwen_efficiency, "mixed_rule")
    return sum(
        dep.replicas * dep.reference_concurrency / service_seconds(proxy, dep)
        for dep in deployments.values()
    )


def sample_requests(config: dict[str, Any], lam: float, seed: int) -> list[Request]:
    import random

    rng = random.Random(seed)
    tasks = config["workload"]["tasks"]
    names = list(tasks)
    end = config["warmup_seconds"] + config["measure_seconds"]
    requests: list[Request] = []
    arrival = rng.expovariate(lam)
    while arrival < end:
        task = rng.choices(names, weights=[tasks[n]["weight"] for n in names])[0]
        spec = tasks[task]
        # Lognormal is normalized to the requested mean input length.
        sigma = 0.35
        input_tokens = max(16, round(spec["input_tokens_mean"] * math.exp(rng.gauss(-sigma * sigma / 2, sigma))))
        output_tokens = max(8, round(spec["output_tokens_median"] * math.exp(rng.gauss(-spec["output_tokens_sigma"] ** 2 / 2, spec["output_tokens_sigma"]))))
        requests.append(Request(len(requests), arrival, task, spec["routine"], input_tokens, output_tokens, rng.random(), rng.random()))
        arrival += rng.expovariate(lam)
    return requests


def simulate(
    config: dict[str, Any], requests: list[Request], strategy: str, qwen_efficiency: float, quality_scenario: str
) -> Result:
    deployments = make_deployments(config, qwen_efficiency, strategy)
    queues = {
        name: Replica([0.0] * (dep.replicas * dep.reference_concurrency))
        for name, dep in deployments.items() if dep.replicas
    }
    quality = config["quality_scenarios"][quality_scenario]
    input_mean, output_mean, _ = mean_workload(config)
    mean_request = Request(0, 0, "", False, round(input_mean), round(output_mean), 0, 0)
    capacity = {
        name: dep.replicas * dep.reference_concurrency / service_seconds(mean_request, dep)
        for name, dep in deployments.items() if dep.replicas
    }
    # Random baseline is hardware/capacity balanced, not an artificially unstable 50/50 split.
    ds_share = capacity.get("deepseek", 0.0) / sum(capacity.values())
    routed = {name: 0 for name in deployments}
    output_tokens = 0
    on_time = timed_out = correct = correct_on_time = completed = 0
    waits: list[float] = []
    latencies: list[float] = []
    start = config["warmup_seconds"]
    end = start + config["measure_seconds"]
    switch_margin = config["routing"]["queue_switch_margin_seconds"]

    for request in requests:
        if request.arrival < start or request.arrival >= end:
            continue
        service = {name: service_seconds(request, dep) for name, dep in deployments.items() if dep.replicas}
        if strategy == "all_qwen":
            model = "qwen"
        elif strategy == "all_deepseek":
            model = "deepseek"
        elif strategy == "mixed_rule":
            model = "qwen" if request.routine else "deepseek"
        elif strategy == "random_mixed":
            model = "deepseek" if request.route_uniform < ds_share else "qwen"
        elif strategy == "queue_aware":
            model = "qwen"
            if not request.routine:
                qwen_wait = queues["qwen"].estimated_wait(request.arrival)
                deepseek_wait = queues["deepseek"].estimated_wait(request.arrival)
                if deepseek_wait <= qwen_wait + switch_margin:
                    model = "deepseek"
        else:
            raise ValueError(f"Unknown strategy {strategy}")
        queue = queues[model]
        begin, finish = queue.start_and_finish(request.arrival, service[model])
        routed[model] += 1
        latency = finish - request.arrival
        timely = latency <= config["deadline_seconds"]
        probability = quality[model]["routine" if request.routine else "hard"]
        is_correct = request.quality_uniform >= (1.0 - probability)
        # Pre-sampled output length represents work generated before timeout. A
        # timeout does not erase the request or its resource consumption.
        on_time += int(timely)
        timed_out += int(not timely)
        correct += int(is_correct)
        correct_on_time += int(timely and is_correct)
        completed += 1
        waits.append(max(0.0, begin - request.arrival))
        latencies.append(latency)
        output_tokens += request.output_tokens
    return Result(len([r for r in requests if start <= r.arrival < end]), completed, on_time, timed_out,
                  correct, correct_on_time, waits, latencies, output_tokens, routed)


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p * len(ordered)) - 1)]


def summarize(result: Result) -> dict[str, Any]:
    n = max(1, result.arrivals)
    ordered_waits = sorted(result.waits)
    ordered_latencies = sorted(result.latencies)
    return {
        "arrivals": result.arrivals,
        "completed": result.completed,
        "on_time_rate": result.on_time / n,
        "timeout_rate": result.timed_out / n,
        "accuracy_if_completed": result.correct / n,
        "correct_on_time_rate": result.correct_on_time / n,
        "mean_wait_seconds": sum(result.waits) / n,
        "p95_wait_seconds": ordered_waits[max(0, math.ceil(0.95 * len(ordered_waits)) - 1)] if ordered_waits else 0.0,
        "mean_latency_seconds": sum(result.latencies) / n,
        "p95_latency_seconds": ordered_latencies[max(0, math.ceil(0.95 * len(ordered_latencies)) - 1)] if ordered_latencies else 0.0,
        "output_tokens": result.output_tokens,
        "routed": result.routed,
        "accounting_balanced": result.completed == result.arrivals,
    }

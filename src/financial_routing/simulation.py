"""A small, auditable M/G/c-style queue simulation.

This is deliberately NOT a token-level vLLM emulator. Each replica exposes B
effective FIFO concurrency slots, calibrated to a reference batch. The model
exposes this approximation instead of claiming continuous-batching fidelity.
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field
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
    prefill_cache_hit_rate: float = 0.0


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
    deadline_seconds: float = 10.0


@dataclass
class Replica:
    """FCFS pool with an online estimator separated from exact scheduler state."""

    finish_times: list[float]
    prior_mean_service: float
    arrived: int = 0
    started: int = 0
    completed: int = 0
    completed_service_sum: float = 0.0
    history: list[tuple[float, float]] = field(default_factory=list)

    def __post_init__(self) -> None:
        heapq.heapify(self.finish_times)

    def observable_wait(self, now: float) -> float:
        """Estimate wait from active/queued counts and completed durations only.

        Exact finish times drive the environment scheduler but are never read by
        the router. Active count is observable; residual durations are not.
        """
        while self.history and self.history[0][0] <= now:
            _, service = heapq.heappop(self.history)
            self.completed += 1
            self.completed_service_sum += service
        active = self.started - self.completed
        queued = max(0, self.arrived - self.started)
        mean_service = (
            self.completed_service_sum / self.completed
            if self.completed else self.prior_mean_service
        )
        slots = len(self.finish_times)
        return queued * mean_service / slots + (mean_service if active >= slots else 0.0)

    def start_and_finish(self, arrival: float, service: float) -> tuple[float, float]:
        begin = max(arrival, self.finish_times[0])
        finish = begin + service
        heapq.heapreplace(self.finish_times, finish)
        self.started += 1
        heapq.heappush(self.history, (finish, service))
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
    trace: list[dict[str, Any]] = field(default_factory=list)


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


def mean_model_calls_per_task(config: dict[str, Any]) -> float:
    return sum(t["weight"] * t.get("model_calls_per_user_task", 1) for t in config["workload"]["tasks"].values())


def make_deployments(config: dict[str, Any], qwen_memory_efficiency: float, pool: str) -> dict[str, Deployment]:
    raw = config["deployments"]
    counts = config["pools"][pool]
    if sum(counts[m] * raw[m]["gpus_per_replica"] for m in counts) != config["total_h100_gpus"]:
        raise ValueError(f"Pool {pool} violates the fixed GPU budget")
    q = raw["qwen"]
    compute_rate = H100_FP8_TFLOPS * 1e12 * q["prefill_efficiency"]
    prefill = compute_rate / (2 * q["active_params_billion"] * 1e9)
    # Decode compute scales with active batch; calibrate to the same B=30 as DeepSeek.
    compute_tpot = q["reference_concurrency"] * 2 * q["active_params_billion"] * 1e9 / (H100_FP8_TFLOPS * 1e12 * q["prefill_efficiency"])
    memory_tpot = q["weight_memory_gb"] / (q["h100_memory_bandwidth_gb_s"] * qwen_memory_efficiency)
    tpot = max(compute_tpot, memory_tpot)
    d = raw["deepseek"]
    cache_hit_rate = config.get("prefill_cache_hit_rate", 0.0)
    return {
        "qwen": Deployment("qwen", counts["qwen"], q["gpus_per_replica"], prefill, tpot, q["overhead_seconds"], q["reference_concurrency"], cache_hit_rate),
        "deepseek": Deployment(
            "deepseek", counts["deepseek"], d["gpus_per_replica"], d["prefill_tokens_per_second"],
            d["tpot_seconds"], max(0.0, d["ttft_seconds"] - 1000 / d["prefill_tokens_per_second"]), d["reference_concurrency"], cache_hit_rate,
        ),
    }


def service_seconds(request: Request, deployment: Deployment) -> float:
    return (
        request.input_tokens * (1.0 - deployment.prefill_cache_hit_rate) / deployment.prefill_tokens_per_second
        + request.output_tokens * deployment.tpot_seconds
        + deployment.overhead_seconds
    )


def reference_capacity(config: dict[str, Any], qwen_memory_efficiency: float) -> float:
    """Ideal aggregate mixed-pool capacity, assuming perfectly splittable routing."""
    input_mean, output_mean, _ = mean_workload(config)
    proxy = Request(0, 0, "", False, round(input_mean), round(output_mean), 0, 0)
    deployments = make_deployments(config, qwen_memory_efficiency, "mixed_rule")
    return sum(
        dep.replicas * dep.reference_concurrency / service_seconds(proxy, dep)
        for dep in deployments.values()
    )


def strategy_capacities(config: dict[str, Any], qwen_memory_efficiency: float) -> dict[str, float]:
    """Capacity under each policy; static rules use conditional task lengths."""
    tasks = config["workload"]["tasks"]
    groups = {
        group: [t for t in tasks.values() if t["routine"] == (group == "routine")]
        for group in ("routine", "hard")
    }
    result: dict[str, float] = {}
    for strategy in config["pools"]:
        deployments = make_deployments(config, qwen_memory_efficiency, strategy)
        if strategy in ("all_qwen", "all_deepseek"):
            model = strategy.removeprefix("all_")
            result[strategy] = deployments[model].replicas * deployments[model].reference_concurrency / service_seconds(
                Request(0, 0, "", False, round(mean_workload(config)[0]), round(mean_workload(config)[1]), 0, 0), deployments[model]
            )
        elif strategy == "mixed_rule":
            legs = []
            for group, model in (("routine", "qwen"), ("hard", "deepseek")):
                weight = sum(t["weight"] for t in groups[group])
                if weight <= 0:
                    legs.append(math.inf)
                    continue
                input_mean = sum(t["weight"] * t["input_tokens_mean"] for t in groups[group]) / weight
                output_mean = sum(
                    t["weight"] * t["output_tokens_median"] * math.exp(t["output_tokens_sigma"] ** 2 / 2)
                    for t in groups[group]
                ) / weight
                dep = deployments[model]
                legs.append(dep.replicas * dep.reference_concurrency / weight / service_seconds(
                    Request(0, 0, "", False, round(input_mean), round(output_mean), 0, 0), dep
                ))
            result[strategy] = min(legs)
        else:
            # Capacity-balanced random and queue-aware routing can ideally use both legs.
            result[strategy] = sum(
                dep.replicas * dep.reference_concurrency / service_seconds(
                    Request(0, 0, "", False, round(mean_workload(config)[0]), round(mean_workload(config)[1]), 0, 0), dep
                )
                for dep in deployments.values()
            )
    return result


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
        sigma = config["workload"]["input_lognormal_sigma"]
        input_tokens = max(16, round(spec["input_tokens_mean"] * math.exp(rng.gauss(-sigma * sigma / 2, sigma))))
        output_tokens = max(8, round(spec["output_tokens_median"] * math.exp(rng.gauss(-spec["output_tokens_sigma"] ** 2 / 2, spec["output_tokens_sigma"]))))
        requests.append(Request(
            len(requests), arrival, task, spec["routine"], input_tokens, output_tokens,
            rng.random(), rng.random(), spec.get("deadline_seconds", config["deadline_seconds"]),
        ))
        arrival += rng.expovariate(lam)
    return requests


def simulate(
    config: dict[str, Any], requests: list[Request], strategy: str, qwen_memory_efficiency: float,
    quality_scenario: str, capture_trace: bool = False,
) -> Result:
    deployments = make_deployments(config, qwen_memory_efficiency, strategy)
    input_mean, output_mean, _ = mean_workload(config)
    mean_request = Request(0, 0, "", False, round(input_mean), round(output_mean), 0, 0)
    queues = {
        name: Replica(
            [0.0] * (dep.replicas * dep.reference_concurrency),
            prior_mean_service=service_seconds(mean_request, dep),
        )
        for name, dep in deployments.items() if dep.replicas
    }
    quality = config["quality_scenarios"][quality_scenario]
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
    trace: list[dict[str, Any]] = []

    measured_arrivals = 0
    for request in requests:
        if request.arrival >= end:
            break
        measured = request.arrival >= start
        measured_arrivals += int(measured)
        service = {name: service_seconds(request, dep) for name, dep in deployments.items() if dep.replicas}
        qwen_wait = deepseek_wait = None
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
            qwen_wait = queues["qwen"].observable_wait(request.arrival)
            deepseek_wait = queues["deepseek"].observable_wait(request.arrival)
            if request.routine:
                # Routine work prefers Qwen, but may spill to an idle/less busy
                # strong pool instead of building an unbounded weak-model queue.
                if deepseek_wait + switch_margin < qwen_wait:
                    model = "deepseek"
            elif deepseek_wait <= qwen_wait + switch_margin:
                model = "deepseek"
        else:
            raise ValueError(f"Unknown strategy {strategy}")
        queue = queues[model]
        queue.arrived += 1
        begin, finish = queue.start_and_finish(request.arrival, service[model])
        if not measured:
            continue
        routed[model] += 1
        latency = finish - request.arrival
        timely = latency <= request.deadline_seconds
        if capture_trace:
            trace.extend([
                {"t": request.arrival, "type": "arrive", "id": request.request_id, "task": request.task,
                 "input": request.input_tokens, "output": request.output_tokens},
                {"t": request.arrival, "type": "route", "id": request.request_id, "model": model,
                 "qwen_wait": qwen_wait, "deepseek_wait": deepseek_wait},
                {"t": begin, "type": "start", "id": request.request_id, "model": model, "service": service[model]},
                {"t": finish, "type": "finish", "id": request.request_id, "model": model,
                 "on_time": timely, "latency": latency},
            ])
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
    if capture_trace:
        priority = {"arrive": 0, "route": 1, "start": 2, "finish": 3}
        trace.sort(key=lambda event: (event["t"], priority[event["type"]], event["id"]))
    return Result(measured_arrivals, completed, on_time, timed_out,
                  correct, correct_on_time, waits, latencies, output_tokens, routed, trace=trace)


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
        "quality_rate_all_arrivals": result.correct / n,
        "accuracy_if_on_time": result.correct_on_time / max(1, result.on_time),
        "correct_on_time_rate": result.correct_on_time / n,
        "mean_wait_seconds": sum(result.waits) / n,
        "p95_wait_seconds": ordered_waits[max(0, math.ceil(0.95 * len(ordered_waits)) - 1)] if ordered_waits else 0.0,
        "mean_latency_seconds": sum(result.latencies) / n,
        "p95_latency_seconds": ordered_latencies[max(0, math.ceil(0.95 * len(ordered_latencies)) - 1)] if ordered_latencies else 0.0,
        "output_tokens": result.output_tokens,
        "routed": result.routed,
        "accounting_balanced": (
            result.completed == result.arrivals
            and result.on_time + result.timed_out == result.arrivals
            and sum(result.routed.values()) == result.arrivals
            and len(result.waits) == len(result.latencies) == result.arrivals
        ),
    }

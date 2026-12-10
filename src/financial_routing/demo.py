"""Request builders for the interactive demo.

The demo reuses the experiment simulator but shortens windows for UI latency.
All user-controlled values are validated and converted into an explicit config.
"""

from __future__ import annotations

import copy
import json
import math
import statistics
from pathlib import Path
from typing import Any

from .simulation import (
    Request, make_deployments, mean_model_calls_per_task, mean_workload, sample_requests,
    service_seconds, simulate, strategy_capacities, summarize,
)

ROOT = Path(__file__).resolve().parents[2]
SCENARIOS = {
    "benchmark": ROOT / "configs/week1.json",
    "production": ROOT / "configs/week1_production_code.json",
}
CACHE_POLICIES = {
    "release": {"label": "请求结束释放", "hit_rate": 0.0},
    "30s": {"label": "保留 30 秒", "hit_rate": 0.15},
    "5m": {"label": "保留 5 分钟", "hit_rate": 0.35},
}


def _number(settings: dict[str, Any], key: str, default: float, low: float, high: float) -> float:
    value = float(settings.get(key, default))
    if not math.isfinite(value):
        value = default
    return max(low, min(high, value))


def build_config(settings: dict[str, Any], *, dynamic: bool = False) -> dict[str, Any]:
    scenario = settings.get("scenario", "benchmark")
    if scenario not in SCENARIOS:
        raise ValueError("Unknown scenario")
    config = copy.deepcopy(json.loads(SCENARIOS[scenario].read_text()))
    config["name"] = f"demo-{scenario}"
    config["repetitions"] = 1 if dynamic else 3
    config["warmup_seconds"] = 5.0 if dynamic else 120.0
    config["measure_seconds"] = 20.0 if dynamic else 300.0
    config["seed"] = 20261210 if dynamic else 20261211

    total = int(config["total_h100_gpus"])
    strong_gpus = int(round(_number(settings, "strong_gpus", total / 4, 0, total) / 4.0) * 4)
    weak_gpus = total - strong_gpus
    strong_replicas = strong_gpus // config["deployments"]["deepseek"]["gpus_per_replica"]
    config["pools"] = {
        "all_qwen": {"qwen": total, "deepseek": 0},
        "all_deepseek": {"qwen": 0, "deepseek": total // config["deployments"]["deepseek"]["gpus_per_replica"]},
        "mixed_rule": {"qwen": weak_gpus, "deepseek": strong_replicas},
        "random_mixed": {"qwen": weak_gpus, "deepseek": strong_replicas},
        "queue_aware": {"qwen": weak_gpus, "deepseek": strong_replicas},
    }

    tasks = list(config["workload"]["tasks"].values())
    raw_weights = [_number(settings, f"weight_{i}", t["weight"], 0, 1) for i, t in enumerate(tasks)]
    if sum(raw_weights) <= 0:
        raw_weights = [1.0] * len(tasks)
    for task, weight in zip(tasks, raw_weights):
        task["weight"] = weight / sum(raw_weights)

    input_scale = _number(settings, "input_scale", 1.0, 0.25, 4.0)
    output_scale = _number(settings, "output_scale", 1.0, 0.25, 4.0)
    for task in tasks:
        task["input_tokens_mean"] = round(task["input_tokens_mean"] * input_scale)
        task["output_tokens_median"] = max(8, round(task["output_tokens_median"] * output_scale))

    efficiency = _number(settings, "qwen_memory_efficiency", 0.5, 0.25, 0.75)
    quality = settings.get("quality_scenario", "complementary")
    if quality not in config["quality_scenarios"]:
        quality = "complementary"
    cache_policy = settings.get("cache_policy", "release")
    if cache_policy not in CACHE_POLICIES:
        cache_policy = "release"
    config["prefill_cache_hit_rate"] = CACHE_POLICIES[cache_policy]["hit_rate"]
    worst_request_tokens = max(t["input_tokens_mean"] + t["output_tokens_median"] for t in tasks)
    deepseek_b = config["deployments"]["deepseek"]["reference_concurrency"]
    config["demo"] = {
        "kv_warning": worst_request_tokens * deepseek_b > 574611,
        "scenario": scenario, "strong_gpus": strong_gpus, "weak_gpus": weak_gpus,
        "strong_replicas": strong_replicas, "weak_replicas": weak_gpus,
        "input_scale": input_scale, "output_scale": output_scale,
        "qwen_memory_efficiency": efficiency, "quality_scenario": quality,
        "cache_policy": cache_policy, "cache_hit_rate": CACHE_POLICIES[cache_policy]["hit_rate"],
    }
    return config


def all_weak_capacity(config: dict[str, Any]) -> float:
    reference = copy.deepcopy(config)
    reference["pools"]["all_qwen"] = {"qwen": config["total_h100_gpus"], "deepseek": 0}
    deployment = make_deployments(reference, config["demo"]["qwen_memory_efficiency"], "all_qwen")["qwen"]
    input_mean, output_mean, _ = mean_workload(config)
    proxy = Request(0, 0.0, "", False, round(input_mean), round(output_mean), 0.0, 0.0)
    return deployment.replicas * deployment.reference_concurrency / service_seconds(proxy, deployment)


def feasible_strategies(config: dict[str, Any]) -> list[str]:
    if config["demo"]["strong_gpus"] == 0:
        return ["all_qwen", "all_deepseek"]
    if config["demo"]["weak_gpus"] == 0:
        return ["all_qwen", "all_deepseek"]
    return ["all_qwen", "all_deepseek", "mixed_rule", "random_mixed", "queue_aware"]


def _aggregate(rows: list[dict[str, Any]]) -> dict[str, Any]:
    keys = [k for k, v in rows[0].items() if isinstance(v, (int, float)) and k != "arrivals"]
    result = {key: statistics.mean(row[key] for row in rows) for key in keys}
    result["arrivals"] = round(statistics.mean(row["arrivals"] for row in rows), 1)
    result["routed"] = {
        model: round(statistics.mean(row["routed"].get(model, 0) for row in rows), 1)
        for model in rows[0]["routed"]
    }
    return result


def run_static(settings: dict[str, Any]) -> dict[str, Any]:
    config = build_config(settings)
    efficiency = config["demo"]["qwen_memory_efficiency"]
    base_capacity = all_weak_capacity(config)
    load = _number(settings, "load", 0.3, 0.02, 1.2)
    lam = base_capacity * load
    config["demo"]["load"] = load
    config["demo"]["arrival_rate"] = lam
    strategies = feasible_strategies(config)
    rows = []
    for seed_index in range(config["repetitions"]):
        requests = sample_requests(config, lam, config["seed"] + seed_index)
        for strategy in strategies:
            result = simulate(config, requests, strategy, efficiency, config["demo"]["quality_scenario"])
            rows.append({"strategy": strategy, **summarize(result)})
    summary = []
    for strategy in strategies:
        group = [row for row in rows if row["strategy"] == strategy]
        aggregate = {k: v for k, v in group[0].items() if k != "strategy"}
        summary.append({"strategy": strategy, **_aggregate([{**aggregate, "routed": row["routed"]} for row in group])})
    input_mean, output_mean, _ = mean_workload(config)
    capacity_config = copy.deepcopy(config)
    capacity_config["pools"] = {key: value for key, value in config["pools"].items() if key in strategies}
    capacities = strategy_capacities(capacity_config, efficiency)
    return {
        "config": config["demo"],
        "arrival_rate": lam,
        "all_weak_capacity": base_capacity,
        "mean_input_tokens": input_mean,
        "mean_output_tokens": output_mean,
        "mean_model_calls": mean_model_calls_per_task(config),
        "capacities": {k: v for k, v in capacities.items() if k in strategies and math.isfinite(v)},
        "summary": summary,
        "task_labels": list(config["workload"]["tasks"]),
        "task_weights": [t["weight"] for t in config["workload"]["tasks"].values()],
        "limitations": "UI uses 3 seeds / 300s measurement. Cache policy maps to an equivalent prefill hit-rate assumption, not a KV simulator.",
    }


def run_dynamic(settings: dict[str, Any]) -> dict[str, Any]:
    config = build_config(settings, dynamic=True)
    efficiency = config["demo"]["qwen_memory_efficiency"]
    base_capacity = all_weak_capacity(config)
    load = _number(settings, "load", 1.2, 0.05, 1.2)
    # Keep the animation legible; this cap affects display only, not static results.
    display_cap = 300.0 if config["demo"]["scenario"] == "benchmark" else 4.5
    lam = min(base_capacity * load, display_cap)
    config["demo"]["load"] = load
    config["demo"]["arrival_rate"] = lam
    config["demo"]["display_capped"] = base_capacity * load > display_cap
    strategy = "all_qwen" if config["demo"]["strong_gpus"] == 0 else "all_deepseek" if config["demo"]["weak_gpus"] == 0 else "queue_aware"
    requests = sample_requests(config, lam, config["seed"])
    result = simulate(config, requests, strategy, efficiency, config["demo"]["quality_scenario"], capture_trace=True)
    duration = max((event["t"] for event in result.trace), default=config["measure_seconds"])
    return {
        "config": config["demo"],
        "strategy": strategy,
        "arrival_rate": lam,
        "duration": duration,
        "events": result.trace,
        "summary": summarize(result),
        "deployments": {
            name: {"replicas": dep.replicas, "slots": dep.replicas * dep.reference_concurrency}
            for name, dep in make_deployments(config, efficiency, strategy).items() if dep.replicas
        },
        "limitations": "Animation caps the displayed request rate for readability. Cards are requests; service slots are representative, not one card per GPU.",
    }

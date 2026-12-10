from pathlib import Path

import pytest

from financial_routing.demo import build_config, feasible_strategies, run_dynamic
from financial_routing.simulation import Request, make_deployments, service_seconds

ROOT = Path(__file__).resolve().parents[1]


def test_demo_gpu_split_extremes_keep_fixed_budget():
    for strong_gpus in (0, 16, 48):
        config = build_config({"scenario": "benchmark", "strong_gpus": strong_gpus})
        for strategy in feasible_strategies(config):
            deployments = make_deployments(config, 0.5, strategy)
            assert sum(d.replicas * d.gpus_per_replica for d in deployments.values()) == 48


def test_demo_normalizes_task_weights_and_token_scales():
    config = build_config({
        "scenario": "benchmark", "weight_0": 0, "weight_1": 0.5, "weight_2": 0.25,
        "input_scale": 2, "output_scale": 0.5,
    })
    tasks = list(config["workload"]["tasks"].values())
    assert [t["weight"] for t in tasks] == pytest.approx([0, 2 / 3, 1 / 3])
    assert tasks[0]["input_tokens_mean"] == 3968
    assert tasks[0]["output_tokens_median"] == 60


def test_demo_flags_kv_extrapolation_risk():
    config = build_config({"scenario": "production", "input_scale": 4})
    assert config["demo"]["kv_warning"] is True


def test_cache_policy_reduces_effective_prefill():
    released = build_config({"cache_policy": "release"})
    cached = build_config({"cache_policy": "5m"})
    request = Request(0, 0, "FQC", True, 10000, 100, 0, 0)
    a = service_seconds(request, make_deployments(released, 0.5, "all_qwen")["qwen"])
    b = service_seconds(request, make_deployments(cached, 0.5, "all_qwen")["qwen"])
    assert b < a


def test_dynamic_trace_has_ordered_lifecycle_and_conservation():
    data = run_dynamic({
        "scenario": "production", "strong_gpus": 16, "load": 0.05,
        "weight_0": 0.5, "weight_1": 0.3, "weight_2": 0.2,
        "input_scale": 1, "output_scale": 1, "cache_policy": "release",
    })
    assert data["summary"]["accounting_balanced"]
    assert data["summary"]["arrivals"] > 0
    assert {event["type"] for event in data["events"]} == {"arrive", "route", "start", "finish"}
    assert data["events"] == sorted(data["events"], key=lambda e: (e["t"], {"arrive": 0, "route": 1, "start": 2, "finish": 3}[e["type"]], e["id"]))
    assert len([e for e in data["events"] if e["type"] == "arrive"]) == data["summary"]["arrivals"]

import json
from pathlib import Path

import pytest

from financial_routing.simulation import (
    Request, Replica, make_deployments, mean_model_calls_per_task, mean_workload, reference_capacity,
    sample_requests, service_seconds, simulate, strategy_capacities, summarize,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def config():
    return json.loads((ROOT / "configs/week1.json").read_text())


def test_pools_respect_fixed_gpu_budget(config):
    for pool in config["pools"]:
        deployments = make_deployments(config, 0.5, pool)
        assert sum(d.replicas * d.gpus_per_replica for d in deployments.values()) == 48


def test_pool_rejects_bad_budget(config):
    config["pools"]["all_qwen"]["qwen"] = 47
    with pytest.raises(ValueError, match="GPU budget"):
        make_deployments(config, 0.5, "all_qwen")


def test_single_server_scheduler():
    pool = Replica([0.0], prior_mean_service=3.0)
    begin, finish = pool.start_and_finish(2.0, 3.0)
    assert (begin, finish) == (2.0, 5.0)
    begin, _ = pool.start_and_finish(2.5, 1.0)
    assert begin == 5.0


def test_parallel_pool_starts_on_earliest_free_slot():
    pool = Replica([0.0, 10.0], prior_mean_service=2.0)
    begin, finish = pool.start_and_finish(1.0, 2.0)
    assert (begin, finish) == (1.0, 3.0)
    # Environment scheduling uses the earliest free slot, not the latest.
    assert pool.finish_times[0] == 3.0


def test_online_wait_estimator_does_not_use_exact_residuals():
    first = Replica([3.0, 10.0], prior_mean_service=5.0)
    second = Replica([2.9, 10.1], prior_mean_service=5.0)
    for pool in (first, second):
        pool.arrived = pool.started = 2
    # Same observable state and estimate despite different exact remaining times.
    assert first.observable_wait(1.0) == second.observable_wait(1.0) == 5.0
    # Queued work is estimated from completed mean service, never future output.
    first.arrived = 4
    assert first.observable_wait(1.0) == 10.0


def test_capacity_and_service_units(config):
    input_mean, output_mean, routine = mean_workload(config)
    assert input_mean == pytest.approx(1076.912, abs=0.01)
    assert output_mean > 180
    assert routine == pytest.approx(0.306)
    assert reference_capacity(config, 0.25) < reference_capacity(config, 0.5) < reference_capacity(config, 0.75)
    qwen = make_deployments(config, 0.5, "all_qwen")["qwen"]
    deepseek = make_deployments(config, 0.5, "all_deepseek")["deepseek"]
    assert qwen.tpot_seconds == pytest.approx(39.7 / (3350 * 0.5))
    mean_request = Request(0, 0, "", False, round(input_mean), round(output_mean), 0, 0)
    expected_mixed = 32 * 30 / service_seconds(mean_request, qwen) + 4 * 30 / service_seconds(mean_request, deepseek)
    assert reference_capacity(config, 0.5) == pytest.approx(expected_mixed)
    capacities = strategy_capacities(config, 0.5)
    assert capacities["mixed_rule"] < capacities["random_mixed"]
    assert 32.0 < capacities["mixed_rule"] < 40.0  # hard-conditional DeepSeek leg
    assert deepseek.reference_concurrency == 30
    reference_request = Request(0, 0, "", False, 1000, 150.6555, 0, 0)
    assert 30 / service_seconds(reference_request, deepseek) == pytest.approx(8.5876, abs=0.02)


def test_poisson_reproducibility_and_conservation(config):
    a = sample_requests(config, 10.0, 42)
    b = sample_requests(config, 10.0, 42)
    assert a == b
    assert all(x.arrival < y.arrival for x, y in zip(a, a[1:]))
    result = simulate(config, a, "all_qwen", 0.5, "equal")
    summary = summarize(result)
    assert summary["accounting_balanced"]
    assert summary["completed"] == summary["arrivals"]
    assert summary["on_time_rate"] + summary["timeout_rate"] == pytest.approx(1.0)
    assert sum(summary["routed"].values()) == summary["arrivals"]


def test_warmup_requests_enter_the_queue(config):
    config["warmup_seconds"] = 10.0
    config["measure_seconds"] = 10.0
    requests = [
        Request(i, i * 0.01, "CI", False, 100, 10000, 0.99, 0.5)
        for i in range(361)
    ]
    requests.append(Request(361, 10.1, "CI", False, 100, 10, 0.99, 0.5))
    result = summarize(simulate(config, requests, "all_deepseek", 0.5, "equal"))
    assert result["arrivals"] == 1
    assert result["mean_wait_seconds"] > 200.0


def test_routing_never_reads_future_quality(config):
    requests = [Request(0, 0.0, "CI", False, 2000, 200, 0.99, 0.5)]
    config["warmup_seconds"] = 0.0
    config["measure_seconds"] = 1.0
    low = simulate(config, requests, "mixed_rule", 0.5, "complementary")
    high = simulate(config, requests, "mixed_rule", 0.5, "equal")
    assert low.routed == high.routed


def test_production_code_profile_budget_and_token_model():
    config = json.loads((ROOT / "configs/week1_production_code.json").read_text())
    assert config["total_h100_gpus"] == 48
    assert mean_model_calls_per_task(config) == pytest.approx(2.4)
    input_mean, output_mean, _ = mean_workload(config)
    assert input_mean == pytest.approx(39200)
    assert 1500 < output_mean < 1600
    for pool in config["pools"]:
        deployments = make_deployments(config, 0.5, pool)
        assert sum(d.replicas * d.gpus_per_replica for d in deployments.values()) == 48
    # Worst fixed context plus mean output fits the published DS KV pool at B=4.
    assert 4 * (128000 + 5000) < 574611


def test_timeout_is_not_dropped(config):
    requests = [Request(0, 0.0, "CI", False, 100, 100, 0.5, 0.5, deadline_seconds=0.0)]
    config["warmup_seconds"] = 0.0
    config["measure_seconds"] = 1.0
    config["deadline_seconds"] = 0.0
    result = summarize(simulate(config, requests, "all_deepseek", 0.5, "equal"))
    assert result["arrivals"] == result["completed"] == 1
    assert result["timeout_rate"] == 1
    assert result["correct_on_time_rate"] == 0
    assert result["accounting_balanced"]

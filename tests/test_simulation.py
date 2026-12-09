import json
from pathlib import Path

import pytest

from financial_routing.simulation import (
    Request, Replica, make_deployments, mean_workload, reference_capacity,
    sample_requests, service_seconds, simulate, summarize,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def config():
    return json.loads((ROOT / "configs/week1.json").read_text())


def test_pools_respect_fixed_gpu_budget(config):
    for pool in config["pools"]:
        deployments = make_deployments(config, 0.2, pool)
        assert sum(d.replicas * d.gpus_per_replica for d in deployments.values()) == 12


def test_pool_rejects_bad_budget(config):
    config["pools"]["all_qwen"]["qwen"] = 11
    with pytest.raises(ValueError, match="GPU budget"):
        make_deployments(config, 0.2, "all_qwen")


def test_erlang_c_reduces_to_single_server():
    pool = Replica([0.0])
    begin, finish = pool.start_and_finish(2.0, 3.0)
    assert (begin, finish) == (2.0, 5.0)
    assert pool.estimated_wait(2.5) == 2.5
    begin, _ = pool.start_and_finish(2.5, 1.0)
    assert begin == 5.0


def test_parallel_pool_starts_on_earliest_free_slot():
    pool = Replica([0.0, 10.0])
    begin, finish = pool.start_and_finish(1.0, 2.0)
    assert (begin, finish) == (1.0, 3.0)
    assert pool.estimated_wait(1.0) == 9.0  # both slots are now busy
    assert Replica([0.0, 10.0]).estimated_wait(1.0) == 0.0
    busy_pool = Replica([10.0, 12.0])
    assert busy_pool.estimated_wait(1.0) == 11.0


def test_capacity_and_service_units(config):
    input_mean, output_mean, routine = mean_workload(config)
    assert input_mean == pytest.approx(1076.912, abs=0.01)
    assert output_mean > 180
    assert routine == pytest.approx(0.306)
    assert reference_capacity(config, 0.1) < reference_capacity(config, 0.2) < reference_capacity(config, 0.3)
    qwen = make_deployments(config, 0.2, "all_qwen")["qwen"]
    deepseek = make_deployments(config, 0.2, "all_deepseek")["deepseek"]
    # Memory-bound decode: 39.7 GB / (3.35 TB/s * 0.5), not compute-only.
    assert qwen.tpot_seconds == pytest.approx(39.7 / (3350 * 0.5))
    # Reference batch=30 contributes 30 effective slots per replica; reference
    # capacity is the sum of both pools in the fixed-budget mixed deployment.
    mean_request = Request(0, 0, "", False, round(input_mean), round(output_mean), 0, 0)
    expected_mixed = 8 * 30 / service_seconds(mean_request, qwen) + 30 / service_seconds(mean_request, deepseek)
    assert reference_capacity(config, 0.2) == pytest.approx(expected_mixed)
    assert deepseek.reference_concurrency == 30
    # The calibration reproduces the published RPS to rounding error.
    reference_request = Request(0, 0, "", False, 1000, 150.6555, 0, 0)
    assert 30 / service_seconds(reference_request, deepseek) == pytest.approx(8.5876, abs=0.02)


def test_poisson_reproducibility_and_conservation(config):
    a = sample_requests(config, 10.0, 42)
    b = sample_requests(config, 10.0, 42)
    assert a == b
    assert all(x.arrival < y.arrival for x, y in zip(a, a[1:]))
    config["repetitions"] = 1
    result = simulate(config, a, "all_qwen", 0.2, "equal")
    summary = summarize(result)
    assert summary["accounting_balanced"]
    assert summary["completed"] == summary["arrivals"]
    assert summary["on_time_rate"] + summary["timeout_rate"] == pytest.approx(1.0)


def test_routing_never_reads_future_quality(config):
    requests = [Request(0, 0.0, "CI", False, 2000, 200, 0.99, 0.5)]
    config["warmup_seconds"] = 0.0
    config["measure_seconds"] = 1.0
    low = simulate(config, requests, "mixed_rule", 0.2, "complementary")
    high = simulate(config, requests, "mixed_rule", 0.2, "equal")
    assert low.routed == high.routed


def test_timeout_is_not_dropped(config):
    requests = [Request(0, 0.0, "CI", False, 100, 100, 0.5, 0.5)]
    config["warmup_seconds"] = 0.0
    config["measure_seconds"] = 1.0
    config["deadline_seconds"] = 0.0
    result = summarize(simulate(config, requests, "all_deepseek", 0.2, "equal"))
    assert result["arrivals"] == result["completed"] == result["timeout_rate"] == 1
    assert result["correct_on_time_rate"] == 0

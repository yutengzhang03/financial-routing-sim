"""CPU-only sensitivity experiment for dependent calls in a mixed H/M/L cluster."""

import argparse
import csv
import hashlib
import json
import random
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, astuple, dataclass
from functools import lru_cache
from itertools import product
from pathlib import Path

from week1.demo.replay_engine import simulate
from week1.engine import percentile
from week2.baseline.day3 import CASES, DEADLINE, FACTORS, HORIZON, LAYOUT, SEEDS, SETTINGS, csv_write, digest
from week2.baseline.replay import CONFIG, PREFILL, SOURCE, Task, profiles

ROOT = CONFIG.parent / "baseline" / "d4"
D3 = json.loads((CONFIG.parent / "baseline" / "d3/config.json").read_text())
if (
    D3.get("prefill_tokens_s") != PREFILL
    or D3["workflow_sha256"] != hashlib.sha256(CONFIG.read_bytes()).hexdigest()
    or D3["length_sha256"] != hashlib.sha256(SOURCE.read_bytes()).hexdigest()
):
    raise ValueError("Recalibrate the W2 deployment with python3 -m week2.baseline.day3 before running D4")
RATES = {m: D3["reference"][m]["reference_tasks_s"] for m in LAYOUT}
BASE_ERROR = 0.40
DETECT = 0.80
REPAIR_OUTPUT = 3000
PREFIX_SLOT = 256 * 2**20
TTL = 30.0
with (ROOT / "prefixes.csv").open() as f:
    PREFIXES = {
        (r["model"], r["case"], int(r["turn"])): int(r["shared_input_prefix"]) for r in csv.DictReader(f)
    }


@dataclass(frozen=True)
class Scenario:
    policy: str
    errors: bool = False
    reduction: float = 0.0
    extra: float = 1.0
    cache: str = "free_cold"


@lru_cache(maxsize=24)
def cohort(load, seed, *, rate=None, horizon=HORIZON):
    timing, sampling, binding = (random.Random(seed + n) for n in (0, 1000, 2000))
    tasks = []
    if rate is None:
        rate = sum(RATES.values()) * FACTORS[load]
    now = timing.expovariate(rate)
    while now < horizon:
        case = sampling.choice(D3["evaluation_cases"])
        model = binding.choices(list(RATES), weights=list(RATES.values()))[0]
        tasks.append(Task(f"t{len(tasks):05}", case, model, now))
        now += timing.expovariate(rate)
    return tasks


@lru_cache(maxsize=None)
def bills(case, model, policy, extra):
    profile = SETTINGS["models"][model]
    light = profile["levels"][profile["roles"]["light"]]
    base = min(light["demand"], light["cap"])
    rows = []
    for t in CASES[case, model]:
        if policy == "task":
            role = CASES[case, model][0]["role"]
        elif policy == "cascade":
            role = "light"
        else:
            role = t["role"] if policy == "step" else policy
        level = profile["roles"][role]
        effort = profile["levels"][level]
        nominal = min(effort["demand"], effort["cap"])
        thinking = min(effort["cap"], round(base + extra * (nominal - base)))
        rows.append((level, thinking, int(t["reference"]), int(t["input"]), t["role"] == "review"))
    return tuple(rows)


def draws(seed, task_id):
    rng = random.Random(digest([seed, task_id, "first_review"]))
    return rng.random(), rng.random()


def execute(
    tasks,
    seed,
    scenario,
    horizon=HORIZON,
    deadline=DEADLINE,
    *,
    keep_trace=False,
    observe_peers=False,
    deployment=None,
    layout=None,
    input_tokens=None,
    visible_tokens=None,
    concurrency=16,
    batch_tokens=2048,
    detection=DETECT,
):
    calls, final, offered = {}, {}, Counter()
    check_index, outcomes, demands = {}, {}, {}
    upgrades = set()
    if scenario.cache != "free_cold" and (input_tokens or visible_tokens):
        raise ValueError("Overridden token lengths require cold prefixes")
    for t in tasks:
        plan = bills(t.case, t.model, scenario.policy, scenario.extra)
        if input_tokens or visible_tokens:
            plan = [
                (level, thought, visible_tokens or visible, input_tokens or prompt, review)
                for level, thought, visible, prompt, review in plan
            ]
        demands[t.id] = plan
        first = next((i for i, row in enumerate(plan) if row[4]), None)
        check_index[t.id] = first
        error_u, detection_u = draws(seed, t.id)
        # One paired latent draw models whether raising effort would fix a flagged answer.
        high = SETTINGS["models"][t.model]["roles"]["review"]
        checked = scenario.errors and first is not None
        if scenario.policy == "cascade" and checked and error_u < BASE_ERROR and detection_u < detection:
            upgrades.add(t.id)
            upgrade = bills(t.case, t.model, "review", scenario.extra)[first]
            offered["upgrade"] += upgrade[1] + plan[first][2]
            offered["upgrade_thinking"] += upgrade[1]
        uses_high = checked and (plan[first][0] == high or t.id in upgrades)
        risk = BASE_ERROR - (scenario.reduction if uses_high else 0)
        error = checked and error_u < risk
        outcomes[t.id] = (error, error and detection_u < detection)
        offered["eligible"] += first is not None
        offered["repairs"] += outcomes[t.id][1]
        offered["undetected"] += error and not outcomes[t.id][1]
        offered["thinking"] += sum(r[1] for r in plan)
        offered["visible"] += sum(r[2] for r in plan)

    def release(t, index, repair=False, previous=None, upgrade=False):
        level, thinking, visible, input_n, _ = demands[t.id][index]
        if upgrade:
            level, thinking, *_ = bills(t.case, t.model, "review", scenario.extra)[index]
        cap = SETTINGS["models"][t.model]["levels"][level]["cap"]
        if repair:
            # One corrective verification call, with a 16-token diagnostic suffix.
            level = "repair"
            thinking = REPAIR_OUTPUT - visible
            cap = thinking
            input_n += 16
        suffix = "r" if repair else "u" if upgrade else ""
        call_id = f"{t.id}/{index+1}{suffix}"
        prefix = 0
        if previous is not None:
            old_level = calls[previous][3]
            # A dedicated repair template is incompatible with normal effort templates.
            if level == old_level:
                prefix = PREFIXES[t.model, t.case, index + 1]
        calls[call_id] = (t, index, repair, level, thinking, visible, previous)
        return dict(
            id=call_id,
            task=t.id,
            model=t.model,
            input_tokens=input_n,
            shared_prefix=prefix,
            output_budget=cap + max(visible, SETTINGS["assumptions"]["visible_budget_per_call"]),
            output_tokens=thinking + visible,
            deadline_s=deadline,
        )

    def successor(call_id):
        t, index, repair, *_ = calls[call_id]
        if index == check_index[t.id] and t.id in upgrades and not repair and not call_id.endswith("u"):
            return release(t, index, previous=call_id, upgrade=True)
        if not repair and index == check_index[t.id] and outcomes[t.id][1]:
            return release(t, index, True, call_id)
        if index + 1 < len(demands[t.id]):
            return release(t, index + 1, previous=call_id)
        final[t.id] = call_id
        return None

    requests = [dict(release(t, 0), arrival=t.arrival) for t in tasks]
    out = simulate(
        requests,
        profiles() if deployment is None else deployment,
        LAYOUT if layout is None else layout,
        "locked",
        max_num_seqs=concurrency,
        max_num_batched_tokens=batch_tokens,
        observation_s=horizon,
        drain_s=0,
        kv_policy="incremental",
        censor_at_horizon=True,
        trace=True,
        on_complete=successor,
        session_affinity=scenario.cache != "free_cold",
        prefix_slot_bytes=PREFIX_SLOT if scenario.cache == "sticky_warm" else 0,
        prefix_ttl_s=TTL,
    )
    rows = {r["id"]: r for r in out["trace"]}
    completed = {tid: rows[key]["completion"] for tid, key in final.items()}
    mature = [t for t in tasks if t.arrival + deadline <= horizon]
    ontime = sum(t.id in completed and completed[t.id] <= t.arrival + deadline for t in mature)
    accounting = Counter()
    for key, r in rows.items():
        t, i, repair, level, think, visible, parent = calls[key]
        assert r["model"] == t.model
        if parent:
            assert rows[parent]["completion"] == r["arrival"]
            if scenario.cache != "free_cold":
                assert rows[parent]["replica"] == r["replica"]
        if repair:
            accounting["repair_submitted"] += 1
            accounting["repair_generated"] += r["generated"]
        else:
            accounting["thinking"] += min(r["generated"], think)
            accounting["visible"] += max(0, r["generated"] - think)
            if i == check_index[t.id] and r["status"] == "complete":
                error, detected = outcomes[t.id]
                accounting["undetected"] += error and not detected
        cached = r.get("cached_input", 0)
        accounting["eligible_cache_calls"] += bool(parent and level == calls[parent][3])
        accounting["cache_hits"] += cached > 0
        accounting["cache_saved"] += cached
        accounting["logical_input_processed"] += min(r["input_tokens"], r["computed_context_high_water"])
    n = len(tasks)
    metrics = out["metrics"]
    prefill = sum(metrics["prefill_tokens_" + m] for m in LAYOUT)
    assert (
        prefill + accounting["cache_saved"]
        == accounting["logical_input_processed"] + metrics["recompute_tokens"]
    )
    assert metrics["generated_output_tokens"] == sum(
        accounting[k] for k in ("thinking", "visible", "repair_generated")
    )
    results = dict(
        **asdict(scenario),
        seed=seed,
        cohort_hash=digest([astuple(t) for t in tasks]),
        tasks=n,
        complete=len(final),
        pending=n - len(final),
        rejected=metrics["rejected"],
        mature=len(mature),
        ontime=ontime,
        throughput=len(final) / horizon,
        ontime_rate=ontime / len(mature) if mature else None,
        coverage=len(final) / n,
        p95_complete=percentile([completed[t.id] - t.arrival for t in tasks if t.id in final], 0.95),
        offered_eligible=offered["eligible"],
        offered_repair=offered["repairs"],
        offered_undetected=offered["undetected"],
        offered_tokens=(
            offered["thinking"] + offered["visible"] + offered["upgrade"] + offered["repairs"] * REPAIR_OUTPUT
        )
        / n,
        offered_thinking=(offered["thinking"] + offered["upgrade_thinking"]) / n,
        generated=metrics["generated_output_tokens"],
        thinking=accounting["thinking"],
        visible=accounting["visible"],
        repair_generated=accounting["repair_generated"],
        repair_submitted=accounting["repair_submitted"],
        undetected=accounting["undetected"],
        prefill=prefill,
        recompute=metrics["recompute_tokens"],
        cache_saved=accounting["cache_saved"],
        cache_hits=accounting["cache_hits"],
        compatible_successors=accounting["eligible_cache_calls"],
        waiting_calls=metrics["waiting_at_horizon"],
        gpu_busy_s=metrics["gpu_busy_seconds"],
    )
    for model in LAYOUT:
        pool = [t for t in tasks if t.model == model]
        results["offered_" + model] = len(pool)
        results["complete_" + model] = sum(t.id in final for t in pool)
    assert metrics["rejected"] == 0 and sum(results["complete_" + m] for m in LAYOUT) == len(final)
    if observe_peers:
        peers = {t.id for t in tasks if check_index[t.id] is None}
        mature_peers = [t for t in mature if t.id in peers]
        # Include waiting already incurred by calls still waiting at cutoff.
        waits = sum(
            r["queue_wait"]
            + (horizon - r["queued_since"] if r["status"] == "pending" and not r["resident"] else 0.0)
            for key, r in rows.items()
            if calls[key][0].id in peers
        )
        results.update(
            peers=len(peers),
            peers_mature=len(mature_peers),
            peer_coverage=sum(i in completed for i in peers) / len(peers),
            peer_ontime=sum(
                t.id in completed and completed[t.id] <= t.arrival + deadline for t in mature_peers
            )
            / len(mature_peers),
            peer_wait_per_arrival=waits / len(peers),
        )
    if keep_trace:
        results["trace"] = [
            dict(
                id=k,
                level=calls[k][3],
                parent=calls[k][6],
                model=r["model"],
                replica=r["replica"],
                arrival=r["arrival"],
                done=r["completion"],
                start=r["start_prefill"],
                queue_wait=r["queue_wait"],
                recompute=r["recompute_tokens"],
                input=r["input_tokens"],
                cached=r.get("cached_input", 0),
                output=r["generated"],
            )
            for k, r in rows.items()
        ]
    return results


def scenarios(load):
    # Paired one-factor interventions; light baseline is identical across error reductions.
    cells = [Scenario(p) for p in ("light", "step", "review")]
    cells += [Scenario("light", True)] + [Scenario("step", True, d) for d in (0.0, 0.20, 0.40)]
    if load == "near":
        cells += [Scenario("step", True, 0.20, x) for x in (0.5, 1.5)]
    if load in ("near", "heavy"):
        cells += [
            Scenario(p, True, 0.20 if p == "step" else 0, cache=c)
            for p, c in product(("light", "step"), ("sticky_cold", "sticky_warm"))
        ]
    return cells


def boundary_cells(load):
    return [Scenario("step", True, d) for d in (0.25, 0.30)] if load in ("near", "heavy") else []


def run_job(job):
    load, seed, scenario = job
    return dict(load=load, **execute(cohort(load, seed), seed, scenario))


def peer_job(job):
    load, seed, scenario = job
    row = execute(cohort(load, seed), seed, scenario, observe_peers=True)
    fields = (
        "seed",
        "cohort_hash",
        "complete",
        "throughput",
        "peers",
        "peers_mature",
        "peer_coverage",
        "peer_ontime",
        "peer_wait_per_arrival",
    )
    return dict(load=load, **asdict(scenario), **{k: row[k] for k in fields})


def peer_controls():
    return [
        Scenario("light"),
        Scenario("light", True),
        Scenario("step", True, 0.20),
        Scenario("step", True, 0.40),
    ]


def write_config(out):
    settings = dict(
        seeds=SEEDS,
        horizon=HORIZON,
        deadline=DEADLINE,
        replicas=LAYOUT,
        reference_rates=RATES,
        prefill_tokens_s=D3["prefill_tokens_s"],
        load_factors=FACTORS,
        base_error=BASE_ERROR,
        detection=DETECT,
        repair_output=REPAIR_OUTPUT,
        slot_bytes_per_rank=PREFIX_SLOT,
        ttl_s=TTL,
        scenarios={k: [asdict(s) for s in scenarios(k)] for k in FACTORS},
        boundary={k: [asdict(s) for s in boundary_cells(k)] for k in FACTORS},
        peer_controls=[asdict(s) for s in peer_controls()],
        thinking_scales=[0.5, 1.0, 1.5],
        repair_diagnostic_input_tokens=16,
        block_tokens=16,
        hashes={
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (SOURCE, ROOT / "prefixes.csv", CONFIG, CONFIG.parent / "baseline" / "d3/config.json")
        },
    )
    (out / "config.json").write_text(json.dumps(settings, indent=2) + "\n")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--workers", type=int, default=4)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--peers-only", action="store_true")
    mode.add_argument("--boundary-only", action="store_true")
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    jobs = [(load, seed, scenario) for load in FACTORS for scenario in scenarios(load) for seed in SEEDS]
    if args.boundary_only:
        probe = [(l, s, c) for l in FACTORS for c in boundary_cells(l) for s in SEEDS]
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            csv_write(args.out / "boundary.csv", list(pool.map(run_job, probe)))
        return
    if args.peers_only:
        peer_jobs = [("heavy", s, c) for c in peer_controls() for s in SEEDS]
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            csv_write(args.out / "peers.csv", list(pool.map(peer_job, peer_jobs)))
        return
    with ProcessPoolExecutor(max_workers=args.workers) as pool, (args.out / "runs.csv").open(
        "w", newline=""
    ) as f:
        for i, row in enumerate(pool.map(run_job, jobs)):
            if not i:
                writer = csv.DictWriter(f, fieldnames=row, lineterminator="\n")
                writer.writeheader()
            writer.writerow(row)
            f.flush()
            if (i + 1) % 10 == 0:
                print(f"{i+1}/{len(jobs)}", flush=True)
    write_config(args.out)


if __name__ == "__main__":
    main()

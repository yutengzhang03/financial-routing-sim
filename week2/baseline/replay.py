"""Replay dependent ConvFinQA calls on a shared continuous-batching clock."""
import argparse
import csv
import gzip
import hashlib
import json
import random
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from week1.demo.replay_engine import simulate
from week1.demo.three_tier import profiles as week1_profiles
from week1.engine import percentile
from week2.ledger import CONFIG, benchmark_turn

SOURCE = CONFIG.parent / "benchmark" / "turn_lengths.csv"
EXAMPLE = "Single_MRO/2007/page_134.pdf-1"


PREFILL = json.loads(CONFIG.read_text())["assumptions"]["prefill_tokens_s"]


def profiles():
    """Apply the W2 per-replica rates without changing the W1 demo."""
    deployment = week1_profiles()
    for model, profile in deployment.items():
        profile["prefill_tokens_per_second"] = PREFILL[model]["center"]
    return deployment


@dataclass(frozen=True)
class Task:
    id: str
    case: str
    model: str
    arrival: float


def load_turns():
    cases = defaultdict(list)
    with SOURCE.open() as file:
        for row in csv.DictReader(file):
            turns = cases[row["task_id"], row["model"]]
            if int(row["turn"]) != len(turns) + 1:
                raise ValueError("Non-contiguous benchmark turns")
            turns.append(row)
    return cases


def replay(tasks, cases, policy, horizon, task_deadline=120.0, *, level_selector=None):
    """Bind models at entry. Only a completion event releases a successor."""
    config = json.loads(CONFIG.read_text())
    deployment = profiles()
    cards = config["assumptions"]["gpu_allocation_H_M_L"]
    layout = {m: count // deployment[m]["gpus"] for m, count in zip("HML", cards, strict=True)}
    steps = {}
    if len({t.id for t in tasks}) != len(tasks):
        raise ValueError("Task IDs must be unique")

    def release(task, index):
        turn = cases[task.case, task.model][index]
        choice = level_selector(task, index) if level_selector else policy
        bill = benchmark_turn(config["models"][task.model], turn, choice)
        call_id = f"{task.id}/{bill['turn']}"
        steps[call_id] = (task, index, bill)
        return dict(id=call_id, task=task.id, model=task.model, input_tokens=bill["input"],
                    output_tokens=bill["generated"], deadline_s=task_deadline,
                    output_budget=bill["thinking_cap"] + config["assumptions"]["visible_budget_per_call"])

    def successor(call_id):
        task, index, _ = steps[call_id]
        if index + 1 < len(cases[task.case, task.model]):
            return release(task, index + 1)
        return None

    initial = [dict(release(t, 0), arrival=t.arrival) for t in tasks]
    result = simulate(initial, deployment, layout, "locked", observation_s=horizon,
                      censor_at_horizon=True, drain_s=0, on_complete=successor,
                      kv_policy="incremental", trace=True)
    by_task = defaultdict(list)
    for row in result["trace"]:
        task, index, bill = steps[row["id"]]
        generated = row["generated"]
        thinking = min(generated, bill["thinking"])
        # Count cold input positions actually committed, excluding decode/recompute work.
        processed = min(bill["input"], row["computed_context_high_water"])
        by_task[task.id].append(dict(
            turn=index+1, call_id=row["id"], predecessor=f"{task.id}/{index}" if index else None,
            model=task.model, replica=row["replica"], level=bill["level"],
            observed_role=cases[task.case, task.model][index]["role"], status=row["status"],
            enqueued_s=row["arrival"], start_s=row["start_prefill"], completed_s=row["completion"],
            wait_s=row["wait_s"], first_generated_token_s=row["first_token"],
            planned_input=bill["input"], planned_reference=bill["visible"], planned_thinking=bill["thinking"],
            input_processed=processed, recompute_tokens=row["recompute_tokens"],
            generated_thinking=thinking, generated_visible=generated-thinking, generated=generated))
        if row["model"] is not None and row["model"] != task.model:
            raise AssertionError("Task changed model")
    traces = []
    for task in tasks:
        calls = by_task[task.id]
        total = len(cases[task.case, task.model])
        last = calls[-1]
        completed = last["completed_s"] if len(calls) == total else None
        if completed is not None:
            status = "complete"
        elif last["status"] == "rejected":
            status = "rejected"
        else:
            status = "in_progress"
        for previous, following in zip(calls, calls[1:]):
            assert previous["completed_s"] == following["enqueued_s"]
        traces.append(dict(task_id=task.id, case_id=task.case, model=task.model,
                           arrival_s=task.arrival, deadline_s=task.arrival+task_deadline,
                           status=status, completed_s=completed,
                           latency_s=completed-task.arrival if completed is not None else None,
                           unreleased_turns=total-len(calls), turns=calls))
    finished = [task for task in traces if task["status"] == "complete"]
    met = sum(t["completed_s"] <= t["deadline_s"] for t in finished)
    pending = sum(t["status"] == "in_progress" and horizon < t["deadline_s"] for t in traces)
    missed = len(tasks) - met - pending
    latencies = [t["latency_s"] for t in finished]
    calls = result["trace"]
    totals = {k: sum(turn[k] for task in traces for turn in task["turns"])
              for k in ("input_processed","generated_thinking","generated_visible","generated","recompute_tokens")}
    assert totals["generated"] == result["metrics"]["generated_output_tokens"]
    summary = dict(tasks=len(tasks), complete=len(finished), in_progress=sum(t["status"]=="in_progress" for t in traces),
                   rejected=sum(t["status"]=="rejected" for t in traces), calls_submitted=len(calls),
                   calls_complete=sum(r["status"]=="complete" for r in calls),
                   calls_waiting=result["metrics"]["waiting_at_horizon"], calls_running=result["metrics"]["running_at_horizon"],
                   unreleased_turns=sum(t["unreleased_turns"] for t in traces),
                   completed_tasks_per_s=len(finished)/horizon, latency_coverage=len(finished)/len(tasks),
                   completed_subset_p95_s=percentile(latencies,.95),
                   full_task_p95_s=percentile(latencies,.95) if len(finished)==len(tasks) else None,
                   deadline_met=met, deadline_missed=missed, deadline_pending=len(tasks)-met-missed,
                   max_decode_batch={m:result["metrics"]["max_decode_batch_"+m] for m in layout},
                   gpu_busy_s=result["metrics"]["gpu_busy_seconds"], **totals)
    return dict(policy=policy, observation_s=horizon, task_deadline_s=task_deadline, gpu_cards=cards,
                benchmark_sha256=hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
                config_sha256=hashlib.sha256(CONFIG.read_bytes()).hexdigest(), summary=summary, tasks=traces)


def cohort(cases, seed, horizon, rate):
    arrivals = random.Random(seed)
    sampling = random.Random(seed+1)
    available = sorted(case for case, model in cases if model == "M")
    tasks = []
    now = arrivals.expovariate(rate)
    while now < horizon:
        tasks.append(Task(f"t{len(tasks)+1:04}", sampling.choice(available), "M", now))
        now += arrivals.expovariate(rate)
    return tasks


def show_trace(path, task_id):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as file:
        output = json.load(file)
    task = next((entry for entry in output["tasks"] if entry["task_id"] == task_id), None)
    if task is None:
        raise ValueError(f"No task {task_id} in {path}")
    print(task["task_id"], task["case_id"], task["model"], task["status"])
    print("turn  effort  replica  enqueued_s  start_s  completed_s  prefill  thinking  visible")
    for call in task["turns"]:
        fields = ("turn", "level", "replica", "enqueued_s", "start_s", "completed_s",
                  "input_processed", "generated_thinking", "generated_visible")
        values = [call[field] for field in fields]
        print("  ".join("—" if v is None else f"{v:.4f}" if isinstance(v, float) else str(v) for v in values))
    print(f"Unreleased turns: {task['unreleased_turns']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=CONFIG.parent/"baseline"/"d2")
    parser.add_argument("--show", type=Path, help="Replay a saved per-task timeline")
    parser.add_argument("--task-id", default="t0001")
    args = parser.parse_args()
    if args.show:
        show_trace(args.show, args.task_id)
        return
    cases = load_turns()
    horizon, seed, rate = 120, 42, 4.0
    tasks = cohort(cases, seed, horizon, rate)
    args.out.mkdir(parents=True, exist_ok=True)
    for mode, workload in (("single",[Task("t0001", EXAMPLE, "M", 0)]), ("concurrent",tasks)):
        for policy in ("low","step"):
            output = replay(workload, cases, policy, horizon)
            output.update(scenario=mode, seed=seed if mode=="concurrent" else None,
                          offered_tasks_per_s=rate if mode=="concurrent" else None)
            path = args.out / f"{mode}_{policy}.json"
            if mode == "concurrent":
                path = path.with_suffix(".json.gz")
                payload = json.dumps(output, ensure_ascii=False, allow_nan=False).encode()
                path.write_bytes(gzip.compress(payload, mtime=0))
            else:
                path.write_text(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False)+"\n")
            print(path.name, output["summary"])


if __name__ == "__main__":
    main()

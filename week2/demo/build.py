"""Freeze one verified seed from W2, keeping only lifecycle events used by the UI."""

import csv
import gzip
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from week2.day4 import CASES, DEADLINE, FACTORS, HORIZON, RATES, ROOT, Scenario, cohort, execute

DATA = Path(__file__).with_name("data")
SEED = 101


def export(row):
    load = row["load"]
    reduction = float(row["reduction"])
    scenario = Scenario(row["policy"], True, reduction)
    tasks = cohort(load, SEED)
    result = execute(tasks, SEED, scenario, keep_trace=True)
    for key in (
        "cohort_hash",
        "tasks",
        "complete",
        "mature",
        "ontime",
        "repair_submitted",
        "generated",
        "waiting_calls",
        "recompute",
    ):
        if str(result[key]) != row[key]:
            raise ValueError(f"{load}, {scenario}, {key} differs from W2")
    if result["recompute"]:
        raise ValueError("The UI needs preemption events for this workload")

    # Entries are ordered by release. A task may have one corrective call,
    # including after its last benchmark turn. Only a finished leaf counts.
    children = {c["parent"] for c in result["trace"]}
    calls = []
    for c in result["trace"]:
        task_id, turn = c["id"].split("/")
        index = int(task_id[1:])
        task = tasks[index]
        number = int(turn.rstrip("r"))
        last = number == len(CASES[task.case, task.model]) and c["id"] not in children
        times = [round(c[k] * 1_000_000) if c[k] is not None else None for k in ("arrival", "start", "done")]
        calls.append([index, number, c["model"], c["replica"], c["level"], *times, int(last)])

    payload = dict(
        seed=SEED,
        load=load,
        policy=scenario.policy,
        reduction=reduction,
        rate=sum(RATES.values()) * FACTORS[load],
        horizon=HORIZON,
        deadline=DEADLINE,
        cases=[t.case for t in tasks],
        calls=calls,
    )
    name = "light" if scenario.policy == "light" else f"step{round(reduction * 100)}"
    output = DATA / f"{load}-{name}.json.gz"
    output.write_bytes(gzip.compress(json.dumps(payload, separators=(",", ":")).encode(), mtime=0))
    return output.name


if __name__ == "__main__":
    DATA.mkdir(exist_ok=True)
    rows = []
    for source in ("runs.csv", "boundary.csv"):
        with (ROOT / source).open() as file:
            rows.extend(
                row
                for row in csv.DictReader(file)
                if int(row["seed"]) == SEED
                and row["errors"] == "True"
                and row["cache"] == "free_cold"
                and float(row["extra"]) == 1
            )
    with ProcessPoolExecutor(max_workers=5) as pool:
        for name in pool.map(export, rows):
            print(name, flush=True)

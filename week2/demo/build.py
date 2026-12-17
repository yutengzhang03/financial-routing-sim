"""Freeze one verified seed from W2, keeping only lifecycle events used by the UI."""

import csv
import gzip
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from week2.baseline.day4 import CASES, DEADLINE, FACTORS, HORIZON, RATES, ROOT, Scenario, cohort, execute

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
        if key in row and str(result[key]) != row[key]:
            raise ValueError(f"{load}, {scenario}, {key} differs from W2")
    payload = pack(tasks, result, load, sum(RATES.values()) * FACTORS[load], HORIZON, 16)
    name = "light" if scenario.policy == "light" else f"{scenario.policy}{round(reduction * 100)}"
    output = DATA / f"{load}-{name}.json.gz"
    output.write_bytes(payload)
    return output.name


def pack(tasks, result, load, rate, horizon, concurrency, *, reference=None):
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
        number = int(turn.rstrip("ru"))
        last = number == len(CASES[task.case, task.model]) and c["id"] not in children
        times = [round(c[k] * 1_000_000) if c[k] is not None else None for k in ("arrival", "start", "done")]
        level = "upgrade" if turn.endswith("u") else c["level"]
        calls.append([index, number, c["model"], c["replica"], level, *times, int(last)])

    payload = dict(
        seed=SEED,
        load=load,
        policy=result["policy"],
        reduction=result["reduction"],
        rate=rate,
        horizon=horizon,
        deadline=DEADLINE,
        cases=[t.case for t in tasks],
        calls=calls,
    )
    if reference is not None:
        payload["reference"] = reference
    if concurrency != 16:
        payload["concurrency"] = concurrency
    return gzip.compress(json.dumps(payload, separators=(",", ":")).encode(), mtime=0)


def extensions():
    for load in FACTORS:
        for policy in ("task", "cascade"):
            for drop in (0, 20, 25, 30, 40):
                if load == "light" and drop in (25, 30):
                    continue
                yield dict(load=load, policy=policy, reduction=drop / 100)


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
    rows.extend(extensions())
    with ProcessPoolExecutor(max_workers=5) as pool:
        for name in pool.map(export, rows):
            print(name, flush=True)

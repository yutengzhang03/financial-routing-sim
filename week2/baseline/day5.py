"""Extract an auditable task from three published D4 mixed-pool replays."""

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
from zipfile import ZipFile

from .day4 import CASES, D3, PREFIXES, ROOT, Scenario, bills, cohort, draws, execute

CASE = "Single_MRO/2009/page_139.pdf-1"
TASK_ID = "t00097"
SEED = 101
LOAD = "near"
OUT = ROOT.parent / "d5"
MODES = {
    "step_warm": Scenario("step", True, 0.20, cache="sticky_warm"),
    "step_cold": Scenario("step", True, 0.20, cache="sticky_cold"),
    "light_warm": Scenario("light", True, cache="sticky_warm"),
}


def annotation(archive, case_id=CASE):
    manifest = json.loads((ROOT.parents[1] / "benchmark" / "summary.json").read_text())
    with ZipFile(archive) as z:
        raw = z.read("data/dev.json")
    if hashlib.sha256(raw).hexdigest() != manifest["dev_sha256"]:
        raise ValueError("Unexpected benchmark archive")
    case = next(r for r in json.loads(raw) if r["id"] == case_id)
    return {
        "revision": manifest["revision"],
        "case": case_id,
        "questions": case["annotation"]["dialogue_break"],
        "answers": case["annotation"]["exe_ans_list"],
    }


def extract(task_id=TASK_ID, case_id=CASE, *, replays=None):
    tasks = cohort(LOAD, SEED)
    task = next(t for t in tasks if t.id == task_id)
    assert task.case == case_id and task.model == "M" and case_id in D3["evaluation_cases"]
    with (ROOT / "runs.csv").open() as f:
        published = [r for r in csv.DictReader(f) if r["load"] == LOAD and int(r["seed"]) == SEED]
    result = {}
    for name, scenario in MODES.items():
        replay = replays[name] if replays is not None else execute(tasks, SEED, scenario, keep_trace=True)
        (original,) = (
            r
            for r in published
            if r["cache"] == scenario.cache
            and r["policy"] == scenario.policy
            and r["errors"] == "True"
            and float(r["reduction"]) == scenario.reduction
        )
        assert replay["cohort_hash"] == original["cohort_hash"]
        for k in ("tasks", "complete", "ontime", "generated", "prefill", "cache_saved", "gpu_busy_s"):
            assert math.isclose(float(original[k]), replay[k], rel_tol=1e-12), k
        calls = [c for c in replay["trace"] if c["id"].split("/")[0] == task.id]
        normal = bills(case_id, task.model, scenario.policy, scenario.extra)
        for c in calls:
            label = c["id"].split("/")[1]
            i = int(label.rstrip("r")) - 1
            _, thinking, visible, _, _ = normal[i]
            c.update(
                turn=i + 1,
                role=CASES[case_id, task.model][i]["role"],
                visible=visible,
                thinking=c["output"] - visible,
                prefill=c["input"] - c["cached"] + c["recompute"],
                benchmark_prefix_with_previous_turn=(
                    PREFIXES[task.model, case_id, i + 1] if not label.endswith("r") else None
                ),
            )
            assert c["done"] is not None and c["model"] == task.model
            assert label.endswith("r") or c["thinking"] == thinking
        assert len({c["replica"] for c in calls}) == 1
        assert all(a["done"] == b["arrival"] and a["id"] == b["parent"] for a, b in zip(calls, calls[1:]))
        assert [c["turn"] for c in calls if c["level"] != "repair"] == list(range(1, len(normal) + 1))
        # Hold the tagged task and error draws fixed, remove the other traffic.
        isolated = execute([task], SEED, scenario)
        assert isolated["complete"] == 1
        assert isolated["generated"] == sum(c["output"] for c in calls)
        result[name] = dict(
            isolated_latency_s=isolated["p95_complete"],
            isolated_prefill=isolated["prefill"],
            calls=calls,
            latency_s=calls[-1]["done"] - task.arrival,
            totals={
                k: sum(c[k] for c in calls)
                for k in ("thinking", "visible", "output", "prefill", "cached", "queue_wait")
            },
        )
    return dict(
        seed=SEED,
        load=LOAD,
        cohort_size=len(tasks),
        id=task.id,
        model=task.model,
        cohort_hash=original["cohort_hash"],
        error_and_detection_draws=draws(SEED, task.id),
        scenarios=result,
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--archive", type=Path, required=True, help="Original D1 ConvFinQA data.zip")
    p.add_argument("--out", type=Path, default=OUT / "trace.json")
    args = p.parse_args()
    data = dict(benchmark=annotation(args.archive), **extract())
    args.out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()

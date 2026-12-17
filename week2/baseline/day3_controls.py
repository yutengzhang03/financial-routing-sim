"""Replay both D1 hand-designed control chains with their frozen field dependencies."""
import argparse
import json
from pathlib import Path

from .day3 import SETTINGS, csv_write
from week2.ledger import CONFIG, account
from .replay import Task, replay


def control_cases(task, model):
    artifacts = {}
    rows = []
    for step in task["steps"]:
        parents = {key:artifacts[key] for key in step["parents"]}
        fresh = SETTINGS["assumptions"]["instruction_tokens_per_call"] + sum(
            task["materials"][key]["tokens"] for key in step["materials"])
        role = step["role"]
        condition = step.get("upgrade_if")
        if condition and parents[condition["parent"]]["artifact"][condition["field"]]:
            role = condition["role"]
        rows.append({"turn":len(rows)+1, "input":fresh+sum(p["visible_tokens"] for p in parents.values()),
                     "role":role, "weight":step["weight"], "reference":step["visible_tokens"]})
        artifacts[step["id"]] = step
    return {(task["id"], model):rows}


def run_controls(out):
    rows = []
    for model,profile in SETTINGS["models"].items():
        for task in SETTINGS["tasks"]:
            cases = control_cases(task,model)
            for strategy in [*profile["levels"],"step"]:
                replayed = replay([Task("control",task["id"],model,0)],cases,strategy,180)
                expected = account(SETTINGS,task,model,strategy)
                trace = replayed["tasks"][0]
                assert trace["status"]=="complete"
                for simulated,billed in zip(trace["turns"],expected["steps"],strict=True):
                    assert simulated["level"]==billed["level"]
                    assert simulated["input_processed"]==billed["input"]
                    assert simulated["generated"]==billed["generated"]
                rows.append(dict(workflow=task["id"],model=model,policy=strategy,latency_s=trace["latency_s"],
                                 input_tokens=expected["totals"]["input"],generated_tokens=expected["totals"]["generated"],
                                 turns=json.dumps([[r["level"],r["enqueued_s"],r["completed_s"]] for r in trace["turns"]])))
    csv_write(out/"workflow_controls.csv",rows)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=CONFIG.parent/"baseline"/"d3")
    run_controls(parser.parse_args().out)

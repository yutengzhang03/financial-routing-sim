"""D1 deterministic workload accounting. Run with python3 -m week2.ledger."""
import argparse
import csv
import json
from pathlib import Path

CONFIG = Path(__file__).with_name("workflows.json")


def account(config, task, model, policy):
    profile = config["models"][model]
    settings = config["assumptions"]
    completed = {}
    rows = []
    for step in task["steps"]:
        parents = {key: completed[key] for key in step["parents"]}
        assert step["id"] not in completed
        role = step["role"]
        condition = step.get("upgrade_if")
        if condition and parents[condition["parent"]]["artifact"][condition["field"]]:
            role = condition["role"]
        level = profile["roles"][role] if policy == "step" else policy
        effort = profile["levels"][level]
        new_input = settings["instruction_tokens_per_call"] + sum(
            task["materials"][key]["tokens"] for key in step["materials"]
        )
        history = sum(parent["visible_tokens"] for parent in parents.values())
        demand = effort["demand"] * step["weight"]
        thinking = min(effort["cap"], demand)
        visible = step["visible_tokens"]
        assert visible <= settings["visible_budget_per_call"]
        rows.append(dict(step=step["id"], level=level, new_input=new_input,
                         history=history, input=new_input + history, thinking_demand=demand,
                         thinking_cap=effort["cap"], budget_exhausted=bool(demand and demand >= effort["cap"]),
                         thinking=thinking, visible=visible, generated=thinking + visible))
        completed[step["id"]] = step
    totals = {key: sum(row[key] for row in rows)
              for key in ("new_input", "history", "input", "thinking", "visible", "generated")}
    return dict(task_id=task["id"], model=profile["name"], policy=policy, steps=rows, totals=totals)


def benchmark_turn(profile, turn, policy):
    level = profile["roles"][turn["role"]] if policy == "step" else policy
    effort = profile["levels"][level]
    demand = effort["demand"] * int(turn.get("weight", 1))
    thinking = min(demand, effort["cap"])
    visible = int(turn["reference"])
    return dict(turn=int(turn["turn"]), level=level, input=int(turn["input"]),
                     thinking_demand=demand, thinking_cap=effort["cap"],
                     budget_exhausted=bool(thinking and thinking == effort["cap"]),
                     thinking=thinking, visible=visible, generated=thinking + visible)


def benchmark_account(config, case_id, model, policy):
    profile = config["models"][model]
    rows = []
    with CONFIG.with_name("benchmark").joinpath("turn_lengths.csv").open() as file:
        for turn in csv.DictReader(file):
            if turn["task_id"] != case_id or turn["model"] != model:
                continue
            rows.append(benchmark_turn(profile, turn, policy))
    if not rows:
        raise ValueError(f"Unknown ConvFinQA dev case: {case_id}")
    totals = {key: sum(row[key] for row in rows) for key in ("input","visible","thinking","generated")}
    return dict(task_id=case_id, model=profile["name"], policy=policy, steps=rows, totals=totals)


def main():
    config = json.loads(CONFIG.read_text())
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", choices=["convfinqa", *(task["id"] for task in config["tasks"])], default="convfinqa")
    parser.add_argument("--case-id", default="Single_MRO/2007/page_134.pdf-1")
    parser.add_argument("--model", choices=config["models"], default="M")
    parser.add_argument("--policy", default="step", help="step or a fixed level supported by this model")
    args = parser.parse_args()
    if args.policy != "step" and args.policy not in config["models"][args.model]["levels"]:
        parser.error("Unsupported fixed effort for this model")
    if args.task == "convfinqa":
        result = benchmark_account(config, args.case_id, args.model, args.policy)
    else:
        task = next(task for task in config["tasks"] if task["id"] == args.task)
        result = account(config, task, args.model, args.policy)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

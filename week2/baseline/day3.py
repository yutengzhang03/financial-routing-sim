"""Reproduce D3 on CPU: python3 -m week2.baseline.day3 --out /tmp/d3 --workers 4."""
import argparse
import csv
import hashlib
import json
import random
import statistics
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import astuple
from functools import partial
from itertools import product
from pathlib import Path

from week1.demo.replay_engine import simulate
from week1.engine import percentile
from week2.ledger import CONFIG, benchmark_turn
from week2.baseline.replay import SOURCE, Task, load_turns, profiles, replay

HORIZON = 180
DEADLINE = 60
SEEDS = (101, 102, 103, 104, 105)
FACTORS = {"light": .35, "near": 1., "heavy": 1.5}
REFERENCE = {"H": "high", "M": "high", "L": "on_long"}
SETTINGS = json.loads(CONFIG.read_text())
CASES = load_turns()
LAYOUT = dict(zip("HML", (n // profiles()[m]["gpus"] for n, m in
                           zip(SETTINGS["assumptions"]["gpu_allocation_H_M_L"], "HML"))))


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def split_cases():
    # Put all dialogues from a company's annual report in the same part.
    groups = {}
    for case, tier in sorted(CASES):
        if tier == "M":
            report = case.split("_", 1)[1].rsplit("/", 1)[0]
            groups[case] = report
    reports = sorted(set(groups.values()), key=digest)
    held = set(reports[:max(1, len(reports)//4)])
    return ([case for case in groups if groups[case] in held],
            [case for case in groups if groups[case] not in held])


def select_random(task, index, *, seed, review_probability):
    u = int(digest([seed, task.id, index, "effort"])[:16], 16) / 2**64
    role = "review" if u < review_probability else "light"
    return SETTINGS["models"][task.model]["roles"][role]


def shuffled_schedule(tasks, seed):
    """Offline paired control: shuffle the step rule's levels within each dialogue."""
    schedule = {}
    for task in tasks:
        profile = SETTINGS["models"][task.model]
        levels = [profile["roles"][t["role"]] for t in CASES[task.case, task.model]]
        random.Random(digest([seed, task.id, "permutation"])).shuffle(levels)
        schedule[task.id] = levels
    return lambda task, index: schedule[task.id][index]


def calibrate(calibration):
    all_turns = [t for case in calibration for t in CASES[case, "M"]]
    probability = statistics.mean(t["role"] == "review" for t in all_turns)
    references = {}
    for model, level in REFERENCE.items():
        profile = SETTINGS["models"][model]
        bank = [turn for case in calibration for turn in CASES[case,model]]
        mean_turns = len(bank) / len(calibration)
        rates = []
        for seed in (201,202,203):
            rng = random.Random(seed)
            requests = []
            for i in range(256):
                turn = benchmark_turn(profile, rng.choice(bank), level)
                requests.append(dict(id=f"{i:04}", task="capacity", arrival=0., model=model,
                                     input_tokens=turn["input"], output_tokens=turn["generated"],
                                     output_budget=turn["thinking_cap"]+SETTINGS["assumptions"]["visible_budget_per_call"],
                                     deadline_s=60))
            result = simulate(requests, profiles(), {k:int(k==model) for k in LAYOUT},
                              "locked", kv_policy="incremental", drain_s=10000, trace=True)
            times = sorted(r["completion"] for r in result["trace"])
            rates.append((204-51)/(times[204]-times[51]))
        capacity = statistics.mean(rates)*LAYOUT[model]/mean_turns
        references[model] = dict(level=level, replicas=LAYOUT[model], replica_call_rates=rates,
                                 mean_turns=mean_turns, reference_tasks_s=capacity,
                                 rates={load:round(capacity*f,3) for load,f in FACTORS.items()})
    return {"review_probability":probability, "reference":references}


def arrivals(evaluation, model, rate, seed):
    times, sample = random.Random(seed), random.Random(seed+1000)
    tasks = []
    now = times.expovariate(rate)
    while now < HORIZON:
        tasks.append(Task(f"t{len(tasks):05}", sample.choice(evaluation), model, now))
        now += times.expovariate(rate)
    return tasks


def describe(traces, horizon):
    complete = [t for t in traces if t["status"]=="complete"]
    matured = [t for t in traces if t["deadline_s"]<=horizon]
    met = sum(t["completed_s"] is not None and t["completed_s"]<=t["deadline_s"] for t in matured)
    turns = [r for t in traces for r in t["turns"]]
    return dict(tasks=len(traces), complete=len(complete),
                pending=sum(t["status"]=="in_progress" for t in traces),
                rejected=sum(t["status"]=="rejected" for t in traces), mature=len(matured), on_time=met,
                on_time_rate=met/len(matured) if matured else None,
                throughput=len(complete)/horizon, coverage=len(complete)/len(traces) if traces else None,
                completed_p95_s=percentile([t["latency_s"] for t in complete],.95),
                generated=sum(r["generated"] for r in turns),
                actual_thinking=sum(r["generated_thinking"] for r in turns),
                completed_tokens_per_task=(sum(r["generated"] for t in complete for r in t["turns"])/len(complete)
                                           if complete else None))


def run_cell(args):
    model, load, seed, policy, rate, probability, evaluation = args
    tasks = arrivals(evaluation, model, rate, seed)
    selector = partial(select_random,seed=seed,review_probability=probability) if policy=="random" else None
    if policy == "shuffle":
        selector = shuffled_schedule(tasks, seed)
    replayed = replay(tasks, CASES, policy, HORIZON, DEADLINE, level_selector=selector)
    s = replayed["summary"]
    traces = replayed["tasks"]
    groups = {"all":traces, "2_turn":[], "3plus_turn":[]}
    # Counterfactual total planned demand on the whole offered cohort, including
    # turns that cannot be released before cutoff. For post-run comparison only.
    planned = Counter()
    for task,trace in zip(tasks,traces,strict=True):
        turns = CASES[task.case, model]
        group = "2_turn" if len(turns)==2 else "3plus_turn"
        groups[group].append(trace)
        for index,turn in enumerate(turns):
            choice = selector(task,index) if selector else policy
            bill = benchmark_turn(SETTINGS["models"][model],turn,choice)
            planned["all"] += bill["thinking"]
            planned[group] += bill["thinking"]
    rows=[]
    for group, batch in groups.items():
        desc=describe(batch,HORIZON)
        assert desc["tasks"]==desc["complete"]+desc["pending"]+desc["rejected"]
        rows.append(dict(model=model,load=load,rate=rate,seed=seed,policy=policy,group=group,
                         trace_digest=digest([astuple(t) for t in tasks]), **desc,
                         planned_thinking_per_task=planned[group]/len(batch) if batch else None,
                         calls_waiting=s["calls_waiting"] if group=="all" else None,
                         gpu_busy_s=s["gpu_busy_s"] if group=="all" else None))
    assert rows[0]["actual_thinking"]==s["generated_thinking"]
    return rows


def csv_write(path,rows):
    with path.open("w",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=rows[0],lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,default=CONFIG.parent/"baseline"/"d3")
    p.add_argument("--workers",type=int,default=4)
    p.add_argument("--shuffle-only",action="store_true",help="Run the additional exact-budget offline control")
    args=p.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    calibration,evaluation=split_cases()
    config=calibrate(calibration)
    config.update(prefill_tokens_s=SETTINGS["assumptions"]["prefill_tokens_s"],
                  calibration_cases=calibration,evaluation_cases=evaluation,horizon_s=HORIZON,
                  deadline_s=DEADLINE,seeds=SEEDS,replicas=LAYOUT,
                  length_sha256=hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
                  workflow_sha256=hashlib.sha256(CONFIG.read_bytes()).hexdigest())
    (args.out/"config.json").write_text(json.dumps(config,indent=2)+"\n")
    jobs=[(m,load,seed,policy,config["reference"][m]["rates"][load],config["review_probability"],evaluation)
          for m in LAYOUT for load,seed,policy in product(FACTORS,SEEDS,
          [*SETTINGS["models"][m]["levels"],"step","random"])]
    if args.shuffle_only:
        jobs = [(m, load, seed, "shuffle", config["reference"][m]["rates"][load],
                 config["review_probability"], evaluation) for m,load,seed in product(LAYOUT,FACTORS,SEEDS)]
    output = args.out / ("shuffle.csv" if args.shuffle_only else "runs.csv")
    print({m:v["rates"] for m,v in config["reference"].items()},flush=True)
    rows=[]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for i,chunk in enumerate(pool.map(run_cell,jobs),1):
            rows.extend(chunk)
            if i%15==0:
                print(f"{i}/{len(jobs)}",flush=True)

    csv_write(output,rows)


if __name__=="__main__":
    main()

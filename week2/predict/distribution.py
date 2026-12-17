"""Summarize full paired runs and check sustained traffic separately."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from statistics import mean

from week2.studies.allocation.scan import test as load_test
from week2.switch.policy import Config, BANK, stream
from .engine import simulate
from .solver import ACTIONS
from .experiment import SEEDS, OUT, read, csv_write

def breakdown(seed):
    cfg = Config()
    tasks = stream(450, seed)
    metrics, _, calls = simulate(tasks, seed, cfg=cfg, finish_all=True)
    counts = Counter()
    for c in calls:
        difficulty = BANK[tasks[c.task].case][c.turn]["difficulty"]
        counts[int(c.retry), difficulty, c.action_id] += 1
    assert sum(counts.values()) == metrics["calls"]
    return counts, metrics

def main():
    samples = []
    reference = {int(r["seed"]):r for r in read(OUT / "runs.csv")
                 if r["mode"]=="predict" and r["users"]=="450" and r["target"]=="0.95"}
    for seed in SEEDS:
        counts, metrics = breakdown(seed)
        assert metrics["correct"] == int(reference[seed]["correct"])
        assert abs(metrics["mean_s"] - float(reference[seed]["mean_s"])) < 1e-8
        samples.append(counts)
    counts = sum(samples, Counter())
    rows = []
    for retry,d in product((0,1),range(3)):
        total = sum(counts[retry,d,i] for i in range(len(ACTIONS)))
        for i,a in enumerate(ACTIONS):
            n = counts[retry,d,i]
            rows.append(dict(phase="retry" if retry else "first",difficulty=d,
                             model=a.model,level=a.level,assumption=a.success[d],
                             calls=n,total=total,share=n/total if total else 0))
    csv_write(OUT / "distribution.csv", rows)
    jobs = product([Config().cards], ("joint","predict"), (450,900), range(201,206), [900],[180],[True])
    with ProcessPoolExecutor(5) as pool:
        runs = list(pool.map(load_test,jobs))
    csv_write(OUT / "sustained.csv",runs)
    for u,p in product((450,900),("joint","predict")):
        subset=[r for r in runs if r["users"]==u and r["policy"]==p]
        print(u,p,{k:round(mean(r[k] for r in subset),4) for k in ("H","M","L","queue","drift","pending")})

if __name__ == "__main__":
    main()

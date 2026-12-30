"""Paired offline diagnostic for the default and mixed GPU examples."""

import csv, json, sys
from collections import defaultdict, Counter
from concurrent.futures import ProcessPoolExecutor
from math import prod
from pathlib import Path
from statistics import mean
from week2.switch.policy import steps_for
from week2.predict.solver import action_table
from .simulation.engine import environment, execute
from .simulation.config import defaults, validate


def scenario(kind):
    c = defaults()
    if kind == "48":
        return c
    if kind in ("116H", "116flat"):
        c["total"] = 116
        for m, n in zip("HML", (104, 10, 2) if kind == "116H" else (84, 23, 9)):
            c["pools"][m]["cards"] = n
        return c
    c = json.loads(
        Path(__file__).with_name("examples").joinpath("mixed-116.json").read_text()
    )
    if kind == "116split":
        for g in c["extra"]:
            g.update(gpu="H100 SXM", memory=80)
            for m, p in g["pools"].items():
                g["pools"][m] = dict(defaults()["pools"][m], cards=p["cards"])
    return c


def evaluate(job):
    seed, kind = job
    c = scenario(kind)
    c["seed"] = seed
    cfg = validate(c)
    table = action_table(cfg.revised, cfg.tuned, cfg.refined, cfg.optimized)
    with environment(c):
        tasks, clock = execute(c, cfg)
    histories = defaultdict(dict)
    for x in clock.released:
        histories[x.task][x.turn] = x
    answers = {}
    counts = Counter()
    details = {}
    times = []
    probabilities = []
    for idx, t in enumerate(tasks):
        if t.arrival < c["warmup"]:
            continue
        steps = steps_for(t)
        h = histories[t.id]
        last = h[len(steps) - 1]
        answers[(t.id, t.case, t.arrival)] = last.correct
        times.append(last.end - t.arrival)
        counts.update(x.model for x in h.values())
        # Include exactly the unique ancestors of the last turn. Regeneration
        # repeats the same action and preserves its marginal success probability.
        needed = {len(steps) - 1}
        for i in reversed(range(len(steps))):
            if i in needed:
                needed.update(steps[i]["parents"])
        if seed == 301 and kind in ("48", "116mix"):
            details[(t.id, t.case, t.arrival)] = (
                idx + 1,
                [
                    (
                        table[h[i].action_id].name,
                        h[i].correct,
                        h[i].inherited,
                        i + 1,
                        steps[i]["difficulty"],
                    )
                    for i in sorted(needed)
                ],
            )
        probabilities.append(
            prod(table[h[i].action_id].success[steps[i]["difficulty"]] for i in needed)
        )
    return (
        answers,
        details,
        [
            mean(list(answers.values())),
            mean(probabilities),
            mean(times),
            *[counts[k] / counts.total() for k in "HML"],
        ],
    )


def run():
    kinds = ["48", "116H", "116flat", "116split", "116mix"]
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(
        [
            "seed",
            "scenario",
            "n",
            "lost",
            "gained",
            "accuracy",
            "expected_accuracy",
            "seconds",
            "share_H",
            "share_M",
            "share_L",
        ]
    )
    with ProcessPoolExecutor(3) as pool:
        for seed in range(301, 311):
            rows = list(pool.map(evaluate, [(seed, k) for k in kinds]))
            base = rows[0][0]
            for k, (answers, details, values) in zip(kinds, rows):
                assert base.keys() == answers.keys()
                lost = sum(base[x] and not answers[x] for x in base)
                gained = sum(answers[x] and not base[x] for x in base)
                writer.writerow([seed, k, len(base), lost, gained, *values])
                if seed == 301 and k == "116mix":
                    for x, ok in answers.items():
                        if base[x] == ok:
                            continue
                        idx, steps = details[x]
                        original = rows[0][1][x][1]
                        # First differing outcome on a dependency of the final answer.
                        a, b = next(
                            (a, b)
                            for a, b in zip(original, steps, strict=True)
                            if a[1] != b[1]
                        )
                        assert a[3:] == b[3:] and not (a[2] or b[2])
                        print(
                            f"T-{idx:05} turn={a[3]} level={a[4]} {a[0]} -> {b[0]} {'gain' if ok else 'loss'}",
                            file=sys.stderr,
                        )


if __name__ == "__main__":
    run()

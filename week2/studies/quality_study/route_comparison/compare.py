"""Paired on the same task stream, quality matrix and execution budgets as s132_512."""

from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
from dataclasses import replace
from itertools import accumulate, product
from pathlib import Path
from statistics import mean
from unittest.mock import patch
import csv, sys, json, math, hashlib

HERE = Path(__file__).resolve().parent
if (HERE.parent / "holdout.json").is_file():
    sys.path.insert(0, str(HERE.parents[3]))
from week2.studies.quality_study import run as study
from week2.switch import policy, engine as rule
from week2.predict import solver, engine as router
from week2.studies.allocation.scan import slope

spec = json.loads((study.ROOT / "holdout.json").read_text())[0]
matrix = {**study.BASE, **spec["matrices"]["s132_512"]}
study.validate(matrix)


def prob(key):
    return tuple(x / 100 for x in matrix[key])


actions = tuple(replace(a, success=prob(a.name)) for a in solver.ACTIONS)
quality = {
    m: tuple(prob(m + "/" + p["roles"][role]) for role in ("light", "review"))
    for m, p in policy.SETTINGS["models"].items()
}


def simulate(job):
    name, n, seed, T, w = job
    cards = (48, 0, 0) if name in ("H48", "p95H48") else (36, 9, 3)
    cfg = policy.Config(
        policy="H" if name == "H48" else name,
        cards=cards,
        horizon=T,
        visible=spec["config"]["visible"],
        concurrency=tuple(spec["config"]["concurrency"]),
    )
    tasks = policy.stream(n, seed, T)
    fingerprint = hashlib.sha256(repr(tasks).encode()).hexdigest()
    solver.choices.cache_clear()
    with ExitStack() as stack:
        for mod in (solver, router):
            stack.enter_context(patch.object(mod, "ACTIONS", actions))
        stack.enter_context(patch.object(policy, "QUALITY", quality))
        if name.startswith("p"):
            _, hist, calls = router.simulate(
                tasks,
                seed,
                router.Options(target=float(name.split("H")[0][1:]) / 100),
                cfg,
                finish_all=True,
            )
        else:
            _, hist, calls = rule.simulate(
                tasks, seed, cfg, finish_all=True, trace=True
            )
    solver.choices.cache_clear()
    policy.stream.cache_clear()
    assert len(hist) == len(tasks) and all(cs[-1].end is not None for t, cs in hist)
    completed = [(t, cs) for t, cs in hist if t.arrival >= w]
    N = len(completed)
    q = [0] * (T + 1)
    for c in calls:
        if c.arrival < T:
            q[math.ceil(c.arrival)] += 1
            q[min(T, math.ceil(c.start))] -= 1
    q = list(accumulate(q))[w:T]
    elapsed = sum(cs[-1].end - t.arrival for t, cs in completed) / N
    wait = sum(c.start - c.arrival for t, cs in completed for c in cs) / N
    return dict(
        policy=name,
        users=n,
        seed=seed,
        duration=T,
        warmup=w,
        cards="/".join(map(str, cards)),
        tasks=N,
        stream_id=fingerprint,
        accuracy=sum(cs[-1].correct for t, cs in completed) / N,
        mean_s=elapsed,
        wait_s=wait,
        other_s=elapsed - wait,
        retries=sum(c.retry for t, cs in completed for c in cs) / N,
        avgq=sum(max(0, min(T, c.start) - max(w, c.arrival)) for c in calls) / (T - w),
        trend=slope(q),
        arrivals=N / (T - w),
        finished=sum(w <= cs[-1].end < T for _, cs in hist) / (T - w),
    )


def jobs(tag):
    if tag == "lower":
        for name, seed in product(
            ("joint", "H", "p97", "p95", "p96", "H48"), spec["seeds"]
        ):
            yield name, 350, seed, 3600, 600
    if tag == "full":
        for name, seed in product(
            ("joint", "H", "model", "entry_step", "H48", "random", "p95"), spec["seeds"]
        ):
            yield name, 415, seed, spec["seconds"], spec["warm"]
    if tag == "demo":
        for n, name, seed in product(
            (200, 300, 415),
            ("p95", "joint", "H", "H48", "model", "entry_step", "random"),
            spec["seeds"],
        ):
            yield name, n, seed, 180, 0
    if tag == "extra":
        for T, w in ((180, 0), (3600, 600)):
            for name, seed in product(
                (
                    ("p95H48", "p95.5", "p96", "p97", "p98")
                    if T == 180
                    else ("p95H48", "p95.5")
                ),
                spec["seeds"],
            ):
                yield name, 415, seed, T, w
    if tag == "sweep":
        for name, seed in product(("p93", "p94", "p96", "p97", "p98"), spec["seeds"]):
            yield name, 415, seed, 3600, 600


if __name__ == "__main__":
    tag = sys.argv[1]
    with ProcessPoolExecutor(int(sys.argv[2])) as ex, (HERE / (tag + ".csv")).open(
        "w", newline=""
    ) as f:
        for i, r in enumerate(ex.map(simulate, jobs(tag))):
            if not i:
                writer = csv.DictWriter(f, fieldnames=r)
                writer.writeheader()
            writer.writerow(r)
            f.flush()
            print(
                r["policy"],
                r["users"],
                r["seed"],
                round(r["accuracy"] * 100, 2),
                round(r["mean_s"], 2),
                flush=True,
            )

"""Shadow scoring on fixed decisions, then closed-loop scheduling of fixed input streams."""

import csv
import json
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from hashlib import sha256
from itertools import product
from statistics import fmean
from .queue_fit import ROUTERS, RATES, MODEL, SEEDS, WaitMap, trace, identity, band
from .calibrate import OUT, write

WEIGHTS = (0.0, 0.25, 0.5, 1.0, 2.0)


@lru_cache(None)
def load_model():
    data = json.loads(MODEL.read_text())
    if set(data["seeds"]) & set(SEEDS):
        raise ValueError("Overlapping seeds")
    return WaitMap(data["cells"])


def run(job):
    router, rate, seed, alpha, shadow = job
    model = load_model()
    tasks, metrics, calls = trace(
        router, rate, seed, alpha, identity if shadow else model
    )
    n = len(tasks)
    rows = []
    unseen = 0
    for c in calls:
        if c.retry:
            continue
        count, limit, raw, used = c.wait_snapshot
        calibrated = model(c.model, count, limit, raw)
        assert used == (raw if shadow else calibrated)
        unseen += int(
            count > 0 and band(c.model, count, limit) not in model.coefficients
        )
        rows.append((raw, calibrated, c.start - c.arrival))
    result = dict(
        router=router,
        rate=rate,
        seed=seed,
        alpha=alpha,
        stream=sha256(repr([(t.case, t.arrival) for t in tasks]).encode()).hexdigest(),
        seconds=metrics["mean_s"],
        accuracy=metrics["accuracy"],
        wait=sum(c.start - c.arrival for c in calls) / n,
        n=n,
        steps=len(rows),
        calls=len(calls),
        unseen=unseen,
        actual=sum(r[2] for r in rows) / n,
    )
    for i, name in enumerate(("raw", "fitted")):
        errors = [r[i] - r[2] for r in rows]
        result[name] = sum(r[i] for r in rows) / n
        result[name + "_mae"] = fmean(map(abs, errors))
        result[name + "_rmse"] = fmean(d * d for d in errors) ** 0.5
    return result


def baseline():
    with (OUT / "sensitivity.csv").open() as f:
        rows = list(csv.DictReader(f))
    old = {
        (r["router"], int(r["rate"]), int(r["seed"]), float(r["alpha"])): r
        for r in rows
    }
    assert len(rows) == len(old) and set(old) == set(
        product(ROUTERS, RATES, SEEDS, WEIGHTS)
    )
    return old


def main():
    old = baseline()
    load_model()
    with ProcessPoolExecutor(6) as pool:
        for shadow, weights, file in (
            (True, (1.0,), "queue_shadow.csv"),
            (False, WEIGHTS, "queue_runs.csv"),
        ):
            out = []
            jobs = list(product(ROUTERS, RATES, SEEDS, weights, [shadow]))
            jobs.sort(key=lambda j: (j[2], j[3], j[0]))
            for job, r in zip(jobs, pool.map(run, jobs)):
                ref = old[job[:4]]
                assert r["stream"] == ref["stream"]
                if shadow:
                    assert all(
                        abs(r[k] - float(ref[k])) < 1e-8
                        for k in ("seconds", "wait", "accuracy")
                    )
                out.append(r)
                if len(out) % 40 == 0:
                    print(file, len(out), flush=True)
            if not shadow:
                for router, rate, seed in product(ROUTERS, RATES, SEEDS):
                    counts = {
                        (r["n"], r["steps"], r["calls"])
                        for r in out
                        if (r["router"], r["rate"], r["seed"]) == (router, rate, seed)
                    }
                    assert len(counts) == 1
            write(file, out)


if __name__ == "__main__":
    main()

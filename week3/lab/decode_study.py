"""Hold routing fixed to score forecasts, then allow calibrated costs to change actions."""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from hashlib import sha256
from itertools import product
import json
from .calibrate import write
from .decode_fit import (
    ROUTERS,
    RATES,
    SEEDS,
    WAIT_TRAIN,
    MODEL,
    DecodeMap,
    identity,
    trace,
    service,
    timing_key,
    length_key,
)
from .queue_study import WEIGHTS
from .queue_summary import index


@lru_cache(None)
def model(router, mode):
    data = json.loads(MODEL.read_text())
    if set(data["seeds"]) & (set(SEEDS) | set(WAIT_TRAIN)):
        raise ValueError("Overlapping seeds")
    cells = data["cells"]
    if mode == "timing":
        cells = {k: v for k, v in cells.items() if k.count("/") == 1}
    if mode == "length":
        cells = {k: v for k, v in cells.items() if k.count("/") > 1}
    return DecodeMap(router, cells)


def run(job):
    router, rate, seed, alpha, mode = job
    mapper = model(router, mode)
    shadow = mode == "shadow"
    tasks, m, calls = trace(router, rate, seed, alpha, identity if shadow else mapper)
    n = len(tasks)
    sums = Counter()
    steps = 0
    for c in calls:
        sums["decode"] += c.end - c.first
        sums["mix"] += c.peer_prefill_s
        sums["first"] += c.first - c.start
        sums["dispatch"] += c.transfer + c.routing_s
        sums["wait"] += c.start - c.arrival
        sums["tokens"] += c.output
        if c.retry:
            continue
        steps += 1
        sums[c.model] += 1
        batch, visible, thinking, raw, used = c.decode_snapshot
        i = c.action_id
        timing, length = mapper.factors(i, batch, visible, thinking)
        est = raw * timing * length
        assert used == (raw if shadow else est)
        actual = c.end - c.first
        static = service(i, c.prompt, c.output, batch)
        sums["missing_speed"] += int(timing_key(i, batch) not in mapper.cells)
        sums["missing_length"] += int(
            thinking > 0 and length_key(router, i, thinking) not in mapper.cells
        )
        sums["length_bias"] += static - raw
        sums["batch_bias"] += actual - c.peer_prefill_s - static
        sums["peer_bias"] += c.peer_prefill_s
        sums["actual"] += actual
        for key, value in [
            ("raw", raw),
            ("timing", raw * timing),
            ("length", raw * length),
            ("fitted", est),
        ]:
            sums[key] += value
            sums[key + "_mae"] += abs(value - actual)
            sums[key + "_mse"] += (value - actual) ** 2
    assert (
        abs(
            sum(sums[k] for k in ("dispatch", "wait", "first", "decode")) / n
            - m["mean_s"]
        )
        < 1e-6
    )
    result = dict(
        router=router,
        rate=rate,
        seed=seed,
        alpha=alpha,
        stream=sha256(repr([(t.case, t.arrival) for t in tasks]).encode()).hexdigest(),
        seconds=m["mean_s"],
        accuracy=m["accuracy"],
        n=n,
        steps=steps,
        calls=len(calls),
    )
    for k, v in sums.items():
        if k.startswith("missing"):
            result[k] = v
        elif k.endswith("_mse"):
            result[k[:-4] + "_rmse"] = (v / steps) ** 0.5
        else:
            result[k] = v / (steps if k in ("H", "M", "L") or k.endswith("_mae") else n)
    return result


EXPERIMENTS = {"shadow": [1.0], "timing": [1.0], "length": [1.0], "runs": WEIGHTS}


def main(modes=None):
    old = index("queue_runs.csv", WEIGHTS)
    with ProcessPoolExecutor(6) as pool:
        for mode in modes or EXPERIMENTS:
            weights = EXPERIMENTS[mode]
            jobs = list(product(ROUTERS, RATES, SEEDS, weights, [mode]))
            jobs.sort(key=lambda j: (j[2], j[3], j[0]))
            results = []
            for job, row in zip(jobs, pool.map(run, jobs)):
                ref = old[job[:4]]
                assert all(
                    str(row[k]) == ref[k] for k in ("stream", "steps", "calls", "n")
                )
                if mode == "shadow":
                    assert all(
                        abs(row[k] - float(ref[k])) < 1e-8
                        for k in ("seconds", "accuracy", "wait")
                    )
                results.append(row)
                if len(results) % 40 == 0:
                    print(mode, len(results), flush=True)
            write("decode_" + mode + ".csv", results)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", action="append", choices=EXPERIMENTS)
    main(parser.parse_args().mode)

"""Measure near-saturation without counting the drain after arrivals stop."""

import csv, sys
from concurrent.futures import ProcessPoolExecutor
from itertools import accumulate, product
from math import ceil
from statistics import mean
from .experiment import OUT, Config, workload, DEFAULT_MIX, stream, simulate, slope


def observe(job):
    cards, u, seed, T, w, mix, revised, *args = job
    closed = bool(args and args[0])
    cfg = Config(cards=cards, horizon=T, styles=True, revised=revised)
    if closed:
        from week2.switch.pressure import pressure
        from week2.predict.engine import Options

        hist, calls = pressure(cfg, u, seed, mix, Options())
    else:
        tasks = workload(u, seed, T, mix)
        _, hist, calls = simulate(tasks, seed, cfg=cfg, finish_all=False)
    q = [0] * (T + 1)
    p = [0] * (T + 1)
    occ = dict.fromkeys("HML", 0.0)
    waits = dict.fromkeys("HML", 0.0)
    for c in calls:
        if c.arrival >= T:
            continue
        a = c.arrival
        b = c.start if c.start is not None else T
        z = c.end if c.end is not None else T
        occ[c.model] += max(0, min(z, T) - max(b, w))
        waits[c.model] += max(0, min(b, T) - max(a, w))
        q[ceil(a)] += 1
        q[min(T, ceil(b))] -= 1
    incoming = outgoing = 0
    latency = []
    correct = 0
    for t, history in hist:
        p[ceil(t.arrival)] += 1
        incoming += t.arrival >= w
        if history and history[-1].end is not None and history[-1].next is None:
            end = history[-1].end
            if end < T:
                p[ceil(end)] -= 1
                outgoing += end >= w
                if end >= w:
                    latency.append(end - t.arrival)
                    correct += history[-1].correct
    q = list(accumulate(q))[w:T]
    p = list(accumulate(p))[w:T]
    row = dict(
        cards="/".join(map(str, cards)),
        users=u,
        seed=seed,
        T=T,
        warmup=w,
        mix="/".join(map(str, mix)),
        revised=int(revised),
        actual=incoming / (T - w),
        completion=outgoing / incoming,
        queue=sum(waits.values()) / (T - w),
        q95=sorted(q)[int(0.95 * len(q))],
        drift=slope(q),
        pending=slope(p),
        early=mean(q[: len(q) // 3]),
        late=mean(q[-len(q) // 3 :]),
    )
    for m in "HML":
        row[m] = occ[m] / ((T - w) * cfg.layout[m] * cfg.limit(m))
        row["q" + m] = waits[m] / (T - w)
    row["latency"] = mean(latency) if latency else None
    row["accuracy"] = correct / outgoing if outgoing else None
    row["throughput"] = outgoing / (T - w)
    row["gap"] = max(row[k] for k in "HML") - min(row[k] for k in "HML")
    stream.cache_clear()
    return row


def execute(name, jobs):
    with ProcessPoolExecutor(6) as pool, (OUT / (name + ".csv")).open(
        "w", newline=""
    ) as f:
        for i, row in enumerate(pool.map(observe, jobs)):
            if not i:
                writer = csv.DictWriter(f, fieldnames=row)
                writer.writeheader()
            writer.writerow(row)
            f.flush()
    print(name, i + 1, flush=True)


layouts = [(h, 48 - h - l, l) for h in (36, 32, 28, 40, 24, 20) for l in (1, 2, 3, 4)]
if __name__ == "__main__":
    execute(
        "sweep",
        (
            (cards, u, 311, 420, 180, DEFAULT_MIX, True)
            for u, cards in product((800, 740, 850), layouts)
        ),
    )

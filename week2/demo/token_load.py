"""Paired 800-user open-loop length study. Run python3 -m week2.demo.token_load."""

from itertools import accumulate
from statistics import mean
from pathlib import Path
from math import ceil
import csv
from concurrent.futures import ProcessPoolExecutor
from week2.switch.policy import Config, stream
from week2.switch.mix import CARDS
from week2.switch.conversation import incoming, MIX, RELIABILITY
from week2.predict.engine import simulate, Options
from week2.studies.allocation.scan import slope
from week2.lengths import MATERIAL_TOKENS, formats
from week2.demo.verification import DEFAULT_PERCENT, DEFAULT_TARGET

OUT = Path(__file__).with_name("results")


def one(job):
    extended, seed, T, w = job
    tasks = incoming(800, seed, T, MIX, True)
    cfg = Config(
        cards=CARDS,
        styles=True,
        revised=True,
        tuned=True,
        local=True,
        refined=True,
        synthetic=True,
        extended=extended,
        regenerate=DEFAULT_PERCENT / 100,
        horizon=T,
    )
    stats, hist, calls = simulate(
        tasks,
        seed,
        Options(target=DEFAULT_TARGET / 100, reliability=RELIABILITY),
        cfg,
        finish_all=False,
    )
    out = dict(
        extra=MATERIAL_TOKENS if extended else 0,
        style="/".join(str(a[1]) for a in formats(extended)),
        seed=seed,
        T=T,
        w=w,
    )
    for sec in (75, 180, 300, 360, 450, 540, 600):
        out["h" + str(sec)] = sum(
            c.model == "H"
            and c.start is not None
            and c.start <= sec
            and (c.end is None or c.end > sec)
            for c in calls
        ) / (cfg.layout["H"] * cfg.limit("H"))
    occ = dict.fromkeys("HML", 0.0)
    q = [0] * (T + 1)
    wait = 0
    done = []
    first = []
    for c in calls:
        if c.arrival >= T:
            continue
        start = min(T, c.start or T)
        end = min(T, c.end or T)
        if c.arrival >= w and not c.retry:
            first.append(c)
        if c.end and c.end >= w and not c.next:
            done.append(c)
        occ[c.model] += max(0, end - max(w, start))
        wait += max(0, start - max(c.arrival, w))
        q[ceil(c.arrival)] += 1
        q[ceil(start)] -= 1
    span = T - w
    for m in "HML":
        out[m] = occ[m] / span / cfg.layout[m] / cfg.limit(m)
        out["share" + m] = mean(c.model == m for c in first)
    q = list(accumulate(q))[w:T]
    out.update(
        queue=wait / span,
        drift=slope(q),
        early=mean(q[: span // 3]),
        late=mean(q[-(span // 3) :]),
        q95=sorted(q)[int(0.95 * span)],
        tps=len(done) / span,
        ratio=len(done) / sum(t.arrival >= w for t in tasks),
        latency=mean(c.end - tasks[c.task].arrival for c in done),
        accuracy=mean(c.correct for c in done),
        prompt=mean(c.prompt for c in first),
        visible=mean(c.visible for c in first),
        thinking=mean(c.thinking for c in first),
    )
    stream.cache_clear()
    return out


def execute(name, jobs):
    with ProcessPoolExecutor(6) as pool, (OUT / (name + ".csv")).open(
        "w", newline=""
    ) as f:
        for i, r in enumerate(pool.map(one, jobs)):
            if i == 0:
                writer = csv.DictWriter(f, fieldnames=r)
                writer.writeheader()
            writer.writerow(r)
            f.flush()
    print(name, i + 1, flush=True)


if __name__ == "__main__":
    execute(
        "token_load",
        [
            (extended, s, t, w)
            for t, w, seeds in [
                (600, 180, range(801, 811)),
                (3600, 600, range(811, 816)),
            ]
            for s in seeds
            for extended in (True, False)
        ],
    )

"""Sustained open-loop capacity study. Fixed workload and model parameters."""

import argparse, csv, gzip, heapq, os
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from dataclasses import replace
from hashlib import sha256
from itertools import product
from statistics import fmean
from .common import Trial, ROOT, DEFAULT_MIX, workload, percentile, read

DIR = Path(os.environ.get("FINROUTE_E5_DIR", ROOT / "capacity"))
DIR.mkdir(parents=True, exist_ok=True)
POLICIES = ("rule", "queue", "expected", "cluster", "boost")
COARSE = (5, 7.5, 10, 12.5, 15, 17.5, 20)
WARM = 180
FOLLOW = 600
BLOCK = 180


class Continuous(Trial):
    def __init__(self, policy, q, seed, window):
        static = policy in ("rule", "M/high", "H/max")
        cards = {"M/high": (0, 48, 0), "H/max": (48, 0, 0)}.get(policy)
        super().__init__(
            q * 60, seed, policy, "none" if static else "luna", cards=cards
        )
        self.cut = WARM + window
        self.done = 0
        self.times = []
        self.correct = 0
        self.wait_total = 0

    def successor(self, c, t):
        nxt = super().successor(c, t)
        if nxt is None:
            state = self.sessions.pop(c.task)
            self.done += 1
            if WARM <= state.task.arrival < self.cut:
                self.times.append(t - state.task.arrival)
                self.correct += int(c.correct)
                self.wait_total += sum(x.start - x.arrival for x in state.history)
        return nxt


def slope(x):
    mid = (len(x) - 1) / 2
    return sum((i - mid) * v for i, v in enumerate(x)) / (
        len(x) * (len(x) ** 2 - 1) / 12
    )


def classify(series, q):
    later = series[len(series) // 2 :]
    n = sum(r[1] for r in later)
    complete = sum(r[2] for r in later)
    growth = (later[-1][3] - series[len(series) // 2 - 1][3]) / n
    assert n - complete == later[-1][3] - series[len(series) // 2 - 1][3]
    trends = [slope([r[i] for r in later]) for i in range(3, 7)]
    # Positive slopes use the same 2% budget globally and within each pool.
    result = {}
    for tol, label in ((0.02, "pass98"), (0.01, "pass99")):
        result[label] = int(growth <= tol and max(trends) <= tol * q)
    return dict(
        completion=complete / n,
        growth=growth,
        slope=trends[0],
        h_slope=trends[1],
        m_slope=trends[2],
        l_slope=trends[3],
        early_queue=fmean(sum(r[4:7]) for r in series[: len(series) // 2]),
        late_queue=fmean(sum(r[4:7]) for r in later),
        tail_queue=sum(later[-1][4:7]),
        **result
    )


def run(job):
    policy, q, seed, window = job
    c = Continuous(*job)
    offset = 0
    sample = []
    observed = []
    fingerprint = sha256()
    arrived = lastdone = 0
    stop = c.cut + FOLLOW
    for t in range(1, stop + 1):
        if (t - 1) % BLOCK == 0:
            block = (t - 1) // BLOCK
            flow = workload(q * 60, seed + block * 10000, BLOCK, DEFAULT_MIX)
            for item in flow:
                a = replace(item, id=offset, arrival=item.arrival + t - 1)
                if a.arrival < c.cut:
                    fingerprint.update(repr((a.id, a.case, a.arrival)).encode())
                if WARM <= a.arrival < c.cut:
                    observed.append(a.arrival)
                c.push(a.arrival, None, a)
                offset += 1
        while c.events and c.events[0][0] < t:
            now, serial, r, item = heapq.heappop(c.events)
            if item is not None:
                c.submit(now, r, item)
            elif r.phase and r.phase["serial"] == serial:
                c.finish(r, now)
        c.released.clear()
        total = c.done + len(c.sessions)
        if WARM < t <= c.cut:
            queues = [sum(len(r.waiting) for r in c.pools[m]) for m in "HML"]
            sample.append(
                (t - WARM, total - arrived, c.done - lastdone, len(c.sessions), *queues)
            )
        arrived, lastdone = total, c.done
        if t >= c.cut and len(c.times) == len(observed):
            break
    assert len(sample) == window and sum(r[1] for r in sample) == len(observed)
    pending = [
        t - s.task.arrival
        for s in c.sessions.values()
        if WARM <= s.task.arrival < c.cut
    ]
    n = len(observed)
    assert n == len(pending) + len(c.times)
    lower = c.times + pending
    return (
        dict(
            policy=policy,
            rate=q,
            seed=seed,
            window=window,
            stream=fingerprint.hexdigest(),
            n=n,
            done=len(c.times),
            censored=len(pending),
            follow=t - c.cut,
            seconds=fmean(c.times) if not pending else "",
            p95=percentile(c.times, 0.95) if not pending else "",
            wait=c.wait_total / n if not pending else "",
            accuracy=c.correct / n if not pending else "",
            mean_floor=fmean(lower),
            p95_floor=percentile(lower, 0.95),
            **classify(sample, q)
        ),
        sample,
    )


def execute(label, jobs):
    jobs = list(jobs)
    DIR.mkdir(exist_ok=True)
    fn = DIR / (label + ".csv")
    if fn.exists():
        raise FileExistsError(fn)
    with ProcessPoolExecutor(max_workers=int(os.getenv("DEFENSE_WORKERS", 5))) as pool:
        futures = {pool.submit(run, j): j for j in jobs}
        with fn.open("w", newline="") as f, gzip.open(
            DIR / (label + "_seconds.csv.gz"), "wt", newline=""
        ) as trace:
            raw = csv.writer(trace, lineterminator="\n")
            raw.writerow(
                (
                    "policy",
                    "rate",
                    "seed",
                    "window",
                    "t",
                    "arrivals",
                    "completions",
                    "open",
                    "H",
                    "M",
                    "L",
                )
            )
            for i, fu in enumerate(as_completed(futures), 1):
                row, seq = fu.result()
                if i == 1:
                    writer = csv.DictWriter(f, list(row), lineterminator="\n")
                    writer.writeheader()
                writer.writerow(row)
                f.flush()
                raw.writerows((*futures[fu], *s) for s in seq)
                print(
                    label,
                    i,
                    len(jobs),
                    futures[fu],
                    row["pass98"],
                    round(row["completion"], 4),
                    flush=True,
                )
    ordered = sorted(
        read(fn), key=lambda r: (r["policy"], float(r["rate"]), int(r["seed"]))
    )
    with fn.open("w", newline="") as f:
        writer = csv.DictWriter(f, ordered[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(ordered)


def fine_grid():
    from collections import defaultdict

    tested = defaultdict(list)
    for r in read(DIR / "coarse.csv"):
        tested[r["policy"], float(r["rate"])].append(int(r["pass98"]))
    for method in POLICIES:
        low = max(
            q for q in COARSE if len(tested[method, q]) == 3 and all(tested[method, q])
        )
        for step in (1, 2, 3):
            for z in range(501, 506):
                yield method, low + step * 0.625, z, 900


def grid(label):
    if label == "coarse":
        return product(POLICIES, COARSE, range(501, 504), [900])
    if label == "fine":
        return fine_grid()
    cases = {
        "confirm": [
            ("rule", [11.25, 11.875]),
            ("queue", [14.375, 15]),
            ("expected", [15.625, 16.25]),
            ("cluster", [15.625, 16.25]),
            ("boost", [15.625, 16.25]),
        ],
        "single": [("H/max", [1, 2, 3, 4, 5]), ("M/high", [15, 20, 25, 30, 35])],
        "single_confirm": [("H/max", [3, 3.5, 4]), ("M/high", [25, 26.25])],
        "upper": [
            ("M/high", [27.5]),
            ("cluster", [16.875]),
            ("boost", [16.875]),
            ("expected", [16.875]),
        ],
    }
    short = label == "single"
    return [
        (p, q, z, 900 if short else 1800)
        for p, qs in cases[label]
        for q in qs
        for z in range(501, 504 if short else 506)
    ]


STAGES = ("coarse", "fine", "confirm", "single", "single_confirm", "upper")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=STAGES + ("all",))
    args = parser.parse_args()
    for label in STAGES if args.stage == "all" else (args.stage,):
        execute(label, grid(label))

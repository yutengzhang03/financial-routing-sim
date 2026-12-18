"""Mechanism audit on immutable forecasts. No inference or network access."""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from itertools import product
from statistics import fmean
from pathlib import Path
import csv
from week2.predict.engine import ACTIONS, Replica
from week2.predict.solver import HIGH_ACTIONS, choose
from week2.lengths import HIGH
from week3.lab.ideal import IdealClock, DEFAULT_MIX, workload, SEEDS, HORIZON, BANK
from week3.study import MEASURED
from week3.cross.common import DATASETS, read, digest
from week3.cross.experiment import stream, lengths
from week3.cross.measured import predictions

OUT = Path(__file__).parent / "results"
PAIR = ("routefm", "joey")
OTHERS = tuple(m for m in MEASURED if m not in PAIR)


def write(name, rows):
    OUT.mkdir(exist_ok=True)
    with (OUT / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def identity(i, b, v, t, s):
    return s


class Audit(IdealClock):
    def __init__(self, router, seed, policy, mode):
        super().__init__(policy, seed, router=router)
        self.opt = replace(self.opt, decode_predictor=identity)
        self.scenario = mode
        self.diag = Counter()
        self.unpin = mode in ("unpinned", "reference")
        if mode in ("cold", "unpinned", "reference", "flat", "spread"):
            self.cfg = replace(self.cfg, cache=False)

    def select(self, state, prev, viable, first, retry, detail):
        local = choose(viable, first, retry)
        if self.scenario in ("pre_only", "decode_only", "cold_price"):
            # Change only the peer term, never execution or a request's own cost.
            for plan in viable:
                i = plan.first
                m = ACTIONS[i].model
                replica, _, _, _, speed = detail[m]
                _, cached, _, _, prefill, _ = detail[i]
                cap = self.cfg.limit(m) - 1
                n = min(
                    cap,
                    len(replica.waiting) + sum(c.end is None for c in replica.active),
                )
                extra = min(cap, replica.load()) * cached / speed
                base = (
                    1 + self.cfg.regenerate
                ) * n * prefill + self.cfg.regenerate * extra
                effects = detail["effects"]
                if self.scenario == "pre_only":
                    effects[i] = base
                elif self.scenario == "decode_only":
                    effects[i] = max(0.0, effects[i] - base)
                else:
                    effects[i] += n * cached / speed
        pick = super().select(state, prev, viable, first, retry, detail)
        src, dst = [ACTIONS[p.first].model for p in (local, pick)]
        if self.scenario == "block_mh" and (src, dst) == ("M", "H"):
            pick = local
            dst = src
        d = self.diag
        d["changed"] += int(local.first != pick.first)
        d["from_mh"] += int((src, dst) == ("M", "H"))
        d["offered_m"] += int(any(ACTIONS[p.first].model == "M" for p in viable))
        d["offered_l"] += int(any(ACTIONS[p.first].model == "L" for p in viable))
        d["mh_only"] += int({ACTIONS[p.first].model for p in viable} == {"M", "H"})
        d["only_mh_high"] += int(all(ACTIONS[p.first].level in HIGH for p in viable))
        d["high"] += int(ACTIONS[pick.first].level in HIGH)
        return pick

    def finish(self, r, t, cut=False):
        p = r.phase
        if not cut and p["decode"]:
            k = len(p["decode"])
            self.diag["width_" + r.model] += p["span"] * k * k
        super().finish(r, t, cut)

    def submit(self, t, replica, item):
        if self.unpin and getattr(item, "turn", 0) > 0 and not item.retry:
            replica = None
        super().submit(t, replica, item)

    def decide(self, state, prev):
        if prev and self.unpin:
            # Choose the least loaded replica even on same-model continuations.
            chosen = min(self.pools[prev.model], key=Replica.load)
            prev = replace(prev, replica=chosen.index)
        if self.scenario == "reference":
            # W2 history correction uses model-specific reference lengths.
            # Apply the exact reference version below via the CASES adapter.
            state.history_tokens = 0
        return super().decide(state, prev)


def summary(clock, ds, router, seed, policy, mode, rate, horizon=180):
    calls = clock.released
    first = [c for c in calls if not c.retry]
    assert all(c.end is not None for c in calls)
    n = len(first)
    d = clock.diag
    row = dict(
        dataset=ds,
        router=router,
        seed=seed,
        policy=policy,
        mode=mode,
        rate=rate,
        steps=n,
        calls=len(calls),
        dispatch_rate=len(calls) / horizon,
        **{
            k: d[k] / n
            for k in (
                "changed",
                "from_mh",
                "offered_l",
                "offered_m",
                "mh_only",
                "only_mh_high",
                "high",
            )
        }
    )
    for m in "HML":
        group = [c for c in calls if c.model == m]
        ticks = sum(c.output - 1 for c in group)
        row[m] = sum(not c.retry for c in group) / n
        row[m + "_width"] = d["width_" + m] / ticks if ticks else 0
        row[m + "_step_ms"] = (
            1000 * sum(c.end - c.first - c.peer_prefill_s for c in group) / ticks
            if ticks
            else 0
        )
        row[m + "_wait"] = sum(c.start - c.arrival for c in group) / n
        row[m + "_decode"] = sum(c.end - c.first for c in group) / n
        row[m + "_tokens"] = sum(c.output for c in group) / n
    row.update(
        tokens=sum(c.output for c in calls) / n,
        input=sum(c.prompt for c in calls) / n,
        cached=sum(c.cached for c in calls) / n,
        wait=sum(c.start - c.arrival for c in calls) / n,
        head=sum(c.first - c.start for c in calls) / n,
        mixed=sum(c.peer_prefill_s for c in calls) / n,
        pure=sum(c.end - c.first - c.peer_prefill_s for c in calls) / n,
        dispatch=sum(c.transfer + c.routing_s for c in calls) / n,
        switches=sum(c.switch for c in calls) / n,
    )
    row["seconds"] = sum(row[k] for k in ("wait", "head", "mixed", "pure", "dispatch"))
    return row


def swap(router, case, turn, signal):
    # Keep the candidate length forecast fixed; change only the score source.
    belief, _ = predictions(router, case, turn, signal)
    decider, _ = predictions("decider12", case, turn, signal)
    return belief, tuple(
        sum(x * y for x, y in zip(decider, a.success)) for a in HIGH_ACTIONS
    )


def single(job):
    ds, router, seed, policy, mode, q = job
    rows = [r for r in read("items.csv") if r["part"] == "eval" and r["dataset"] == ds]
    tasks = stream(rows, "natural", q, seed)
    clock = Audit(router, seed, policy, mode)
    clock.forecaster = swap if mode == "swap_scores" else predictions
    with lengths(rows):
        clock.run([(t, [t]) for t in tasks])
    row = summary(clock, ds, router, seed, policy, mode, q)
    latency = fmean(clock.sessions[t.id].history[-1].end - t.arrival for t in tasks)
    assert abs(row["seconds"] - latency) < 1e-8
    return row


def main():
    ref = {
        (r["dataset"], r["router"], int(r["seed"]), r["method"], float(r["rate"])): r
        for name in ("cached", "api")
        for r in read("measured_" + name + ".csv")
    }
    jobs = list(
        product(DATASETS, MEASURED, SEEDS, ("expected", "cluster"), ["single"], [15])
    )
    jobs += list(product(DATASETS, PAIR, SEEDS, ["cluster"], ["block_mh"], [15]))
    jobs += list(
        product(DATASETS, PAIR, SEEDS, ["expected", "cluster"], ["swap_scores"], [15])
    )
    jobs += list(
        product(DATASETS, PAIR, SEEDS, ["expected", "cluster"], ["single"], [45])
    )
    rows = []
    with ProcessPoolExecutor(6) as pool:
        for j, r in zip(jobs, pool.map(single, jobs)):
            ds, m, z, p, k, q = j
            if k == "single":
                old = ref[ds, m, z, p, q]
                assert all(
                    abs(r[f] - float(old[f])) < 1e-7
                    for f in ["seconds", "wait", "tokens", "H", "M", "L"]
                )
            rows.append(r)
            if len(rows) % 60 == 0:
                print(len(rows), flush=True)
    write("single.csv", rows)


if __name__ == "__main__":
    main()

"""Fixed-cost scheduling on real Decisions scores. Never substitute another model's decisions."""

import json, csv, sys, math, statistics as st
from pathlib import Path
from functools import lru_cache
from dataclasses import replace
from itertools import product
from concurrent.futures import ProcessPoolExecutor
from defense.common import Trial, BANK, NAMES
from week3.router import forecast, normalized

OUT = Path(__file__).resolve().parent / "results"


@lru_cache(None)
def entries(name):
    data = {}
    if name == "routefm":
        for case, steps in BANK.items():
            for i, s in enumerate(steps):
                data[case, i] = (*forecast(name, case, i, s["signal"]), None)
    else:
        for x in json.loads((OUT / (name + ".json")).read_text()):
            a = x["action"] if "/" in x["action"] else x["action"].replace("_", "/", 1)
            assert a in NAMES
            data[x["case"], x["turn"]] = (normalized(x["prob"]), None, a)
    assert len(data) == 427
    return data


class Compare(Trial):
    def __init__(self, name, rate, seed, policy):
        super().__init__(rate, seed, "boost" if policy == "boost" else "expected")
        self.router = name
        self.plan = policy
        self.rows = entries(name)
        self.forecaster = lambda _, k, i, s: self.rows[k, i][:2]
        self.opt = replace(
            self.opt,
            router=name,
            target=0 if policy == "native" else 0.95,
            predict_cache=policy != "static",
            predict_queue=policy != "static",
        )

    def select(self, state, prev, viable, first, retry, detail):
        if self.plan == "native":
            a = self.rows[state.task.case, len(state.status)][2]
            return next(r for r in viable if NAMES[r.first] == a)
        return super().select(state, prev, viable, first, retry, detail)


def run(job):
    m, r, s, p = job
    c = Compare(*job)
    row = c.evaluate(check_archive=False)
    row.update(policy=p)
    if p == "native":
        assert all(
            NAMES[x.action_id] == c.rows[c.sessions[x.task].task.case, x.turn][2]
            for x in c.released
            if not x.retry
        )
    return row


def main(models, tag):
    jobs = [
        (m, r, s, p)
        for m, r, s, p in product(
            models,
            [450, 800, 900],
            range(301, 306),
            ["native", "static", "expected", "boost"],
        )
        if not (m == "routefm" and p == "native")
    ]
    with ProcessPoolExecutor(4) as pool, (OUT / (tag + ".csv")).open("w") as f:
        for i, row in enumerate(pool.map(run, jobs)):
            if not i:
                w = csv.DictWriter(f, list(row))
                w.writeheader()
            w.writerow(row)
            f.flush()
            if (i + 1) % 15 == 0:
                print(i + 1, len(jobs), row["router"], row["rate"], flush=True)


if __name__ == "__main__":
    main(sys.argv[2:], sys.argv[1])

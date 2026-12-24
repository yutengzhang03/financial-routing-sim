"""Measure in-window generation at the four archived highest stable points."""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch
import csv, os, math
from defense import e5
from defense.common import ROOT, read

RATES = {"rule": 11.25, "queue": 14.375, "expected": 15.625, "boost": 15.625}


class Meter(e5.Continuous):
    def __init__(self, *args):
        super().__init__(*args)
        self.tokens = 0

    def finish(self, r, t, cut=False):
        assert not cut
        p = r.phase
        if e5.WARM <= t < self.cut:
            self.tokens += sum(c.processed + n == c.prompt for c, n in p["prefill"])
        if e5.WARM <= t and p["start"] < self.cut and p["decode"]:
            if p["start"] >= e5.WARM and t < self.cut:
                ticks = p["span"]
            else:
                ticks = sum(
                    e5.WARM <= p["start"] + j * p["tick"] < self.cut
                    for j in range(1, p["span"] + 1)
                )
            self.tokens += ticks * len(p["decode"])
        super().finish(r, t, cut)


def measure(ref):
    job = (ref["policy"], float(ref["rate"]), int(ref["seed"]), int(ref["window"]))
    clock = Meter(*job)
    with patch.object(e5, "Continuous", return_value=clock):
        r, s = e5.run(job)
    assert r["pass98"] == 1 and r["censored"] == 0
    for k in ("stream", "n", "done", "pass98", "follow"):
        assert str(r[k]) == ref[k], k
    assert math.isclose(r["seconds"], float(ref["seconds"]), abs_tol=1e-7)
    assert all(
        not a.phase or a.phase["start"] >= clock.cut
        for pool in clock.pools.values()
        for a in pool
    )
    return dict(
        policy=job[0],
        rate=job[1],
        seed=job[2],
        window=job[3],
        stream=r["stream"],
        output=clock.tokens,
        tps=clock.tokens / job[3],
        finished_per_s=sum(a[2] for a in s) / job[3],
    )


def main():
    refs = read(ROOT / "capacity/confirm.csv")
    jobs = [
        a
        for a in refs
        if a["policy"] in RATES
        and float(a["rate"]) == RATES[a["policy"]]
        and int(a["window"]) == 1800
    ]
    assert len(jobs) == 20
    with ProcessPoolExecutor(
        max_workers=int(os.environ.get("SERVING_WORKERS", "3"))
    ) as pool:
        out = []
        for r in pool.map(measure, jobs):
            out.append(r)
            print(r["policy"], r["seed"], round(r["tps"]), flush=True)
    with Path(__file__).with_name("stable.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=out[0], lineterminator="\n")
        w.writeheader()
        w.writerows(out)


if __name__ == "__main__":
    main()

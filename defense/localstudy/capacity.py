"""Repeat existing W4 stability checks for an on-premise router, under continuous arrivals."""

from .replay import Replay, OUT
from defense import e5
from concurrent.futures import ProcessPoolExecutor, as_completed
import csv, sys, os


class Live(Replay):
    def __init__(self, policy, q, seed, window):
        super().__init__(q * 60, seed, policy, "forest")
        self.cut = e5.WARM + window
        self.done = self.correct = 0
        self.times = []
        self.wait_total = 0.0

    def successor(self, c, t):
        nxt = super().successor(c, t)
        if nxt is None:
            state = self.sessions.pop(c.task)
            self.done += 1
            if e5.WARM <= state.task.arrival < self.cut:
                self.times.append(t - state.task.arrival)
                self.correct += int(c.correct)
                self.wait_total += sum(x.start - x.arrival for x in state.history)
        return nxt


def work(job):
    # Replace the factory in this worker only. Reuse W4's sampler, tail followup and pass rules.
    old = e5.Continuous
    try:
        e5.Continuous = Live
        return e5.run(job)[0]
    finally:
        e5.Continuous = old


def run(name, window, count, grid):
    jobs = [
        (k, q, z, window)
        for k in grid
        for q in grid[k]
        for z in range(501, 501 + count)
    ]
    with ProcessPoolExecutor(int(os.getenv("JOBS", "4"))) as pool, (
        OUT / (name + ".csv")
    ).open("w") as fp:
        for i, f in enumerate(as_completed([pool.submit(work, j) for j in jobs])):
            r = f.result()
            if not i:
                w = csv.DictWriter(fp, fieldnames=list(r))
                w.writeheader()
            w.writerow(r)
            fp.flush()
            print(
                r["policy"],
                r["rate"],
                r["seed"],
                r["pass98"],
                round(r["completion"], 3),
                round(r["late_queue"]),
                flush=True,
            )


if __name__ == "__main__":
    run(
        sys.argv[1],
        int(sys.argv[2]),
        int(sys.argv[3]),
        {
            k: list(map(float, v.split(",")))
            for k, v in (x.split("=") for x in sys.argv[4:])
        },
    )

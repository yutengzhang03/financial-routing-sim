"""Exploratory demand gate on new arrival seeds. The 427 questions stay unchanged."""

from collections import deque
from concurrent.futures import ProcessPoolExecutor
from itertools import product
from .replay import Replay, OUT, csv, os
from week2.predict.engine import Routed
from week2.predict.solver import choose
from week3.alpha.policy import choose_dynamic


class Gate(Replay):
    def __init__(self, rate, seed, policy, router):
        super().__init__(rate, seed, "boost" if policy == "gate" else policy, router)
        self.window = deque()
        self.policy = policy
        self.enabled = 0

    def submit(self, t, replica, item):
        if not isinstance(item, Routed):
            self.window.append(t)
        super().submit(t, replica, item)

    def select(self, state, prev, viable, first, retry, detail):
        now = state.task.arrival if prev is None else prev.end
        while self.window and self.window[0] <= now - 30:
            self.window.popleft()
        assert not self.window or self.window[-1] <= now + 1e-9
        high = now >= 15 and len(self.window) >= 10.5 * min(now, 30)
        if self.policy == "boost" or (self.policy == "gate" and high):
            self.enabled += 1
            return choose_dynamic("boost", self.limits, viable, first, retry, detail)[0]
        return choose(viable, first, retry)


def run(job):
    r, q, z, policy = job
    c = Gate(q, z, policy, r)
    row = c.evaluate(check_archive=False)
    row.update(policy=policy, enabled=c.enabled / row["steps"])
    return row


if __name__ == "__main__":
    jobs = product(
        ("forest", "word"),
        (450, 800, 900),
        range(701, 706),
        ("direct", "expected", "boost", "gate"),
    )
    with ProcessPoolExecutor(int(os.getenv("JOBS", 3))) as pool, (
        OUT / "gate.csv"
    ).open("w") as f:
        for j, r in enumerate(pool.map(run, jobs)):
            if j == 0:
                w = csv.DictWriter(f, list(r))
                w.writeheader()
            w.writerow(r)
            f.flush()
            if j % 20 == 19:
                print(j + 1, r["router"], r["rate"], r["enabled"], flush=True)

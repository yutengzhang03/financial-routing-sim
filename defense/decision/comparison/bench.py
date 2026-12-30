from defense.decision.replay import Compare
from defense import e5
from week3.lab.ideal import replay
from itertools import product
from concurrent.futures import ProcessPoolExecutor, as_completed
from statistics import mean
import csv, sys


class Test(Compare):
    def __init__(self, m, q, z, p):
        super().__init__(m, q, z, p)
        if p in ["queue", "wait"]:
            self.method = p


class Live(Test):
    def __init__(self, p, q, z, window):
        super().__init__("decider12", q * 60, z, p)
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


def cap(job):
    old = e5.Continuous
    try:
        e5.Continuous = Live
        row, ss = e5.run(job)
        for i in range(0, len(ss), 180):
            row["Q" + str(i // 180 + 1)] = mean(sum(r[4:7]) for r in ss[i : i + 180])
        return row
    finally:
        e5.Continuous = old


def run(job):
    m, q, z, p = job
    if p == "random":
        from week3.lab.ideal import run as base

        _, c = replay("all10", q, z)
        r = base(("all10", q, z))
    else:
        c = Test(m, q, z, p)
        r = c.evaluate(check_archive=False)
    a = c.released
    ttft = mean(x.first - x.arrival + x.transfer + x.routing_s for x in a)
    ttlt = mean(x.end - x.arrival + x.transfer + x.routing_s for x in a)
    assert abs(r["seconds"] * r["n"] - ttlt * len(a)) < 1e-4
    return dict(
        router=m,
        rate=q / 60,
        seed=z,
        policy=p,
        ttft=ttft,
        ttlt=ttlt,
        **{
            k: r[k]
            for k in ["n", "stream", "seconds", "accuracy", "p95", "wait", "calls"]
        }
    )


def write(name, jobs, fn):
    with ProcessPoolExecutor(5) as pool, open(name + ".csv", "w") as f:
        for i, fu in enumerate(as_completed([pool.submit(fn, j) for j in jobs])):
            r = fu.result()
            if i == 0:
                w = csv.DictWriter(f, list(r))
                w.writeheader()
            w.writerow(r)
            f.flush()
            if fn == cap:
                print(
                    r["policy"],
                    r["rate"],
                    r["seed"],
                    r["pass98"],
                    round(r["late_queue"]),
                    flush=True,
                )


if __name__ == "__main__":
    if sys.argv[1] == "short":
        jobs = list(
            product(
                ["decider12"],
                [450, 800, 900],
                range(301, 306),
                ["native", "static", "queue", "wait", "expected", "boost", "random"],
            )
        )
        jobs += list(
            product(
                ["joey", "nemotron", "flash12", "drex", "routefm", "laya"],
                [900],
                range(301, 306),
                ["boost"],
            )
        )
        write("final", jobs, run)
    else:
        grid = [
            (p, float(q), z, int(sys.argv[2]))
            for arg in sys.argv[4:]
            for p, qs in [arg.split("=")]
            for q in qs.split(",")
            for z in range(501, 501 + int(sys.argv[3]))
        ]
        write(sys.argv[1], grid, cap)

"""Fill the short-run comparison matrix, then test unseen arrival/answer seeds."""

from itertools import product
from week3.lab.paired import SEEDS, RATES, MEASURED
from .common import Trial, run_grid, read, OUT

POLICIES = ("random", "queue", "load", "wait")
HOLD = tuple(range(601, 606))


def trial(job):
    method, rate, seed, m = job
    return Trial(rate, seed, method, m).evaluate(check_archive=seed in SEEDS)


def verify():
    extra = read(OUT / "e6_baselines.csv")
    check = read(OUT / "e6_holdout.csv")
    assert len(extra) == 320 and len(check) == 240
    ref = read(OUT / "reference.csv")
    for t in extra:
        original = next(
            x
            for x in ref
            if (x["seed"], x["rate"], x["router"])
            == (t["seed"], t["rate"], t["router"])
        )
        assert all(
            original[k] == t[k] for k in ("stream", "retry_hash", "steps", "n", "calls")
        )
    for r in RATES:
        for z in HOLD:
            grp = [
                x
                for x in check
                if int(x["seed"]) == z and round(float(x["rate"]) * 60) == r
            ]
            assert (
                len(grp) == 16 and len({(t["policy"], t["router"]) for t in grp}) == 16
            )
            assert (
                len(
                    {
                        (x["stream"], x["n"], x["steps"], x["calls"], x["retry_hash"])
                        for x in grp
                    }
                )
                == 1
            )
    print("E6 coverage and pairing verified")


if __name__ == "__main__":
    run_grid("e6_baselines.csv", trial, product(POLICIES, RATES[:2], SEEDS, MEASURED))
    run_grid(
        "e6_holdout.csv", trial, product(("expected", "cluster"), RATES, HOLD, MEASURED)
    )
    verify()

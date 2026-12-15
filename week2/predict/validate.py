"""Confirm the 900-user operating points with fresh traffic, on the same 120 cases."""

from concurrent.futures import ProcessPoolExecutor
from statistics import mean

from .experiment import OUT, read, run, csv_write
from .engine import Options


def main():
    jobs = []
    for r in read(OUT / "envelope.csv"):
        if int(r["users"]) == 900 and float(r["task_floor"]) == 0.95 and r["step_target"]:
            target = float(r["step_target"])
            jobs.extend(
                (r["mode"], 900, s, Options(target=target, ideal=r["mode"] == "ideal"))
                for s in range(501, 506)
            )
    with ProcessPoolExecutor(max_workers=5) as pool:
        rows = list(pool.map(run, jobs))
    assert len(rows) == 10
    for a, b in zip(rows[:5], rows[5:]):
        assert a["stream_hash"] == b["stream_hash"]
    for mode in ("ideal", "predict"):
        batch = [r for r in rows if r["mode"] == mode]
        print(mode, mean(r["accuracy"] for r in batch), mean(r["mean_s"] for r in batch))
    csv_write(OUT / "validation.csv", rows)


if __name__ == "__main__":
    main()

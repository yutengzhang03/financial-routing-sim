from occupancy import load
from compare import spec, HERE
import csv
from concurrent.futures import ProcessPoolExecutor
from statistics import mean

if __name__ == "__main__":
    jobs = [("p97", n, s, 3600, 600) for n in [370, 380, 390] for s in spec["seeds"]]
    with ProcessPoolExecutor(5) as ex:
        rows = list(ex.map(load, jobs))
    with (HERE / "near.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
    for n in (370, 380, 390):
        sample = [r for r in rows if r["users"] == n]
        print(
            n,
            [
                round(mean(r[k] for r in sample), 4)
                for k in ("accuracy", "mean_s", "avgq", "trend", "H", "M", "L")
            ],
            max(r["trend"] for r in sample),
        )

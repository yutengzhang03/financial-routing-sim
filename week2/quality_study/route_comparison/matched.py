from compare import simulate, spec, HERE
from concurrent.futures import ProcessPoolExecutor
import csv
from statistics import mean

if __name__ == "__main__":
    jobs = [
        (p, n, s, 3600, 600)
        for n in (370, 380)
        for p in ("joint", "H48")
        for s in spec["seeds"]
    ]
    with ProcessPoolExecutor(3) as ex, (HERE / "matched.csv").open(
        "w", newline=""
    ) as f:
        for i, r in enumerate(ex.map(simulate, jobs)):
            if i == 0:
                w = csv.DictWriter(f, fieldnames=r.keys())
                w.writeheader()
            w.writerow(r)
            f.flush()

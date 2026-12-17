"""Compare the two interactive quality scenarios on paired open-loop tasks."""

from concurrent.futures import ProcessPoolExecutor
from itertools import product
from statistics import mean
import csv
from .tuning import OUT, run


def main():
    jobs = product(
        [("open", 800), ("paired", 800), ("paired", 450), ("fixed", 800)],
        range(401, 406),
        [False, True],
    )
    with ProcessPoolExecutor(6) as pool, (OUT / "refinement.csv").open(
        "w", newline=""
    ) as f:
        for i, r in enumerate(
            pool.map(
                run,
                [
                    (mode, n, seed, True, True, 94, refined)
                    for (mode, n), seed, refined in jobs
                ],
            )
        ):
            if i == 0:
                writer = csv.DictWriter(f, fieldnames=r)
                writer.writeheader()
            writer.writerow(r)
            f.flush()


if __name__ == "__main__":
    main()

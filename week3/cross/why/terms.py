"""Split peer cost into its components without changing the physical clock."""

from itertools import product
from concurrent.futures import ProcessPoolExecutor
from .replay import single, PAIR, DATASETS, MEASURED, SEEDS, write
from .turns import one


def main():
    with ProcessPoolExecutor(4) as pool:
        jobs = product(
            DATASETS, PAIR, SEEDS, ["cluster"], ["pre_only", "decode_only"], [15]
        )
        write("components.csv", list(pool.map(single, jobs)))
        print("single done", flush=True)
        jobs = product(MEASURED, SEEDS, ["cluster"], ["cold_price"], [450, 800, 900])
        write("cache_price.csv", list(pool.map(one, jobs)))
        print("chain done", flush=True)


if __name__ == "__main__":
    main()

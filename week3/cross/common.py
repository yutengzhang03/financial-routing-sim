import csv
from pathlib import Path
from hashlib import sha256
from statistics import fmean
from math import ceil

OUT = Path(__file__).parent / "results"
DATASETS = ("ConvFinQA", "FinQA", "TAT-QA")


def digest(value):
    return sha256(value if isinstance(value, bytes) else value.encode()).hexdigest()


def dump(name, rows):
    OUT.mkdir(exist_ok=True)
    with (OUT / name).open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def read(name):
    with (OUT / name).open() as f:
        return list(csv.DictReader(f))


def quant(xs, p=0.95):
    return sorted(xs)[ceil(len(xs) * p) - 1]

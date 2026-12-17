"""Score the same frozen Luna judgments using two operation counts."""

import csv
from decimal import Decimal
from pathlib import Path
from statistics import median
from .openai_decisions import LEVELS

USAGE = Path(__file__).with_name("results") / "luna_usage.csv"


def describe(rows):
    if len(rows) != 427 or {int(r["index"]) for r in rows} != set(range(427)):
        raise ValueError("Luna records are incomplete or duplicated")
    result = {}
    for key in ("reference", "remaining"):
        matrix = [[0] * 3 for _ in LEVELS]
        for r in rows:
            matrix[LEVELS.index(r[key])][LEVELS.index(r["difficulty"])] += 1
        result[key] = matrix
    missed = [
        r for r in rows if r["reference"] == "multi" and r["difficulty"] == "single"
    ]
    result.update(
        n=len(rows),
        missed=len(missed),
        reusable=sum(
            r["remaining"] == "single" and int(r["reused_ops"]) > 0 for r in missed
        ),
        tokens=sum(int(r["input_tokens"]) for r in rows),
        ms=round(median(float(r["wall_ms"]) for r in rows)),
        estimated=str(sum(Decimal(r["usd"]) for r in rows)),
    )
    return result


def luna_summary():
    with USAGE.open(encoding="utf-8") as f:
        return describe(list(csv.DictReader(f)))

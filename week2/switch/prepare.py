"""Derive visible question classes and hidden program dependencies from D1's archive."""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

from week2.baseline.day3 import digest, split_cases

ROOT = Path(__file__).parent


def signal(question):
    if re.search(r"\b(percent(?:age)?|ratio|relative|proportion|growth|relation)\b", question, re.I):
        return "ratio"
    if re.search(
        r"\b(change|difference|average|sum|total|divided|plus|times|increase|decrease)\b", question, re.I
    ):
        return "math"
    return "lookup"


def describe(row):
    a = row["annotation"]
    turns = []
    for i, (question, program, group) in enumerate(
        zip(a["dialogue_break"], a["turn_program"], a["qa_split"], strict=True)
    ):
        operations = program.count("(")
        # Link the longest prior program reused in this computation and the latest
        # explicit lookup of each operand. Respect independent subquestions.
        parents = set()
        if operations:
            operands = set(re.findall(r"(?<![#\w.])-?\d+(?:\.\d+)?", program))
            found_program = False
            for j in reversed(range(i)):
                if a["qa_split"][j] != group:
                    continue
                previous = a["turn_program"][j]
                if previous in operands:
                    parents.add(j)
                    operands.remove(previous)
                if not found_program and "(" in previous and program.startswith(previous + ","):
                    parents.add(j)
                    found_program = True
        turns.append(dict(signal=signal(question), difficulty=min(operations, 2), parents=sorted(parents)))
    return turns


def prepare(archive):
    from week2.demo.examples import EXAMPLES

    with ZipFile(archive) as z:
        raw = z.read("data/dev.json")
    manifest = json.loads((ROOT.parent / "benchmark/summary.json").read_text())
    if hashlib.sha256(raw).hexdigest() != manifest["dev_sha256"]:
        raise ValueError("ConvFinQA dev hash mismatch")
    evaluation = set(split_cases()[1])
    rows = {r["id"]: describe(r) for r in json.loads(raw) if r["id"] in evaluation}
    groups = defaultdict(list)
    for case, turns in rows.items():
        groups[len(turns)].append(case)
    # Proportional subsample by dialogue length, with the six demonstration cases included.
    selected = set(EXAMPLES.values())
    for length, cases in groups.items():
        take = max(1, round(120 * len(cases) / len(rows)))
        chosen = selected.intersection(cases)
        selected.update(sorted(set(cases) - selected, key=digest)[: max(0, take - len(chosen))])
    for case in sorted(selected - set(EXAMPLES.values()), key=digest, reverse=True):
        if len(selected) <= 120:
            break
        if sum(len(rows[k]) == len(rows[case]) for k in selected) > 1:
            selected.remove(case)
    selected.update(sorted(set(rows) - selected, key=digest)[: 120 - len(selected)])
    assert len(selected) == 120 and selected <= evaluation
    (ROOT / "cases.json").write_text(json.dumps({k: rows[k] for k in sorted(selected)}, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", required=True)
    prepare(parser.parse_args().archive)

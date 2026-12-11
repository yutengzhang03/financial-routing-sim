"""Measure consecutive prompt token-ID overlap using the D1 archive and vocabularies."""

import argparse
import csv
import json
from pathlib import Path
from zipfile import ZipFile

from .count_convfinqa import DEV_HASH, sha, token_encoder, turns


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("archive", "large", "middle", "small", "out"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    with ZipFile(args.archive) as archive:
        raw = archive.read("data/dev.json")
    if sha(raw) != DEV_HASH:
        raise ValueError("D1 dataset hash mismatch")
    root = Path(__file__).parent
    manifest = json.loads((root / "summary.json").read_text())["models"]
    with (root / "turn_lengths.csv").open() as f:
        counts = {(r["model"], r["task_id"], int(r["turn"])): int(r["input"]) for r in csv.DictReader(f)}
    with args.out.open("w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(("model", "case", "turn", "shared_input_prefix"))
        for tier, path in zip("HML", (args.large, args.middle, args.small)):
            for name, expected in manifest[tier]["assets"].items():
                if sha((path / name).read_bytes()) != expected:
                    raise ValueError(f"{tier} tokenizer hash mismatch")
            encode = token_encoder(tier, path)
            for case in json.loads(raw):
                previous = []
                for index, _, prompt, _ in turns(case):
                    current = encode(prompt)
                    assert len(current) == counts.pop((tier, case["id"], index))
                    common = next(
                        (i for i, (a, b) in enumerate(zip(previous, current)) if a != b),
                        min(len(previous), len(current)),
                    )
                    writer.writerow((tier, case["id"], index, common))
                    previous = current
    assert not counts


if __name__ == "__main__":
    main()

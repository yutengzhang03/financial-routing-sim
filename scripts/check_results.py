#!/usr/bin/env python3
"""Validate accounting and hashes in a generated experiment directory."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path, nargs="?", default=Path("outputs/week1"))
    args = parser.parse_args()
    report = json.loads((args.directory / "results.json").read_text())
    manifest = json.loads((args.directory / "manifest.json").read_text())
    assert manifest["results_sha256"] == sha256(args.directory / "results.json")
    assert manifest["summary_sha256"] == sha256(args.directory / "summary.csv")
    assert manifest["report_sha256"] == sha256(args.directory / "report.md")
    for run in report["raw_runs"]:
        assert run["completed"] == run["arrivals"], run
        assert math.isclose(run["on_time_rate"] + run["timeout_rate"], 1.0), run
        assert run["routed"].get("qwen", 0) + run["routed"].get("deepseek", 0) == run["arrivals"], run
    print(f"OK: {len(report['raw_runs'])} runs, accounting and hashes verified")


if __name__ == "__main__":
    main()

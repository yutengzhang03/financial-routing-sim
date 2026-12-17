"""Verify paired replays, compute conditional break-even thresholds, and draw the D4 figure."""

import argparse
import csv
import hashlib
import json
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path
from statistics import mean

from .day3 import csv_write
from .day3_report import interval
from .day4 import (
    BASE_ERROR,
    CASES,
    CONFIG,
    D3,
    DETECT,
    FACTORS,
    RATES,
    REPAIR_OUTPUT,
    ROOT,
    SEEDS,
    SOURCE,
    Scenario,
    bills,
    scenarios,
    boundary_cells,
)

METRICS = (
    "offered_tokens",
    "offered_thinking",
    "throughput",
    "ontime_rate",
    "coverage",
    "p95_complete",
    "pending",
    "waiting_calls",
    "repair_submitted",
    "undetected",
    "offered_repair",
    "offered_undetected",
    "prefill",
    "cache_saved",
    "cache_hits",
    "compatible_successors",
    "gpu_busy_s",
    "recompute",
)


def read(root, name):
    with (root / name).open() as f:
        return list(csv.DictReader(f))


def entry(r):
    return (
        r["load"],
        Scenario(r["policy"], r["errors"] == "True", float(r["reduction"]), float(r["extra"]), r["cache"]),
        int(r["seed"]),
    )


def thresholds():
    cases = D3["evaluation_cases"]
    eligible = mean(any(t["role"] == "review" for t in CASES[c, "M"]) for c in cases)
    records = []
    for scale in (0.5, 1.0, 1.5):
        spends = {
            m: mean(
                sum(a[1] - b[1] for a, b in zip(bills(c, m, "step", scale), bills(c, m, "light", 1)))
                for c in cases
            )
            for m in RATES
        }
        spends["mix"] = sum(spends[m] * v for m, v in RATES.items()) / sum(RATES.values())
        for model, extra in spends.items():
            for cost in (500, 1500, 3000, 6000):
                for detection in (0.5, 0.8, 1.0):
                    threshold = extra / (eligible * detection * cost)
                    records.append(
                        dict(
                            model=model,
                            scale=scale,
                            repair_output=cost,
                            detection=detection,
                            eligible=eligible,
                            extra_thinking=extra,
                            avoided_repairs_per_task=extra / cost,
                            raw_error_reduction=threshold,
                            reachable=threshold <= BASE_ERROR,
                        )
                    )
    return records


def generate(root):
    config = json.loads((root / "config.json").read_text())
    for path in (SOURCE, ROOT / "prefixes.csv", CONFIG, CONFIG.parent / "baseline" / "d3/config.json"):
        assert hashlib.sha256(path.read_bytes()).hexdigest() == config["hashes"][path.name]
    assert config["prefill_tokens_s"] == D3["prefill_tokens_s"]
    assert config["reference_rates"] == RATES
    raw = read(root, "runs.csv") + read(root, "boundary.csv")
    runs = {entry(r): r for r in raw}
    expected = {(l, c, s) for l in FACTORS for c in scenarios(l) + boundary_cells(l) for s in SEEDS}
    assert set(runs) == expected and len(raw) == len(runs)
    summaries, comparisons = [], []
    for load in FACTORS:
        for cell in scenarios(load) + boundary_cells(load):
            batch = [runs[load, cell, s] for s in SEEDS]
            for r in batch:
                b = runs[load, Scenario("light"), int(r["seed"])]
                assert b["cohort_hash"] == r["cohort_hash"]
                assert int(r["tasks"]) == int(r["complete"]) + int(r["pending"]) and int(r["rejected"]) == 0
                assert int(r["ontime"]) <= int(r["mature"])
                assert int(r["generated"]) == sum(
                    int(r[k]) for k in ("thinking", "visible", "repair_generated")
                )
                assert int(r["repair_submitted"]) <= int(r["offered_repair"])
            summaries.append(
                dict(load=load, **asdict(cell), **{k: mean(float(r[k]) for r in batch) for k in METRICS})
            )
            pairs = []
            if cell.policy != "light":
                pairs.append(("vs_light", Scenario("light", cell.errors, cache=cell.cache)))
            if cell.cache == "sticky_warm":
                pairs.append(
                    (
                        "cache_vs_sticky_cold",
                        Scenario(cell.policy, cell.errors, cell.reduction, cell.extra, "sticky_cold"),
                    )
                )
            elif cell.cache == "sticky_cold":
                pairs.append(
                    ("affinity_vs_free", Scenario(cell.policy, cell.errors, cell.reduction, cell.extra))
                )
            for comparison, base in pairs:
                for metric in (
                    "offered_tokens",
                    "throughput",
                    "ontime_rate",
                    "coverage",
                    "p95_complete",
                    "prefill",
                ):
                    diffs = [
                        float(r[metric]) - float(runs[load, base, int(r["seed"])][metric]) for r in batch
                    ]
                    avg, lo, hi = interval(diffs)
                    comparisons.append(
                        dict(
                            load=load,
                            **asdict(cell),
                            comparison=comparison,
                            metric=metric,
                            mean=avg,
                            lo95=lo,
                            hi95=hi,
                        )
                    )
    peers = read(root, "peers.csv")
    peer_data = {entry(r): r for r in peers}
    peer_cells = [
        Scenario("light"),
        Scenario("light", True),
        Scenario("step", True, 0.2),
        Scenario("step", True, 0.4),
    ]
    assert len(peers) == len(peer_data) == 20
    for cell in peer_cells:
        for s in SEEDS:
            key = ("heavy", cell, s)
            assert all(peer_data[key][k] == runs[key][k] for k in ("cohort_hash", "complete", "throughput"))
            assert peer_data[key]["peers"] == peer_data["heavy", peer_cells[0], s]["peers"]
    csv_write(root / "summary.csv", summaries)
    csv_write(root / "paired.csv", comparisons)
    csv_write(root / "thresholds.csv", thresholds())
    return summaries, comparisons


def plot(root, comparisons):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, (a, b) = plt.subplots(1, 2, figsize=(11, 4.25), layout="constrained")
    colors = ("#31847d", "#354f85", "#a25634")
    for scale, color in zip((0.5, 1.0, 1.5), colors):
        r = next(
            r
            for r in thresholds()
            if r["model"] == "mix" and r["scale"] == scale and r["detection"] == DETECT
        )
        x = range(1000, 6001, 50)
        a.plot(
            x,
            [100 * r["extra_thinking"] / (r["eligible"] * DETECT * c) for c in x],
            color=color,
            label=f"{scale:g}× extra thinking",
        )
    a.axhspan(40, 100, color="#e6e6e6", alpha=0.7)
    a.text(3500, 65, "Beyond assumed 40% base error", ha="center", fontsize=9)
    a.axvline(REPAIR_OUTPUT, color="#777", linestyle=":", linewidth=1)
    a.set(
        xlabel="Generated tokens per repair",
        ylabel="Required error reduction (percentage points)",
        title="A   Token break-even",
        ylim=(0, 80),
    )
    a.legend(frameon=False, loc="upper right", fontsize=8)
    for load, color in zip(FACTORS, colors):
        rows = sorted(
            [
                r
                for r in comparisons
                if r["comparison"] == "vs_light"
                and r["metric"] == "ontime_rate"
                and r["policy"] == "step"
                and r["errors"]
                and r["cache"] == "free_cold"
                and r["extra"] == 1
                and r["load"] == load
            ],
            key=lambda r: r["reduction"],
        )
        x = [r["reduction"] * 100 for r in rows]
        y = [r["mean"] * 100 for r in rows]
        b.errorbar(
            x,
            y,
            yerr=[
                [100 * (r["mean"] - r["lo95"]) for r in rows],
                [100 * (r["hi95"] - r["mean"]) for r in rows],
            ],
            fmt="o-",
            color=color,
            capsize=3,
            label=load,
        )
    b.axhline(0, color="#777", linewidth=1)
    b.set(
        xlabel="Assumed error reduction at first review (pp)",
        ylabel="Step minus light, on-time rate (pp)",
        title="B   60-second task deadline",
        xticks=[0, 20, 25, 30, 40],
    )
    b.legend(frameon=False)
    for ax in (a, b):
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="y", alpha=0.15)
    fig.savefig(root / "break-even.png", dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=ROOT)
    p.add_argument("--plot", action="store_true")
    args = p.parse_args()
    _, diff = generate(args.out)
    if args.plot:
        plot(args.out, diff)

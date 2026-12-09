#!/usr/bin/env python3
"""Run the reproducible week-1 experiment matrix using only the standard library."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from financial_routing.simulation import make_deployments, mean_workload, reference_capacity, sample_requests, simulate, summarize


def aggregate(rows: list[dict]) -> dict:
    numeric = {k for k, v in rows[0].items() if isinstance(v, (int, float)) and k != "arrivals"}
    out = {k: statistics.mean(row[k] for row in rows) for k in sorted(numeric)}
    out["arrivals"] = round(statistics.mean(row["arrivals"] for row in rows), 1)
    out["seed_std_correct_on_time_rate"] = statistics.stdev(row["correct_on_time_rate"] for row in rows) if len(rows) > 1 else 0.0
    out["routed"] = {
        model: round(statistics.mean(row["routed"].get(model, 0) for row in rows), 1)
        for model in rows[0]["routed"]
    }
    out["all_accounting_balanced"] = all(row["accounting_balanced"] for row in rows)
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=ROOT / "configs/week1.json")
    parser.add_argument("--output", type=Path, default=ROOT / "outputs/week1")
    parser.add_argument("--repetitions", type=int)
    args = parser.parse_args()
    config = json.loads(args.config.read_text())
    if args.repetitions is not None:
        config["repetitions"] = args.repetitions
    args.output.mkdir(parents=True, exist_ok=True)
    rows = []
    for efficiency in config["qwen_efficiency_sensitivity"]:
        capacity = reference_capacity(config, efficiency)
        for load in config["arrival_profile"]["loads"]:
            lam = capacity * load
            for seed_index in range(config["repetitions"]):
                seed = config["seed"] + seed_index
                requests = sample_requests(config, lam, seed)
                for strategy in config["pools"]:
                    for scenario in config["quality_scenarios"]:
                        result = simulate(config, requests, strategy, efficiency, scenario)
                        rows.append({
                            "qwen_efficiency": efficiency, "load_vs_all_qwen": load,
                            "arrival_rate": lam, "seed": seed, "strategy": strategy,
                            "quality_scenario": scenario, **summarize(result),
                        })
    groups: dict[tuple, list[dict]] = {}
    for row in rows:
        key = (row["qwen_efficiency"], row["load_vs_all_qwen"], row["strategy"], row["quality_scenario"])
        groups.setdefault(key, []).append(row)
    summary = []
    for key, group in groups.items():
        efficiency, load, strategy, scenario = key
        summary.append({
            "qwen_efficiency": efficiency, "load_vs_all_qwen": load, "arrival_rate": group[0]["arrival_rate"],
            "strategy": strategy, "quality_scenario": scenario, **aggregate(group),
        })
    deployments = {str(e): {k: vars(v) for k, v in make_deployments(config, e, "mixed_rule").items()} for e in config["qwen_efficiency_sensitivity"]}
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "config_sha256": hashlib.sha256(args.config.read_bytes()).hexdigest(),
        "python": platform.python_version(),
        "config": config,
        "workload_means": dict(zip(("input_tokens", "output_tokens", "routine_fraction"), mean_workload(config))),
        "reference_capacities_req_s": {str(e): reference_capacity(config, e) for e in config["qwen_efficiency_sensitivity"]},
        "deployment_parameters": deployments,
        "summary": summary,
        "raw_runs": rows,
        "limitations": [
            "Effective M/G/(cB) queues with B=30, not token-level continuous batching or KV simulation.",
            "Qwen service speed is a compute-and-memory roofline estimate; efficiency is swept 0.1/0.2/0.3.",
            "DeepSeek calibration is one third-party 4xH100 point with 2000-character prompts and max_output=300.",
            "Quality probabilities and error complementarity are hypothetical, not measured financial accuracy.",
            "Load is relative to modeled mixed-pool capacity, not observed company traffic.",
        ],
    }
    (args.output / "results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    with (args.output / "summary.csv").open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(summary[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(summary)
    manifest = {
        "config_sha256": report["config_sha256"], "python": platform.python_version(),
        "raw_runs": len(rows), "summary_rows": len(summary),
        "results_sha256": hashlib.sha256((args.output / "results.json").read_bytes()).hexdigest(),
        "report_sha256": "", "summary_sha256": hashlib.sha256((args.output / "summary.csv").read_bytes()).hexdigest(),
    }
    write_markdown(report, args.output / "report.md")
    manifest["report_sha256"] = hashlib.sha256((args.output / "report.md").read_bytes()).hexdigest()
    (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"Wrote {len(rows)} runs / {len(summary)} summary rows to {args.output}")


def pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def write_markdown(report: dict, path: Path) -> None:
    base = [r for r in report["summary"] if r["qwen_efficiency"] == 0.2]
    lines = [
        "# 第一周单轮仿真：初步结果", "",
        "> 自动生成文件。所有数字都是指定假设下的仿真结果，不是公司实测，也不是两模型金融准确率测评。", "",
        "## 实验口径", "",
        f"- 请求长度：均值 {report['workload_means']['input_tokens']:.0f} input / {report['workload_means']['output_tokens']:.0f} output token；输出为假设的对数正态分布。",
        f"- 固定预算：12 张 H100 SXM 80GB；全 Qwen=12 副本，全 DeepSeek=3 副本，混合=8 Qwen+1 DeepSeek。",
        f"- 混合池基准容量 {report['reference_capacities_req_s']['0.2']:.2f} req/s；到达率取其 0.3/0.8/1.2 倍。SLA=10s，FIFO，{report['config']['repetitions']} 个随机种子。",
        "- DeepSeek 使用公开 4×H100 测点；Qwen 使用 FP8 理论估算，计算效率 0.2，并扫描 0.1/0.3。",
        "- 质量情景：equal（两模型同正确率）、complementary（Qwen 擅长常规、DeepSeek 擅长难题）、deepseek_advantage（DeepSeek 难题优势更大）。", "",
        "## 核心结果：正确且按时完成率", "",
        "| 负载 | 策略 | equal | complementary | deepseek_advantage |",
        "|---|---|---:|---:|---:|",
    ]
    for load in (0.3, 0.8, 1.2):
        for strategy in ("all_qwen", "all_deepseek", "mixed_rule", "random_mixed", "queue_aware"):
            cells = []
            for scenario in ("equal", "complementary", "deepseek_advantage"):
                row = next(r for r in base if r["load_vs_all_qwen"] == load and r["strategy"] == strategy and r["quality_scenario"] == scenario)
                cells.append(pct(row["correct_on_time_rate"]))
            lines.append(f"| {load:.1f}× | {strategy} | " + " | ".join(cells) + " |")
    lines += ["", "## 基准情景的时延与稳定性（complementary）", "",
              "| 负载 | 策略 | 按时率 | P95 等待(s) | P95 端到端(s) | DeepSeek 分流 |",
              "|---:|---|---:|---:|---:|---:|"]
    for load in (0.3, 0.8, 1.2):
        for strategy in ("all_qwen", "all_deepseek", "mixed_rule", "random_mixed", "queue_aware"):
            row = next(r for r in base if r["load_vs_all_qwen"] == load and r["strategy"] == strategy and r["quality_scenario"] == "complementary")
            lines.append(f"| {load:.1f}× | {strategy} | {pct(row['on_time_rate'])} | {row['p95_wait_seconds']:.2f} | {row['p95_latency_seconds']:.2f} | {pct(row['routed'].get('deepseek', 0) / max(1, row['arrivals']))} |")
    lines += ["", "## Qwen 效率敏感性（complementary，正确且按时完成率）", "",
              "| 负载 | 策略 | η=0.1 | η=0.2 | η=0.3 |", "|---:|---|---:|---:|---:|"]
    for load in (0.3, 0.8, 1.2):
        for strategy in ("all_qwen", "all_deepseek", "mixed_rule", "queue_aware"):
            cells = []
            for efficiency in (0.1, 0.2, 0.3):
                row = next(r for r in report["summary"] if r["qwen_efficiency"] == efficiency and r["load_vs_all_qwen"] == load and r["strategy"] == strategy and r["quality_scenario"] == "complementary")
                cells.append(pct(row["correct_on_time_rate"]))
            lines.append(f"| {load:.1f}× | {strategy} | " + " | ".join(cells) + " |")
    lines += ["", "## 解读边界", ""]
    lines += [f"- {item}" for item in report["limitations"]]
    lines += ["- 每个策略使用相同请求流、随机种子、任务混合与硬件预算；到达、完成、超时全部保留。",
              "- η 变化时到达率按该η下的混合池容量重新归一化，因此比较的是相对压力，不是固定 QPS。", ""]
    path.write_text("\n".join(lines))


if __name__ == "__main__":
    main()

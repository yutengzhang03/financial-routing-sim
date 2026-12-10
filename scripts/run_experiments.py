#!/usr/bin/env python3
"""Run the reproducible week-1 experiment matrix using only the standard library."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import platform
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from financial_routing.simulation import make_deployments, mean_model_calls_per_task, mean_workload, reference_capacity, sample_requests, simulate, strategy_capacities, summarize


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
    for efficiency in config["qwen_decode_memory_efficiency_sensitivity"]:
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
                            "qwen_memory_efficiency": efficiency, "load_vs_ideal_mixed": load,
                            "arrival_rate": lam, "seed": seed, "strategy": strategy,
                            "quality_scenario": scenario, **summarize(result),
                        })
    groups: dict[tuple, list[dict]] = {}
    for row in rows:
        key = (row["qwen_memory_efficiency"], row["load_vs_ideal_mixed"], row["strategy"], row["quality_scenario"])
        groups.setdefault(key, []).append(row)
    summary = []
    for key, group in groups.items():
        efficiency, load, strategy, scenario = key
        summary.append({
            "qwen_memory_efficiency": efficiency, "load_vs_ideal_mixed": load, "arrival_rate": group[0]["arrival_rate"],
            "strategy": strategy, "quality_scenario": scenario, **aggregate(group),
        })
    deployments = {str(e): {k: vars(v) for k, v in make_deployments(config, e, "mixed_rule").items()} for e in config["qwen_decode_memory_efficiency_sensitivity"]}
    limitations = [
        "Effective M/G/(cB) queues, not token-level continuous batching or KV simulation.",
        "Qwen service speed is a compute-and-memory roofline estimate; decode memory efficiency is swept at fixed compute efficiency.",
        "DeepSeek calibration is one third-party 4xH100 point with 2000-character prompts and max_output=300.",
        "Quality probabilities and error complementarity are hypothetical, not measured target-task accuracy.",
        "Load is relative to ideal aggregate mixed-pool capacity, not the static rule's achievable capacity or observed company traffic.",
    ]
    if config["name"] == "week1-production-code-agent":
        limitations += [
            "Production token counts, task weights, calls per task and deadlines are assumptions; Qoder publishes context windows and Credits, not these token measurements.",
            "DeepSeek B=30 service measurements are reused at B=4; Qwen KV feasibility at 128K context is unverified.",
            "Quality scenarios are not coding-task evaluations.",
        ]
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "config_sha256": hashlib.sha256(args.config.read_bytes()).hexdigest(),
        "python": platform.python_version(),
        "config": config,
        "workload_means": dict(zip(("input_tokens", "output_tokens", "routine_fraction"), mean_workload(config))),
        "mean_model_calls_per_user_task": mean_model_calls_per_task(config),
        "ideal_aggregate_mixed_capacities_req_s": {str(e): reference_capacity(config, e) for e in config["qwen_decode_memory_efficiency_sensitivity"]},
        "strategy_capacities_req_s": {str(e): strategy_capacities(config, e) for e in config["qwen_decode_memory_efficiency_sensitivity"]},
        "deployment_parameters": deployments,
        "summary": summary,
        "raw_runs": rows,
        "limitations": limitations,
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
    base = [r for r in report["summary"] if r["qwen_memory_efficiency"] == 0.5]
    sla_text = ", ".join(
        f"{k}={v.get('deadline_seconds', report['config']['deadline_seconds']):g}s"
        for k, v in report["config"]["workload"]["tasks"].items()
    )
    is_production = report["config"]["name"] == "week1-production-code-agent"
    title = "生产代码 Agent 单轮调用仿真：初步结果" if is_production else "第一周单轮仿真：初步结果"
    warning = "所有数字都是指定假设下的仿真结果，不是公司实测，也不是代码能力测评。" if is_production else "所有数字都是指定假设下的仿真结果，不是公司实测，也不是两模型金融准确率测评。"
    lines = [
        f"# {title}", "",
        f"> 自动生成文件。{warning}", "",
        "## 实验口径", "",
        f"- 请求长度：均值 {report['workload_means']['input_tokens']:.0f} input / {report['workload_means']['output_tokens']:.0f} output token；输出为假设的对数正态分布。",
        f"- 固定预算：{report['config']['total_h100_gpus']} 张 H100 SXM 80GB；全 Qwen={report['config']['pools']['all_qwen']['qwen']} 副本，全 DeepSeek={report['config']['pools']['all_deepseek']['deepseek']} 副本，混合={report['config']['pools']['mixed_rule']['qwen']} Qwen+{report['config']['pools']['mixed_rule']['deepseek']} DeepSeek。",
        f"- 理想混合池总容量 {report['ideal_aggregate_mixed_capacities_req_s']['0.5']:.2f} 模型调用/s；到达率取其 0.3/0.8/1.2 倍。FCFS，{report['config']['repetitions']} 个随机种子；预热 300s 真实进入队列。",
        f"- 平均每个用户任务触发 {report['mean_model_calls_per_user_task']:.2f} 次模型调用；各任务 SLA：{sla_text}。",
        "- DeepSeek 使用公开 4×H100 测点；Qwen 使用 FP8 理论估算，计算效率固定 0.2，decode 内存效率扫描 0.25/0.5/0.75。",
        "- 质量情景：equal（两模型同正确率）、complementary（Qwen 擅长常规、DeepSeek 擅长难题）、deepseek_advantage（DeepSeek 难题优势更大）。", "",
        "## 核心结果：正确且按时完成率", "",
        "| 负载 | 策略 | equal | complementary | deepseek_advantage |",
        "|---|---|---:|---:|---:|",
    ]
    for load in (0.3, 0.8, 1.2):
        for strategy in ("all_qwen", "all_deepseek", "mixed_rule", "random_mixed", "queue_aware"):
            cells = []
            for scenario in ("equal", "complementary", "deepseek_advantage"):
                row = next(r for r in base if r["load_vs_ideal_mixed"] == load and r["strategy"] == strategy and r["quality_scenario"] == scenario)
                cells.append(pct(row["correct_on_time_rate"]))
            lines.append(f"| {load:.1f}× | {strategy} | " + " | ".join(cells) + " |")
    lines += ["", "## 各策略的理论可达容量（模型调用/s，η_mem=0.5）", "",
              "| 策略 | 容量 | 说明 |", "|---|---:|---|"]
    capacity_notes = {
        "all_qwen": f"{report['config']['pools']['all_qwen']['qwen']} 个 Qwen 副本",
        "all_deepseek": f"{report['config']['pools']['all_deepseek']['deepseek']} 个 DeepSeek 副本",
        "mixed_rule": "受 DeepSeek 难题腿限制，不是两池容量直接相加",
        "random_mixed": "按理想容量比例分流", "queue_aware": "理想总容量；实际受在线估计误差影响",
    }
    for strategy, capacity in report["strategy_capacities_req_s"]["0.5"].items():
        lines.append(f"| {strategy} | {capacity:.2f} | {capacity_notes[strategy]} |")
    lines += ["", "## 基准情景的时延与稳定性（complementary）", "",
              "| 负载 | 策略 | 按时率 | P95 等待(s) | P95 端到端(s) | DeepSeek 分流 |",
              "|---:|---|---:|---:|---:|---:|"]
    for load in (0.3, 0.8, 1.2):
        for strategy in ("all_qwen", "all_deepseek", "mixed_rule", "random_mixed", "queue_aware"):
            row = next(r for r in base if r["load_vs_ideal_mixed"] == load and r["strategy"] == strategy and r["quality_scenario"] == "complementary")
            lines.append(f"| {load:.1f}× | {strategy} | {pct(row['on_time_rate'])} | {row['p95_wait_seconds']:.2f} | {row['p95_latency_seconds']:.2f} | {pct(row['routed'].get('deepseek', 0) / max(1, row['arrivals']))} |")
    lines += ["", "## Qwen decode 内存效率敏感性（complementary，正确且按时完成率）", "",
              "到达率随参考容量重新归一化，因此这是“效率＋相对压力”的联合情景，不是固定 QPS 实验。", "",
              "| 负载 | 策略 | η_mem=0.25 | η_mem=0.5 | η_mem=0.75 |", "|---:|---|---:|---:|---:|"]
    for load in (0.3, 0.8, 1.2):
        for strategy in ("all_qwen", "all_deepseek", "mixed_rule", "queue_aware"):
            cells = []
            for efficiency in (0.25, 0.5, 0.75):
                row = next(r for r in report["summary"] if r["qwen_memory_efficiency"] == efficiency and r["load_vs_ideal_mixed"] == load and r["strategy"] == strategy and r["quality_scenario"] == "complementary")
                cells.append(pct(row["correct_on_time_rate"]))
            lines.append(f"| {load:.1f}× | {strategy} | " + " | ".join(cells) + " |")
    lines += ["", "## 配对比较（complementary，η_mem=0.5）", "",
              "相同请求流与种子，差值以百分点计；95% CI 仅表示随机种子波动，不覆盖参数不确定性。", "",
              "| 负载 | 对比 | 平均差 | 95% CI |", "|---:|---|---:|---:|"]
    config = report["config"]
    for load in (0.3, 0.8, 1.2):
        for candidate, baseline in (("queue_aware", "all_qwen"), ("queue_aware", "random_mixed")):
            diffs = []
            for seed in range(config["seed"], config["seed"] + config["repetitions"]):
                def value(strategy: str) -> float:
                    return next(
                        r["correct_on_time_rate"] for r in report["raw_runs"]
                        if r["qwen_memory_efficiency"] == 0.5 and r["load_vs_ideal_mixed"] == load
                        and r["strategy"] == strategy and r["quality_scenario"] == "complementary" and r["seed"] == seed
                    )
                diffs.append(value(candidate) - value(baseline))
            mean_diff = statistics.mean(diffs)
            half_width = 1.96 * statistics.stdev(diffs) / math.sqrt(len(diffs)) if len(diffs) > 1 else 0.0
            lines.append(f"| {load:.1f}× | {candidate} − {baseline} | {mean_diff * 100:+.2f} | [{((mean_diff - half_width) * 100):+.2f}, {((mean_diff + half_width) * 100):+.2f}] |")
    lines += ["", "## 解读边界", ""]
    lines += [f"- {item}" for item in report["limitations"]]
    lines += ["- 每个策略使用相同请求流、随机种子、任务混合与硬件预算；到达、完成、超时全部保留。",
              "- η_mem 变化时到达率按新的理想混合池容量重新归一化，因此比较的是相对压力，不是固定 QPS。", ""]
    path.write_text("\n".join(lines))


if __name__ == "__main__":
    main()

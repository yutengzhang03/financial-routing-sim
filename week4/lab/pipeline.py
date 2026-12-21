"""Adapters shared between the offline CLI and the W4 test center."""

import json, math
from pathlib import Path
from collections import Counter
from week2.switch.policy import BANK
from week4.config import NAMES, check
from .dataset import queries, build, digest, coverage
from .router import features, evaluate, experiment, predict, fit
from .hardware import convert, summary


def read(path):
    return json.loads(
        Path(path).read_text(encoding="utf-8-sig"),
        parse_constant=lambda x: (_ for _ in ()).throw(ValueError("非有限数值")),
    )


def to_features(t):
    # A fixed semantic-preserving formatting test. It does not change the labels.
    messages = t["messages"]
    variation = messages[:-1] + [
        dict(messages[-1], content=messages[-1]["content"] + "\n请简要作答。")
    ]
    return dict(
        features(t),
        labels=t["labels"],
        perturbed=features(dict(t, messages=variation))["vector"],
    )


def as_features(data, seed=301):
    return [to_features(t) for t in build(data, seed)]


def archived(root):
    """Use only the two previously approved train/validation partitions."""
    root = Path(root)
    source = root / "data/router-stage-v1"
    labels = read(root / "runs/router-stage-v1-analysis/labels.json")
    models = {"luna": "Luna", "qwen": "Qwen Flash"}
    # Join successful request meters without retaining the prompts, outputs,
    # response identifiers, endpoint details or payment information.
    meters = {}
    for folder in (
        "luna-router-stage-v1",
        "qwen-flash-router-stage-v1",
        "openai-luna-terra-v1",
        "opencode-go-pilot-v1",
    ):
        for raw in (root / "runs" / folder / "results.jsonl").read_text().splitlines():
            r = json.loads(raw)
            model = r["model_id"]
            if model not in ("gpt-6-luna", "qwen3.8-flash") or r["status"] not in (
                "success",
                "complete",
            ):
                continue
            k = ("runs/" + folder, r["case_id"], model)
            check(k not in meters, "重复的历史调用")
            is_luna = model == "gpt-6-luna"
            u = r["usage"] if is_luna else r["accounting"]["tokens"]
            cache = (
                u.get("input_tokens_details", {}).get("cached_tokens")
                if is_luna
                else u.get("cached_input_tokens")
            )
            meters[k] = (
                u["input_tokens"],
                u["output_tokens"],
                cache,
                r.get("latency_seconds"),
            )
    tasks = []
    obs = []
    for split in ["train", "validation"]:
        for line in (source / split / "cases.jsonl").read_text().splitlines():
            item = json.loads(line)
            key = item["id"]
            messages = item["messages"]
            tasks.append(
                dict(
                    id=key,
                    messages=messages,
                    group=item["group_id"],
                    split=split,
                    task=item["task"],
                )
            )
            for m, name in models.items():
                a = labels[m][key]
                check(a["input_sha256"] == digest(messages), "历史作答和题目不匹配")
                model = "gpt-6-luna" if m == "luna" else "qwen3.8-flash"
                inn, out, hit, time = meters[a["source"], key, model]
                check(
                    (inn, out) == (a["input_tokens"], a["output_tokens"]),
                    "历史用量不一致",
                )
                obs.append(
                    dict(
                        version=model,
                        cache_tokens=hit,
                        elapsed_ms=None if time is None else 1000 * time,
                        id=key,
                        candidate=name,
                        status="ok",
                        judge="archived",
                        correct=a["correct"],
                        input_tokens=a["input_tokens"],
                        output_tokens=a["output_tokens"],
                        cost_usd=a["cost"],
                    )
                )
    rows = as_features(
        dict(tasks=tasks, observations=obs, candidates=list(models.values()))
    )
    check(
        len(rows) == 240 and sum(t["split"] == "train" for t in rows) == 180,
        "历史样本数量变化",
    )
    # Reversible public content and identifiers stay at source. Export structure only.
    for i, t in enumerate(rows):
        t.update(
            id=f"pair-{i+1:03d}",
            group=f"group-{i+1:03d}",
            input_hash=digest(t["input_hash"]),
        )
    return rows


def to_console(rows, scores):
    output = {k: [None] * len(v) for k, v in BANK.items()}
    for r in rows:
        group = r.get("case", r.get("group"))
        turn = r["turn"] - 1
        check(
            group in output
            and 0 <= turn < len(output[group])
            and output[group][turn] is None,
            "ConvFinQA 对话标识或轮次无效",
        )
        score = scores[r["id"]]
        check(set(score) == set(NAMES), "需要 H/M/L 的全部十档分数")
        values = [score[m] for m in NAMES]
        check(
            all(type(v) in (int, float) and 0 <= v <= 1 for v in values),
            "预测值须为 0 至 1",
        )
        output[group][turn] = values
    check(all(None not in v for v in output.values()), "必须覆盖 427 轮才能导入")
    return output


def run_eval(rows, part, tau, external=None, costs=None, learn=True):
    if learn:
        model, scores, report = experiment(rows, part, tau, external, costs)
    else:
        report = evaluate(rows, external or {}, part, tau, costs)
        report.update(coverage=coverage(rows))
        model = scores = None
    return dict(model=model, scores=scores, report=report)


def exports(rows):
    return {
        s: [r for r in rows if r["split"] == s] for s in ("train", "validation", "test")
    }


def lab_request(body):
    check(isinstance(body, dict), "提交内容须为对象")
    action = body.get("action")
    data = body.get("data")
    if action == "gpu":
        table = summary(data)
        try:
            hardware, table = convert(data, body.get("base"))
        except ValueError as e:
            return dict(table=table, reason=str(e), hardware=None)
        return dict(table=table, hardware=hardware)
    if action == "archive":
        rows = read(Path(__file__).parent / "results/paired.json")
        part = "validation"
    else:
        check(action in ("build", "evaluate"), "未知测试操作")
        check(isinstance(data, dict), "请上传任务包")
        rows = build(data)
        if action == "build":
            return dict(
                coverage=coverage(rows),
                files=exports(rows),
                inputs=[{k: v for k, v in t.items() if k != "labels"} for t in rows],
            )
        part = body.get("part", "validation")
        rows = [to_features(t) for t in rows]
    check(len(rows) <= 4000, "页面限 4000 轮，更大数据请使用命令行")
    return run_eval(
        rows,
        part,
        body.get("tau", 0.8),
        None if action == "archive" else data.get("predictions"),
        None if action == "archive" else data.get("estimated_costs"),
        learn=action == "archive" or any(r["split"] == "train" for r in rows),
    )

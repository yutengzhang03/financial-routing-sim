"""Small per-candidate logistic models and a replay evaluator with no API calls."""

import math, re, time
from collections import Counter
from statistics import fmean, median
from week4.config import check
from .dataset import coverage, number, ident, digest, SPLITS


def feature_vector(t):
    # Never use ids, targets, model outputs or timings as predictive features.
    msg = t["messages"]
    text = "\n".join(m["content"] for m in msg)
    n = max(1, len(text))
    return [
        math.log1p(n),
        math.log1p(len(msg[-1]["content"])),
        len(msg),
        t["turn"],
        len(re.findall(r"\d", text)) / n,
        len(re.findall(r"[+×*/=%−-]", text)) / n,
        len(re.findall(r"\d+\.\d+", text)) / n,
        text.count("\n") / n,
        len(
            re.findall(
                r"假设|如果|若|变化|同比|环比|占比|增长|ratio|change", text, re.I
            )
        )
        / n,
    ]


def features(t):
    return dict(
        id=t["id"],
        group=t["group"],
        task=t["task"],
        turn=t["turn"],
        split=t["split"],
        input_hash=digest(t["messages"]),
        vector=feature_vector(t),
    )


def sigmoid(x):
    return 1 / (1 + math.exp(-max(-35, min(35, x))))


def design(t, model):
    return (
        [1.0]
        + [
            max(-6, min(6, (x - u) / s))
            for x, u, s in zip(t["vector"], model["mean"], model["scale"], strict=True)
        ]
        + [float(t["task"] == k) for k in model["types"]]
    )


def fit(rows):
    train = [r for r in rows if r["split"] == "train"]
    check(train, "训练分区为空，请提供独立训练组")
    columns = list(zip(*(r["vector"] for r in train), strict=True))
    centers = [fmean(col) for col in columns]
    model = dict(
        version=1,
        types=sorted(set(r["task"] for r in train)),
        mean=centers,
        scale=[
            math.sqrt(fmean((x - u) ** 2 for x in col)) or 1
            for col, u in zip(columns, centers)
        ],
        models={},
        groups=sorted(set(digest(r["group"]) for r in train)),
        inputs=sorted(set(r["input_hash"] for r in train)),
    )
    check(len(model["types"]) <= 100, "任务类型过多，请合并为业务类别")
    check(
        len(train) * len(train[0]["labels"]) * (1 + len(model["types"])) <= 100000,
        "示例训练器适用于小数据，较大数据请导出训练文件",
    )
    xs = [design(t, model) for t in train]
    for key in train[0]["labels"]:
        pairs = [
            (x, t["labels"][key])
            for x, t in zip(xs, train)
            if t["labels"][key]["correct"] is not None
        ]
        check(pairs, "候选没有可用训练标签 " + key)
        y = sum(v["correct"] for _, v in pairs)
        w = [math.log((y + 1) / (len(pairs) - y + 1))] + [0.0] * (len(xs[0]) - 1)
        if 0 < y < len(pairs):
            for _ in range(100):
                grad = [0.0] * len(w)
                for x, item in pairs:
                    err = sigmoid(sum(a * b for a, b in zip(x, w))) - item["correct"]
                    for i, val in enumerate(x):
                        grad[i] += err * val
                w = [
                    v - 0.18 * (g / len(pairs) + (0.06 * v if i else 0))
                    for i, (v, g) in enumerate(zip(w, grad))
                ]
        cost = [v.get("cost_usd") for _, v in pairs]
        model["models"][key] = dict(
            weights=w, n=len(pairs), cost=fmean(cost) if None not in cost else None
        )
    return model


def predict(model, rows):
    check(rows, "预测输入为空")
    result = {}
    times = []
    for t in rows:
        start = time.perf_counter_ns()
        x = design(t, model)
        result[t["id"]] = {
            m: sigmoid(sum(a * b for a, b in zip(x, p["weights"], strict=True)))
            for m, p in model["models"].items()
        }
        times.append((time.perf_counter_ns() - start) / 1e6)
    return result, fmean(times)


def decision(scores, cost, tau):
    ok = [m for m in scores if scores[m] >= tau]
    if ok and all(cost.get(m) is not None for m in scores):
        return min(ok, key=lambda m: (cost[m], -scores[m], m))
    return min(scores, key=lambda m: (-scores[m], m))


def optional(values, reduce=fmean):
    return reduce(values) if values and None not in values else None


def evaluate(rows, predictions, part, tau=0.8, costs=None):
    check(part in ("test", "validation"), "仅在测试集或验证集上评估")
    check(type(tau) in (float, int) and 0 <= tau <= 1, "阈值应在 0–1 之间")
    selected = [r for r in rows if r["split"] == part]
    check(selected, "评估分区为空")
    names = list(selected[0]["labels"])
    matched = [
        r for r in selected if all(r["labels"][m]["correct"] is not None for m in names)
    ]
    check(matched, "该分区没有全部候选均有判分的题，仍可单独导出标签")
    ids = [r["id"] for r in matched]
    check(type(predictions) is dict and len(predictions) <= 20, "预测方案过多")
    costs = costs or {}
    check(isinstance(costs, dict) and set(costs) <= set(names), "候选预估成本不匹配")
    for v in costs.values():
        if v is not None:
            number(v, "预估成本")
    labels = [r["labels"] for r in matched]
    solved = [any(a["correct"] for a in y.values()) for y in labels]
    all_cost = all(a.get("cost_usd") is not None for y in labels for a in y.values())
    best = [
        min(
            (m for m in names if y[m]["correct"]),
            key=lambda m: (y[m].get("cost_usd", 0), m),
            default=None,
        )
        for y in labels
    ]

    def summarize(name, picks):
        chosen = [y[m] for y, m in zip(labels, picks)]
        hits = sum(a["correct"] for a in chosen)
        segments = {}
        for t, y in zip(matched, chosen):
            part_stats = segments.setdefault(t["task"], dict(n=0, hits=0))
            part_stats["n"] += 1
            part_stats["hits"] += int(y["correct"])
        optimal = sum(
            1
            for a, y, m in zip(chosen, labels, best)
            if m and a["correct"] and a.get("cost_usd") == y[m].get("cost_usd")
        )
        return dict(
            name=name,
            hits=hits,
            accuracy=hits / len(chosen),
            cost=optional([v.get("cost_usd") for v in chosen], sum),
            latency=optional([v.get("elapsed_ms") for v in chosen]),
            tokens=optional(
                [
                    (
                        v.get("input_tokens", 0) + v.get("output_tokens", 0)
                        if "input_tokens" in v and "output_tokens" in v
                        else None
                    )
                    for v in chosen
                ],
                sum,
            ),
            optimal=optimal / sum(solved) if all_cost and sum(solved) else None,
            allocation=dict(Counter(picks)),
            by_task=segments,
        )

    results = [summarize("全用 " + m, [m] * len(ids)) for m in names]
    results.append(
        dict(
            name="均匀随机期望",
            accuracy=fmean(t["accuracy"] for t in results),
            cost=optional([t["cost"] for t in results]),
            latency=optional([t["latency"] for t in results]),
        )
    )
    results.append(
        dict(name="Oracle 正确率上界", accuracy=fmean(solved), hits=sum(solved))
    )
    decisions = {}
    for name, pr in predictions.items():
        ident(name)
        check(isinstance(pr, dict) and set(ids) <= set(pr), "预测未覆盖共同样本")
        pairs = []
        picks = []
        times = []
        for i, y in zip(ids, labels):
            scores = pr[i]
            check(
                isinstance(scores, dict) and set(scores) == set(names),
                "每题需要全部候选的概率",
            )
            for m, p in scores.items():
                check(type(p) in (int, float) and 0 <= p <= 1, "预测概率须在 0–1 之间")
                pairs.append((p, y[m]["correct"]))
            start = time.perf_counter_ns()
            picks.append(decision(scores, costs, tau))
            times.append((time.perf_counter_ns() - start) / 1e6)
        row = summarize(name, picks)
        row["brier"] = fmean((p - y) ** 2 for p, y in pairs)
        row["ece"] = sum(
            abs(sum(p - y for p, y in pairs if min(int(p * 10), 9) == i))
            for i in range(10)
        ) / len(pairs)
        row["selector_ms"] = fmean(times)
        results.append(row)
        decisions[name] = dict(zip(ids, picks))
    return dict(
        part=part,
        tau=tau,
        n=len(ids),
        excluded=len(selected) - len(ids),
        all_wrong=len(solved) - sum(solved),
        all_correct=sum(all(v["correct"] for v in y.values()) for y in labels),
        only={
            m: sum(
                sum(a["correct"] for a in y.values()) == 1 and y[m]["correct"]
                for y in labels
            )
            for m in names
        },
        policy=(
            "达标后按预计费用选择"
            if all(costs.get(m) != None for m in names)
            else "选预测答对率最高的候选"
        ),
        results=results,
        decisions=decisions,
    )


def experiment(rows, part, tau=0.8, external=None, costs=None):
    model = fit(rows)
    target = [r for r in rows if r["split"] == part]
    check(target, "评估分区为空")
    check(
        not ({digest(t["group"]) for t in target} & set(model["groups"])),
        "训练与评估组重复",
    )
    check(
        not ({t["input_hash"] for t in target} & set(model["inputs"])),
        "训练与评估输入重复",
    )
    scores, ms = predict(model, target)
    predictions = dict(external or {})
    check("本地逻辑回归" not in predictions, "预测方案名称冲突")
    predictions["本地逻辑回归"] = scores
    report = evaluate(
        rows,
        predictions,
        part,
        tau,
        costs or {k: p["cost"] for k, p in model["models"].items()},
    )
    if all("perturbed" in r for r in target):
        altered, _ = predict(model, [dict(r, vector=r["perturbed"]) for r in target])
        chosen = report["decisions"]["本地逻辑回归"]
        estimated = costs or {k: p["cost"] for k, p in model["models"].items()}
        report["stable"] = fmean(
            decision(altered[i], estimated, tau) == m for i, m in chosen.items()
        )
    report.update(coverage=coverage(rows), inference_ms=ms)
    return model, scores, report

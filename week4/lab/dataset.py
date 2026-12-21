"""Gold-separated, group-safe task import and offline answer scoring."""

import hashlib
import json
import math
import re
import unicodedata
from collections import Counter
from decimal import Decimal, InvalidOperation

from week4.config import check

SPLITS = ("train", "validation", "test")
USAGE = ("input_tokens", "cache_tokens", "output_tokens", "cost_usd", "elapsed_ms")
STATUSES = {"ok", "timeout", "truncated", "error", "missing", "ungraded"}


def ident(x):
    check(
        type(x) is str and x.strip() and len(x) <= 256, "ID、任务类型或分组为空或过长"
    )
    return x


def number(v, label, integer=False):
    check(
        type(v) in ((int,) if integer else (float, int))
        and 0 <= v <= 1e15
        and math.isfinite(v),
        label + " 无效",
    )
    return v


def digest(value):
    return hashlib.sha256(
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
    ).hexdigest()


def split_for(group, seed):
    n = int(digest([seed, group])[:12], 16) % 100
    return "train" if n < 70 else "validation" if n < 85 else "test"


def normalize(x):
    return " ".join(unicodedata.normalize("NFKC", str(x)).casefold().split())


def numeric(value, unit):
    # A single number only. Ambiguous free text remains available for review.
    scales = {
        "": 1,
        "元": 1,
        "万元": 10000,
        "亿元": 100000000,
        "%": Decimal(".01"),
        "倍": 1,
        "bp": Decimal(".0001"),
        "bps": Decimal(".0001"),
        "美元": 1,
    }
    match = re.fullmatch(
        r"([+-]?(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?)\s*(亿元|万元|元|美元|倍|%|bps?)?",
        normalize(value),
    )
    if not match:
        return None
    suffix = match[2] or unit

    def dim(u):
        return (
            "CNY"
            if u in ("元", "万元", "亿元")
            else "ratio" if u in ("%", "bp", "bps") else u
        )

    if suffix not in scales or dim(suffix) != dim(unit):
        return None
    return Decimal(match[1].replace(",", "")) * scales[suffix] / scales[unit]


def score(answer, ref):
    check(isinstance(ref, dict), "参考答案格式错误")
    kind = ref.get("kind", "exact")
    if kind == "review":
        return None
    check(
        isinstance(ref.get("value"), (int, float, str)) and str(ref["value"]).strip(),
        "缺少标准答案",
    )
    if kind == "exact":
        alternatives = ref.get("aliases", [])
        check(isinstance(alternatives, list), "别名须为列表")
        return normalize(answer) in {
            normalize(v) for v in [ref["value"], *alternatives]
        }
    check(kind == "number", "评分方式须为 exact、number 或 review")
    unit = ref.get("unit", "")
    check(
        unit in ("", "元", "万元", "亿元", "%", "倍", "bp", "bps", "美元"),
        "不支持的参考单位",
    )
    expected = numeric(ref["value"], unit)
    check(expected is not None, "数字参考答案或单位无效")
    actual = numeric(answer, unit)
    if actual is None:
        return False
    atol = Decimal(str(number(ref.get("atol", 0), "绝对容差")))
    rtol = Decimal(str(number(ref.get("rtol", 0), "相对容差")))
    return abs(actual - expected) <= max(atol, rtol * abs(expected))


def queries(data, seed=301):
    """Only the allowlisted, currently visible fields can enter the predictor."""
    check(
        type(data) is dict
        and isinstance(data.get("tasks"), list)
        and 0 < len(data["tasks"]) <= 50000,
        "缺少 tasks 或超出 50000 轮",
    )
    groups = {}
    prompts = {}
    rows = {}
    for t in data["tasks"]:
        check(isinstance(t, dict), "任务格式错误")
        i = ident(t.get("id"))
        group = ident(t.get("group"))
        check(i not in rows, "任务 ID 重复")
        part = t.get("split") or split_for(group, seed)
        check(
            part in SPLITS and groups.setdefault(group, part) == part,
            "同组跨分区或分区名错误",
        )
        messages = t.get("messages")
        check(isinstance(messages, list) and messages, "缺少截至本轮的 messages")
        clean = []
        for m in messages:
            check(
                isinstance(m, dict)
                and m.get("role") in ("system", "user", "assistant")
                and isinstance(m.get("content"), str)
                and m["content"].strip(),
                "历史消息格式错误",
            )
            clean.append({"role": m["role"], "content": m["content"]})
        check(clean[-1]["role"] == "user", "输入必须止于当前用户问题")
        key = digest([(m["role"], normalize(m["content"])) for m in clean])
        check(prompts.setdefault(key, part) == part, "相同输入跨分区，需先合并分组")
        turn = t.get("turn", 1)
        check(type(turn) is int and 1 <= turn <= 10000, "轮次无效")
        rows[i] = dict(
            id=i,
            group=group,
            split=part,
            task=ident(t.get("task", "其他")),
            turn=turn,
            messages=clean,
        )
    return rows


def candidates(data):
    names = data.get("candidates")
    check(
        type(names) is list
        and 2 <= len(names) <= 32
        and len(set(ident(n) for n in names)) == len(names),
        "请提供 2–32 个唯一候选名",
    )
    return names


def build(data, seed=301):
    names = candidates(data)
    tasks = queries(data, seed)
    check(len(tasks) * len(names) <= 150000, "候选矩阵过大，请分批")
    refs = data.get("references", {})
    check(isinstance(refs, dict) and set(refs) <= set(tasks), "参考答案存在未知任务")
    observations = {}
    for item in data.get("observations", []):
        check(isinstance(item, dict), "作答记录格式错误")
        i = item.get("id")
        m = item.get("candidate")
        check(i in tasks and m in names, "未知任务或候选")
        check((i, m) not in observations, "同一任务与候选有多条结果，请分批评估")
        status = item.get("status", "ok")
        check(status in STATUSES, "不支持的作答状态")
        # Never turn a transport failure, absent response or truncation into a negative.
        label = None
        if status == "ok":
            if "correct" in item:
                check(
                    type(item["correct"]) is bool
                    and item.get("judge") in ("manual", "archived"),
                    "直接标签须为布尔值且指定人工或历史判分来源",
                )
                label = item["correct"]
            else:
                check(
                    isinstance(item.get("answer"), (str, int, float))
                    and str(item["answer"]).strip(),
                    "完整记录必须有答案或可靠标签",
                )
                label = score(item["answer"], refs[i]) if i in refs else None
                if label is None:
                    status = "ungraded"
        row = dict(status=status, correct=label)
        for f in USAGE:
            v = item.get(f)
            if v is not None:
                row[f] = number(v, f, f.endswith("tokens"))
        if "cache_tokens" in row and "input_tokens" in row:
            check(row["cache_tokens"] <= row["input_tokens"], "缓存命中不能大于总输入")
        for f in ("answer", "version", "judge", "failure"):
            if f in item:
                row[f] = item[f]
        observations[i, m] = row
    return [
        dict(
            t,
            labels={
                m: observations.get((i, m), dict(status="missing", correct=None))
                for m in names
            },
        )
        for i, t in tasks.items()
    ]


def coverage(rows):
    state = Counter(v["status"] for r in rows for v in r["labels"].values())
    return dict(
        tasks=len(rows),
        groups=len(set(r["group"] for r in rows)),
        splits=dict(Counter(r["split"] for r in rows)),
        statuses=dict(state),
        complete=sum(
            all(x["correct"] is not None for x in r["labels"].values()) for r in rows
        ),
    )

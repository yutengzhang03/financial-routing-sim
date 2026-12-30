"""Run-scoped controls. All stock speeds are hypotheses, not hardware measurements."""

from dataclasses import dataclass, replace
from math import isfinite

from week1.batch.service import state_bytes
from week2.baseline.day4 import PREFIX_SLOT
from week2.batching import PROFILES, DEFAULT_CAPS, decode_time
from week2.lengths import max_context
from week2.predict.solver import ACTIONS
from week2.switch.policy import Config
from week3.router import full_menu
from .devices import GPUS, catalogue

MODELS = "HML"
METHODS = {
    "cluster": "集群边际延迟",
    "expected": "期望完成",
    "wait": "期望排队",
    "queue": "最短队列",
    "load": "最低负载率",
    "random": "随机可行模型",
    "all10": "完全随机",
    "rule": "固定规则",
    "strong": "固定大模型",
}
NAMES = [a.name for a in ACTIONS]
GIB = 2**30


@dataclass(frozen=True)
class Deployment(Config):
    sizes: tuple = (4, 1, 1)
    replicas: tuple = ()

    @property
    def layout(self):
        if self.replicas:
            return dict(zip(MODELS, self.replicas))
        return {m: c // k for m, c, k in zip(MODELS, self.cards, self.sizes)}


def defaults():
    pools = {}
    for i, m in enumerate(MODELS):
        p = PROFILES[m]
        pools[m] = dict(
            cards=[36, 10, 2][i],
            size=p["gpus"],
            limit=DEFAULT_CAPS[i],
            prefill=p["prefill_tokens_per_second"],
            decode=1 / decode_time(m, 1, 2048),
            kv=p["kv_budget_bytes"] / GIB,
            source="W3 假设",
            curve=[],
        )
    return dict(
        gpu="H100 SXM",
        memory=80,
        total=48,
        extra=[],
        idle=0,
        pools=pools,
        router="luna" if "luna" in full_menu() else "simulated",
        method="cluster",
        target=95,
        alpha=1,
        dynamic=True,
        calibrate=False,
        enabled=NAMES.copy(),
        historical=False,
        seed=301,
        source="ConvFinQA",
        mix=[39, 33, 28],
        flow="segments",
        rate=13.33,
        people=2400,
        pace="normal",
        parallel=300,
        steps=[
            dict(seconds=18, rate=15.75),
            dict(seconds=14, rate=5),
            dict(seconds=28, rate=13.33),
        ],
        duration=60,
        warmup=60,
        prompt=0,
        visible=0,
        thinking=100,
        retry=3,
        cache=True,
        ttl=30,
        batch=2048,
        custom={},
        inputBands=[],
        answerBands=[],
    )


def metadata():
    return dict(
        actions=NAMES,
        defaults=defaults(),
        devices=GPUS,
        deviceProfiles=catalogue(defaults()["pools"]),
        routers=full_menu(),
        methods=METHODS,
        models={
            m: dict(
                name=p["name"],
                precision=["FP4 / FP8", "FP8", "BF16"][i],
                levels=[a.name for a in ACTIONS if a.model == m],
                reference=[
                    [b, round(b / decode_time(m, b, 2048), 2)]
                    for b in (1, 4, 8, 16, 24, 32, 48, 64, 96, 128)
                ],
            )
            for i, (m, p) in enumerate((k, PROFILES[k]) for k in MODELS)
        },
    )


def check(test, msg):
    if not test:
        raise ValueError(msg)


def num(v, lo, hi, label, integer=True):
    check(
        (type(v) is int or (not integer and type(v) is float))
        and lo <= v <= hi
        and isfinite(v),
        f"{label}须为 {lo} 至 {hi} 的" + ("整数" if integer else "数值"),
    )
    return v


def groups(c):
    """First device group uses the original schema so archived plans still load."""
    return [c, *c.get("extra", [])]


def replica_map(c):
    return {
        m: [
            i
            for i, g in enumerate(groups(c))
            for _ in range(g["pools"][m]["cards"] // g["pools"][m]["size"])
        ]
        for m in MODELS
    }


def validate(c):
    check(
        isinstance(c, dict) and (set(c) | {"extra", "idle"}) == set(defaults()),
        "配置字段不完整或版本不符",
    )
    check(
        isinstance(c.get("extra", []), list) and len(c.get("extra", [])) <= 7,
        "最多 8 组 GPU",
    )

    for k, lo, hi, n in [
        ("memory", 8, 512, "显存"),
        ("total", 1, 256, "总卡数"),
        ("seed", 1, 999999, "种子"),
        ("target", 0, 100, "答对率门槛"),
        ("parallel", 1, 2400, "固定并发"),
        ("people", 60, 5600, "活跃人数"),
        ("duration", 10, 300, "提交时长"),
        ("warmup", 0, 300, "预热"),
        ("prompt", 0, 16384, "输入长度"),
        ("visible", 0, 2048, "回答长度"),
        ("thinking", 0, 250, "思考预算"),
        ("retry", 0, 10, "重答率"),
        ("ttl", 1, 600, "缓存有效期"),
        ("batch", 128, 16384, "每步 Token 预算"),
    ]:
        num(c[k], lo, hi, n)
    num(c["alpha"], 0, 2, "α", False)
    num(c["rate"], 0.1, 40, "每秒任务量", False)
    for k in ["cache", "dynamic", "calibrate", "historical"]:
        check(type(c[k]) is bool, "开关参数无效")
    for k, opts in [
        ("router", (*full_menu(), "simulated", "custom")),
        ("method", METHODS),
        ("source", ("ConvFinQA", "synthetic")),
        ("flow", ("steady", "segments", "people", "fixed")),
        ("pace", ("normal", "fast", "careful")),
        ("gpu", GPUS),
    ]:
        check(isinstance(c[k], str) and c[k] in opts, "无效选项 " + k)
    check(
        isinstance(c["mix"], list)
        and len(c["mix"]) == 3
        and sum(num(i, 0, 100, "难度比例") for i in c["mix"]) == 100,
        "三档难度占比须合计 100%",
    )
    check(
        isinstance(c["steps"], list) and 1 <= len(c["steps"]) <= 8, "请设置 1–8 段流量"
    )
    for s in c["steps"]:
        check(isinstance(s, dict) and set(s) == {"seconds", "rate"}, "流量段无效")
        num(s["seconds"], 1, 300, "阶段时长")
        num(s["rate"], 0.1, 40, "阶段每秒任务量", False)
    check(sum(s["seconds"] for s in c["steps"]) <= 300, "各阶段总时长不能超过 300 秒")
    check(
        c["source"] != "synthetic"
        or (c["router"] == "simulated" and c["flow"] != "people"),
        "模拟对话须使用模拟预测，用户交互仅支持 ConvFinQA",
    )
    check(
        c["flow"] != "people" or c["router"] in full_menu() or c["router"] == "custom",
        "用户交互需要真实或导入的预测",
    )
    check(
        not c["calibrate"] or c["router"] in full_menu(), "仅八款已有路由器支持独立校准"
    )
    check(isinstance(c["custom"], dict), "自定义预测格式错误")
    if c["router"] == "custom" or c["custom"]:
        from week2.switch.policy import BANK

        check(set(c["custom"]) == set(BANK), "导入的预测需覆盖 ConvFinQA 的 120 段对话")
        for k, rows in c["custom"].items():
            check(
                isinstance(rows, list) and len(rows) == len(BANK[k]),
                "预测轮数不匹配 " + k,
            )
            for scores in rows:
                check(
                    isinstance(scores, list) and len(scores) == 10,
                    "每轮必须提供十档答对率",
                )
                for v in scores:
                    num(v, 0, 1, "答对率", False)
    check(
        isinstance(c["enabled"], list) and all(n in NAMES for n in c["enabled"]),
        "可用档位无效",
    )
    check(
        isinstance(c["pools"], dict) and set(c["pools"]) == set(MODELS),
        "需要大、中、小三个模型池",
    )
    for bands, key, maximum in [
        ("inputBands", "prompt", 16384),
        ("answerBands", "visible", 2048),
    ]:
        rows = c[bands]
        check(type(rows) is list and len(rows) <= 8, "长度分布最多 8 档")
        check(not rows or not c[key], "固定长度与概率分布只能启用一项")
        for row in rows:
            check(
                type(row) is list and len(row) == 3,
                "长度分布每档填写 [下限, 上限, 概率百分比]",
            )
            num(row[0], 1, maximum, "Token 下限")
            num(row[1], row[0], maximum, "Token 上限")
            num(row[2], 1, 100, "长度概率")
        check(not rows or sum(r[2] for r in rows) == 100, "长度分布的概率须合计 100%")
    for i, g in enumerate(groups(c)):
        if i:
            check(
                isinstance(g, dict)
                and set(g) == {"gpu", "memory", "total", "pools", "idle"},
                "附加卡组字段不完整",
            )
        try:
            validate_group(g, c["enabled"], c["batch"])
        except ValueError as e:
            raise ValueError(f"第 {i+1} 组 · {e}") from e
    check(sum(g["total"] for g in groups(c)) <= 256, "集群总卡数不能超过 256 张")
    cfg = deployment(c)
    check(sum(cfg.cards) > 0, "请至少部署一个副本")
    if c["method"] == "strong":
        check(
            "H/max" in c["enabled"] and cfg.cards[0],
            "固定大模型需要启用 H/max 并为大池配卡",
        )
    for i, g in enumerate(groups(c)):
        for m, d in capacity(cfg, c, i).items():
            if not g["pools"][m]["cards"]:
                continue
            label = f"{g['gpu']} · 第 {i+1} 组 {m} 池"
            check(
                d["need"] <= d["memory"],
                f"{label} 每卡约需 {d['need']:.1f} GiB，超过可用显存 {d['memory']:.1f} GiB",
            )
            check(
                d["maxBatch"] >= g["pools"][m]["limit"],
                f"{label} KV 预算最多支持 {d['maxBatch']} 并发，请降低并发或增加 KV 预算",
            )
    return cfg


def validate_group(c, enabled, batch):
    check(isinstance(c["gpu"], str) and c["gpu"] in GPUS, "卡型无效")
    num(c["total"], 1, 256, "卡组数量")
    num(c["memory"], 8, 512, "单卡显存")
    gpu = c["gpu"]
    check(
        gpu == "自定义" or c["memory"] == GPUS[gpu],
        f"{gpu} 单卡显存固定为 {GPUS[gpu]} GB，其他容量请选择对应规格或自定义",
    )
    check(
        isinstance(c["pools"], dict) and set(c["pools"]) == set(MODELS),
        "需要大、中、小三个模型池",
    )
    total = num(c.get("idle", 0), 0, 256, "空闲卡数")
    for m, p in c["pools"].items():
        check(
            isinstance(p, dict) and set(p) == set(defaults()["pools"][m]),
            m + " 池配置不完整",
        )
        n = num(p["cards"], 0, 256, m + " 池卡数")
        total += n
        size = num(p["size"], 1, 16, m + " 每副本卡数")
        check(n % size == 0, f"{m} 池卡数必须是 {size} 的整数倍")
        num(p["limit"], 1, min(256, batch), m + " 并发上限")
        num(p["prefill"], 1, 1e7, m + " Prefill", False)
        num(p["decode"], 0.1, 10000, m + " Decode", False)
        num(p["kv"], 0.1, 512, m + " KV", False)
        check(
            type(p["source"]) is str
            and 0 < len(p["source"].strip()) <= 100
            and isinstance(p["curve"], list)
            and len(p["curve"]) <= 64,
            "请填写性能来源，曲线不超过 64 点",
        )
        last = 0
        for pair in p["curve"]:
            check(
                isinstance(pair, list) and len(pair) == 2,
                "曲线每行为 [批量, 副本总 Token/s]",
            )
            last = num(pair[0], last + 1, 512, "批量（严格递增）")
            num(pair[1], 0.1, 1e7, "副本吞吐", False)
        check(
            not p["curve"] or (p["curve"][0][0] == 1 and last >= p["limit"]),
            "曲线须从批量 1 覆盖到并发上限",
        )
        check(
            not n or any(x.startswith(m + "/") for x in enabled),
            m + " 池没有启用的思考档位，请启用或将配卡调为零",
        )
    check(total == c["total"], f"已分配 {total} 张，集群共 {c['total']} 张，请核对配卡")


def deployment(c):
    devices = groups(c)
    mapping = replica_map(c)
    pools = [devices[mapping[m][0] if mapping[m] else 0]["pools"][m] for m in MODELS]
    duration = (
        sum(s["seconds"] for s in c["steps"])
        if c["flow"] == "segments"
        else c["duration"]
    )
    return Deployment(
        cards=tuple(sum(g["pools"][m]["cards"] for g in devices) for m in MODELS),
        replicas=tuple(len(mapping[m]) for m in MODELS),
        sizes=tuple(p["size"] for p in pools),
        concurrency=tuple(p["limit"] for p in pools),
        batch=c["batch"],
        horizon=duration + c["warmup"],
        prompt=c["prompt"] or None,
        visible=c["visible"] or None,
        styles=True,
        cache=c["cache"],
        synthetic=c["source"] == "synthetic",
        extended=c["source"] == "synthetic",
        regenerate=c["retry"] / 100,
        local=True,
        revised=True,
        tuned=True,
        refined=True,
        optimized=True,
    )


def capacity(cfg, c, index=0):
    from week2.lengths import MAX_THINKING

    envelope = replace(
        cfg,
        prompt=max((r[1] for r in c["inputBands"]), default=cfg.prompt),
        visible=max((r[1] for r in c["answerBands"]), default=cfg.visible),
    )
    size = max_context(envelope) + round(MAX_THINKING * (c["thinking"] / 100 - 1))
    c = groups(c)[index]
    budget = c["memory"] * 1e9 / GIB
    result = {}
    for i, m in enumerate(MODELS):
        base = PROFILES[m]
        # Resident weights and runtime reserves, including W2's host offload for M.
        weights = (
            base.get("weight_bytes_per_rank", 8_000_000_000)
            * base["gpus"]
            / c["pools"][m]["size"]
        )
        need = (
            weights
            + base.get("runtime_bytes_per_rank", 8 * GIB)
            + c["pools"][m]["kv"] * GIB
        )
        slots = int(
            (c["pools"][m]["kv"] * GIB - (PREFIX_SLOT if cfg.cache else 0))
            // state_bytes(base, size, 16)
        )
        result[m] = dict(need=need / GIB, memory=budget, maxBatch=slots, context=size)
    return result

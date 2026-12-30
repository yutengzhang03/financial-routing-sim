"""Batch-controlled forward-pass timing, service metrics and W4 profile export."""

import inspect
from pathlib import Path
from statistics import median, fmean
from time import perf_counter
from datetime import datetime, timezone
from week2.batching import PROFILES, decode_time
from week4.simulation.config import metadata, defaults, validate, num, check
from week4.simulation.engine import adjusted_decode


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def config(plan):
    check(
        isinstance(plan, dict) and plan.get("pool") in ("H", "M", "L"),
        "需要模型池 H/M/L",
    )
    for k in ("gpu", "model", "version", "precision", "engine", "parallel"):
        check(isinstance(plan.get(k), str) and plan[k].strip(), "缺少部署字段 " + k)
    for k, lo, hi in [
        ("memory", 8, 512),
        ("size", 1, 16),
        ("tokens", 2, 4096),
        ("warmup", 1, 20),
        ("repeats", 3, 100),
    ]:
        num(plan.get(k), lo, hi, k)
    for key, cap in [("contexts", 32768), ("batches", 256)]:
        values = plan.get(key)
        check(type(values) is list and 1 <= len(values) <= 24, "请提供测试矩阵")
        for v in values:
            num(v, 1, cap, key)
        check(sorted(set(values)) == values, "测点应唯一且递增")
    check(plan.get("prefix_cache") is False, "校准矩阵需要关闭前缀缓存")
    return plan


def base_profile():
    c = defaults()
    return dict(
        gpu=c["gpu"],
        memory=c["memory"],
        referenceContext=2048,
        models={
            m: [v["name"], v["precision"]] for m, v in metadata()["models"].items()
        },
        pools=c["pools"],
    )


def batches(plan):
    for ctx in plan["contexts"]:
        for b in plan["batches"]:
            for j in range(-plan["warmup"], plan["repeats"]):
                yield dict(context=ctx, batch=b, repeat=j, output=plan["tokens"])


def simulated(plan):
    """An explicitly synthetic timing fixture for the import path, not measurements."""
    rows = []
    m = plan["pool"]
    for x in batches(plan):
        b, n = x["batch"], x["context"]
        prefill = 1000 * n * b / PROFILES[m]["prefill_tokens_per_second"]
        dec = 1000 * decode_time(m, b, n) * (plan["tokens"] - 1)
        rows.append(
            dict(
                x,
                status="ok",
                prefill_ms=prefill,
                decode_ms=dec,
                ttft_ms=prefill,
                peak_bytes=None,
                kv_bytes=None,
            )
        )
    return dict(kind="simulation", created=stamp(), plan=plan, rows=rows)


def native(plan, checkpoint, device):
    """Time a local Transformers checkpoint. No network, remote code or RPC."""
    import torch, transformers
    from transformers import AutoModelForCausalLM

    path = Path(checkpoint).resolve(strict=True)
    check(path.is_dir(), "需要本地模型目录")
    check(
        plan["size"] == 1 and plan["parallel"] == "TP1",
        "原生计时只支持单卡 TP1。多卡请用服务压测或导入引擎计时。",
    )
    check(plan["engine"] == "transformers", "原生计时的 engine 应为 transformers")
    check(plan["precision"] in ("BF16", "FP16", "FP32"), "原生计时仅支持未量化权重")
    cuda = device == "cuda"
    if cuda:
        check(torch.cuda.is_available(), "未检测到可用的 CUDA 设备")
        prop = torch.cuda.get_device_properties(0)
        check(
            plan["gpu"].split()[0].lower() in prop.name.lower(), "设备名称与计划不匹配"
        )
        check(
            abs(prop.total_memory / 1e9 - plan["memory"]) / plan["memory"] < 0.12,
            "设备显存规格不匹配",
        )
        sync = torch.cuda.synchronize
    else:
        check(device == "cpu" and plan["gpu"] == "CPU", "CPU 冒烟测试需显式填写 CPU")
        sync = lambda: None
        torch.set_num_threads(1)
    dtype = {"BF16": torch.bfloat16, "FP16": torch.float16, "FP32": torch.float32}[
        plan["precision"]
    ]
    model = (
        AutoModelForCausalLM.from_pretrained(
            str(path),
            local_files_only=True,
            trust_remote_code=False,
            use_safetensors=True,
            dtype=dtype,
        )
        .to(device)
        .eval()
    )
    check(not getattr(model, "is_quantized", False), "量化权重须导入引擎计时")
    vocab = model.get_input_embeddings().num_embeddings
    kwargs = (
        {"logits_to_keep": 1}
        if "logits_to_keep" in inspect.signature(model.forward).parameters
        else {}
    )
    output = dict(
        kind="native" if cuda else "cpu-smoke",
        created=stamp(),
        plan=plan,
        runtime=dict(
            torch=str(torch.__version__),
            transformers=transformers.__version__,
            cuda=torch.version.cuda,
            device=prop.name if cuda else "cpu",
            memory_bytes=prop.total_memory if cuda else None,
            loaded_bytes=torch.cuda.memory_allocated() if cuda else None,
        ),
        rows=[],
    )

    def measure(x):
        b, n = x["batch"], x["context"]
        # Equal prompt lengths, no padding, exactly N generated tokens, including the first.
        inputs = torch.randint(0, min(vocab, 4096), (b, n), device=device)
        sync()
        if cuda:
            torch.cuda.reset_peak_memory_stats()
        start = perf_counter()
        result = model(input_ids=inputs, use_cache=True, **kwargs)
        token = result.logits[:, -1, :].argmax(dim=-1, keepdim=True)
        kv = result.past_key_values
        check(kv is not None, "模型没有返回 KV")
        del result
        sync()
        first = perf_counter()
        for _ in range(x["output"] - 1):
            result = model(
                input_ids=token, past_key_values=kv, use_cache=True, **kwargs
            )
            token = result.logits[:, -1, :].argmax(dim=-1, keepdim=True)
            kv = result.past_key_values
            del result
        sync()
        end = perf_counter()
        # The live allocation delta may include buffers. It is not a KV capacity.
        return dict(
            x,
            status="ok",
            prefill_ms=1000 * (first - start),
            ttft_ms=1000 * (first - start),
            decode_ms=1000 * (end - first),
            peak_bytes=torch.cuda.max_memory_allocated() if cuda else None,
            live_delta_bytes=(
                (torch.cuda.memory_allocated() - output["runtime"]["loaded_bytes"])
                if cuda
                else None
            ),
            kv_bytes=None,
        )

    torch.manual_seed(301)
    skip = set()
    with torch.inference_mode():
        for x in batches(plan):
            group = x["context"], x["batch"]
            if group in skip:
                output["rows"].append(dict(x, status="skipped_oom"))
                continue
            try:
                output["rows"].append(measure(x))
            except torch.cuda.OutOfMemoryError:
                output["rows"].append(dict(x, status="oom"))
                skip.add(group)
                torch.cuda.empty_cache()
    return output


def summary(raw):
    cfg = config(raw["plan"])
    check(
        raw.get("kind") in ("engine", "native", "simulation", "cpu-smoke", "service"),
        "不支持的计时来源",
    )
    check(raw.get("created") and type(raw["rows"]) is list, "需要时间和原始数据")
    service = raw["kind"] == "service"
    pairs = {(n, b): [] for n in cfg["contexts"] for b in cfg["batches"]}
    seen = set()
    failed = set()
    for row in raw["rows"]:
        b, n, j = row["batch"], row["context"], row["repeat"]
        check(
            (n, b) in pairs
            and type(j) is int
            and -cfg["warmup"] <= j < cfg["repeats"]
            and (b, n, j) not in seen
            and row["output"] == cfg["tokens"],
            "重复测点或计划不匹配",
        )
        seen.add((b, n, j))
        if row.get("status") != "ok":
            failed.add((n, b))
            continue
        if not service:
            check(
                row.get("actual_batch", b) == b and not row.get("cache_tokens"),
                "实际批量或缓存状态不一致",
            )
        if j < 0:
            continue
        for k in (
            ["ttft_ms", "tpot_ms", "e2e_ms", "output_tps"]
            if service
            else ["prefill_ms", "decode_ms", "ttft_ms"]
        ):
            num(row.get(k), 1e-9, 1e12, k, False)
        pairs[n, b].append(row)
    data = []
    for (n, b), xs in pairs.items():
        row = dict(
            context=n,
            batch=b,
            ok=len(xs),
            valid=(n, b) not in failed
            and len(xs) == cfg["repeats"]
            and all((b, n, i) in seen for i in range(-cfg["warmup"], 0)),
        )
        if xs:

            def med(k):
                vals = [x.get(k) for x in xs]
                return median(vals) if None not in vals else None

            row.update(
                ttft_ms=med("ttft_ms"),
                peak_bytes=med("peak_bytes"),
                kv_bytes=med("kv_bytes"),
            )
            if service:
                row.update(
                    e2e_ms=med("e2e_ms"),
                    step_ms=med("tpot_ms"),
                    output_tps=med("output_tps"),
                )
            else:
                step = med("decode_ms") / (cfg["tokens"] - 1)
                row.update(
                    step_ms=step,
                    prefill_tps=1000 * b * n / med("prefill_ms"),
                    sequence_tps=1000 / step,
                    decode_tps=1000 * b / step,
                    e2e_ms=median(x["ttft_ms"] + x["decode_ms"] for x in xs),
                )
        data.append(row)
    return dict(
        kind=raw["kind"],
        plan=cfg,
        created=raw["created"],
        points=data,
        runtime=raw.get("runtime", {}),
    )


def convert(raw, base=None):
    """Only promote complete, closed, engine-timed batches to a W4 curve."""
    from copy import deepcopy

    table = summary(raw)
    p = raw["plan"]
    m = p["pool"]
    check(
        raw["kind"] in ("native", "engine", "simulation"),
        "客户端或 CPU 数据不能写入 GPU 曲线",
    )
    profile = deepcopy(base or base_profile())
    match_profile(p, profile)
    row = profile["pools"][m]
    points = [x for x in table["points"] if x["context"] == 2048]
    check(
        points
        and all(x["valid"] for x in points)
        and points[0]["batch"] == 1
        and points[-1]["batch"] >= row["limit"],
        "2048 上下文需覆盖批量 1 至并发上限，且预热、重复均成功",
    )
    # Reference prefill is measured on batch one. Other widths are validation points.
    source = {
        "simulation": "仿真示例 · 未实测",
        "native": "本地 CUDA 前向计时",
        "engine": "导入引擎计时",
    }[raw["kind"]]
    row.update(
        prefill=points[0]["prefill_tps"],
        decode=points[0]["sequence_tps"],
        curve=[[x["batch"], x["decode_tps"]] for x in points],
        source=f"{source} · {p['engine']} · {p['version']} · {p['parallel']}",
    )
    check(all(k in profile["pools"] for k in "HML"), "硬件模板缺少模型池")
    trial = defaults()
    trial.update(
        gpu=profile["gpu"],
        memory=profile["memory"],
        pools=profile["pools"],
        total=sum(q["cards"] for q in profile["pools"].values()),
    )
    validate(trial)
    estimate = adjusted_decode(m, row)
    for x in table["points"]:
        if x["valid"] and x["context"] != 2048 and x["batch"] <= row["limit"]:
            x["estimate_ms"] = 1000 * (
                x["context"] * x["batch"] / row["prefill"]
                + (p["tokens"] - 1) * estimate(x["batch"], x["context"])
            )
            x["ape"] = abs(x["estimate_ms"] / x["e2e_ms"] - 1)
    holdout = [x["ape"] for x in table["points"] if "ape" in x]
    table["other_context_mape"] = fmean(holdout) if holdout else None
    return profile, table


def match_profile(plan, profile):
    m = plan["pool"]
    check(
        profile["models"] == base_profile()["models"]
        and profile["referenceContext"] == 2048,
        "模型或参考上下文不一致",
    )
    check(
        plan["gpu"] == profile["gpu"]
        and plan["memory"] == profile["memory"]
        and plan["size"] == profile["pools"][m]["size"],
        "GPU、显存或并行卡数不一致",
    )
    check(
        plan["model"] == PROFILES[m]["model_id"]
        and plan["precision"] == profile["models"][m][1],
        "模型或精度不一致",
    )


def validate_mixed(raw, profile):
    """Replay the same submission offsets and lengths on one independent W4 replica."""
    from copy import deepcopy
    from week2.switch.engine import Clock
    from week2.switch.policy import Call
    from week4.simulation.engine import environment

    check(raw["kind"] == "mixed", "仅接受混合客户端记录")
    p = config(raw["plan"])
    m = p["pool"]
    match_profile(p, profile)
    c = defaults()
    c.update(
        total=p["size"],
        gpu=p["gpu"],
        memory=p["memory"],
        pools=deepcopy(profile["pools"]),
        cache=False,
        prompt=max(p["contexts"]),
        visible=p["tokens"],
        thinking=0,
    )
    for k, pool in c["pools"].items():
        pool["cards"] = p["size"] if m == k else 0
    cfg = validate(c)
    check(
        len(raw["rows"]) == p["repeats"] + p["warmup"]
        and sorted(r["repeat"] for r in raw["rows"])
        == list(range(-p["warmup"], p["repeats"])),
        "混合压测缺少重复",
    )
    data = []
    with environment(c):
        for group in raw["rows"]:
            rows = group["requests"]
            check(
                len(rows) == max(p["batches"])
                and all(x["status"] == "ok" for x in rows),
                "混合压测不完整，拒绝只计入成功请求",
            )
            check(len({x["context"] for x in rows}) >= 2, "缺少不同的上下文长度")
            if group["repeat"] < 0:
                continue
            clock = Clock(cfg, 64, True)
            origin = min(x["begin"] for x in rows)
            for i, x in enumerate(rows):
                check(
                    x["context"] in p["contexts"] and not x.get("cache_tokens"),
                    "混合流量长度或缓存不匹配",
                )
                num(x["output"], 2, p["tokens"], "输出长度")
                call = Call(
                    i,
                    0,
                    m,
                    False,
                    False,
                    True,
                    False,
                    x["context"],
                    x["output"],
                    0,
                    0,
                    False,
                    0.0,
                )
                clock.push(x["begin"] - origin, None, call)
            clock.run([])
            for call in clock.released:
                r = rows[call.task]
                data.append(
                    dict(
                        repeat=group["repeat"],
                        context=call.prompt,
                        output=call.output,
                        observed_ms=num(
                            r["e2e_ms"], 0.000001, 1e9, "端到端耗时", False
                        ),
                        observed_ttft_ms=num(
                            r["ttft_ms"], 0.000001, 1e9, "首 Token 耗时", False
                        ),
                        estimate_ms=(call.end - call.arrival) * 1000,
                        estimate_ttft_ms=(call.first - call.arrival) * 1000,
                    )
                )
    result = dict(n=len(data), rows=data, source=profile["pools"][m]["source"], plan=p)
    for key, field in [("ttft", "ttft_ms"), ("e2e", "ms")]:
        err = [
            (v["estimate_" + field] - v["observed_" + field], v["observed_" + field])
            for v in data
        ]
        result[key] = dict(
            mape=fmean(abs(d) / v for d, v in err),
            mae_ms=fmean(abs(d) for d, _ in err),
            bias_ms=fmean(d for d, _ in err),
        )
    return result


def plans(profile):
    """Generate a deployment matrix for the selected card type. No measurement."""
    trial = defaults()
    trial.update(
        gpu=profile["gpu"],
        memory=profile["memory"],
        pools=profile["pools"],
        total=sum(q["cards"] for q in profile["pools"].values()),
    )
    validate(trial)
    out = {}
    for m, spec in profile["pools"].items():
        if not spec["cards"]:
            continue
        plan = dict(
            pool=m,
            gpu=profile["gpu"],
            memory=profile["memory"],
            size=spec["size"],
            parallel="TP" + str(spec["size"]),
            model=PROFILES[m]["model_id"],
            version="填写实际版本",
            precision=profile["models"][m][1],
            engine="local-service",
            contexts=[512, 2048, 4096],
            batches=sorted({1, min(8, spec["limit"]), spec["limit"]}),
            warmup=1,
            repeats=3,
            tokens=64,
            prefix_cache=False,
        )
        match_profile(plan, profile)
        out[m] = config(plan)
    return out

"""W3 router selection, scheduling variants and interactive replay payloads."""

import gzip
import json
from functools import lru_cache

from week2.switch.conversation import parameters, metadata, RELIABILITY
from week2.switch.pressure import load_mode, replay_data
from week2.switch.mix import DEFAULT_MIX
from week2.switch.hardware import allocation
from week2.switch.distribution import distribution, answer_means
from week2.switch.verification import RATE_FIELDS, replay_settings
from week2.switch.policy import Config, POLICIES, SETTINGS
from week2.switch.web import generate as constant_rule
from week2.switch.engine import simulate as simulate_rule
from .traffic import dialogue_stream, offline_time, stages
from week2.predict.engine import Options, simulate
from week2.predict.solver import ACTIONS
from week3.alpha.policy import DYNAMIC
from .live import dynamic_run

SEED = 101
TARGETS = tuple(range(90, 100))


def rules(params):
    if not isinstance(params, dict) or "wave" not in params:
        return constant_rule(params)
    if params["wave"] is False:
        return constant_rule({k: v for k, v in params.items() if k != "wave"})
    if any(
        k in params
        for k in (
            "target",
            "router",
            "pace",
            "variant",
            "alpha",
            "alpha_mode",
            "historical",
        )
    ):
        raise ValueError("规则路由不使用预测参数")
    return generate(params, rule=True)


def generate(params, *, rule=False):
    required = {
        "users",
        "policy",
        "cards",
        "input",
        "visible",
        "horizon",
        "gap",
        "cache",
    }
    if not rule:
        required.add("target")
    if (
        not isinstance(params, dict)
        or set(params).difference(
            RATE_FIELDS,
            {
                "mix",
                "fixed",
                "seed",
                "synthetic",
                "warmup",
                "optimized",
                "router",
                "historical",
                "alpha_mode",
                "alpha",
                "variant",
                "pace",
                "wave",
            },
        )
        != required
    ):
        raise ValueError("仿真参数不完整")
    wave = params.get("wave", False)
    if type(wave) is not bool or (wave and load_mode(params)):
        raise ValueError("分时流量仅支持持续请求和用户交互")
    synthetic, seed, mix = parameters(params)
    allocation(params["cards"])
    if rule:
        if (
            params["policy"] not in POLICIES
            or params["gap"] not in (0.5, 1, 1.25)
            or type(params["cache"]) is not bool
        ):
            raise ValueError("请检查路由规则和能力差距")
    elif (
        params["policy"] not in ("predict", "ideal")
        or type(params["cache"]) is not bool
        or params["gap"] != 1
    ):
        raise ValueError("预测实验使用基准能力矩阵")
    from week3.lab.people import PACES
    from week3.lab.paired import MODES as VARIANTS
    from week3.study import MEASURED

    variant = params.get("variant", "original")
    # Archived experiments can still call the old interface. The UI sends
    # only the new controls and uses the same forecasts as the alpha study.
    mode = params.get("alpha_mode", "fixed")
    if mode not in ("fixed", *DYNAMIC) or (
        "variant" in params and ("alpha_mode" in params or "alpha" in params)
    ):
        raise ValueError("请选择一种权重策略")
    if mode != "fixed" and "alpha" in params:
        raise ValueError("动态权重由调度器计算")
    if ("alpha_mode" in params or "alpha" in params) and params["policy"] != "predict":
        raise ValueError("仅期望耗时路由支持权重设置")
    pace = params.get("pace")
    if not isinstance(variant, str) or variant not in VARIANTS:
        raise ValueError("未知的调度方式")
    if pace is not None and (
        not isinstance(pace, str) or pace not in PACES or load_mode(params) or synthetic
    ):
        raise ValueError("用户回放只支持原题和真实预测")
    if (pace or variant != "original") and (
        params.get("router") not in MEASURED or params["policy"] != "predict"
    ):
        raise ValueError("请使用完整回放模型")
    for k, lo, hi in (
        ("users", 60, 5600 if pace else 2400),
        ("input", 256, 8192),
        ("visible", 1, 1024),
    ):
        v = params[k]
        if k != "users" and v is None:
            continue
        if type(v) is not int or not lo <= v <= hi:
            raise ValueError("参数超出支持范围")
    if (not rule and params["target"] not in TARGETS) or params["horizon"] not in (
        (120, 180, 240, 600) if wave else (90, 120, 180, 600)
    ):
        raise ValueError("请选择可用的质量门槛和时长")
    warmup, profile = replay_settings(params)
    cfg = Config(
        **profile,
        synthetic=synthetic,
        extended=synthetic,
        styles=True,
        revised=True,
        cards=tuple(params["cards"]),
        horizon=params["horizon"] + warmup,
        cache=params["cache"],
        prompt=params["input"],
        visible=params["visible"],
    )
    if wave:
        users = stages(True, bool(pace), params["horizon"])[0]["count"]
    else:
        users = params["users"]
    if rule:
        from dataclasses import replace

        cfg = replace(cfg, policy=params["policy"], gap=params["gap"])
        if cfg.policy in ("H", "M", "L") and not cfg.layout[cfg.policy]:
            raise ValueError("该模型池没有 GPU，请先分配显卡。")
        return replay(users, cfg, None, mix, False, seed, warmup, wave=wave)

    from week3.router import MODES, latency

    router = params.get("router", "simulated")
    if router not in MODES:
        raise ValueError("演示仅支持覆盖全量题目的路由器")
    alpha = params.get(
        "alpha", VARIANTS[variant][1] if "alpha_mode" not in params else 1.0
    )
    if type(alpha) not in (int, float) or not 0 <= alpha <= 2:
        raise ValueError("α 应在 0 到 2 之间")
    opt = Options(
        router=router,
        calibrate=VARIANTS[variant][0],
        external_weight=float(alpha) if mode == "fixed" else 1.0,
        router_ms=latency(router, params.get("historical", False)),
        target=params["target"] / 100,
        ideal=params["policy"] == "ideal",
        reliability=RELIABILITY,
    )
    return replay(
        users,
        cfg,
        opt,
        mix,
        load_mode(params),
        seed,
        warmup,
        pace,
        mode,
        wave,
    )


@lru_cache(maxsize=8)
def replay(
    users,
    cfg,
    opt,
    mix=DEFAULT_MIX,
    fixed=False,
    seed=SEED,
    warmup=0,
    pace=None,
    mode="fixed",
    wave=False,
):
    totals = None
    trace = []
    phases = stages(wave, bool(pace), cfg.horizon - warmup)
    if opt is None:
        tasks = dialogue_stream(users, seed, cfg, mix, warmup, wave)
        metrics, _, calls = simulate_rule(tasks, seed, cfg, trace=True)
    elif mode in DYNAMIC:
        tasks, calls, metrics, totals, trace = dynamic_run(
            cfg, opt, users, seed, mix, warmup, fixed, pace, mode, wave
        )
    elif pace:
        from week3.lab.people import interactive

        tasks, calls, metrics, totals = interactive(
            cfg,
            opt,
            users,
            pace,
            seed,
            mix,
            warmup,
            offline_time=offline_time if wave else None,
        )
    elif fixed:
        tasks, _, calls, metrics = replay_data(cfg, users, seed, mix, opt)
    else:
        tasks = dialogue_stream(users, seed, cfg, mix, warmup, wave)
        metrics, _, calls = simulate(tasks, seed, opt, cfg, finish_all=False)
        metrics["waiting"] = sum(c.start is None for c in calls)

    def micros(v):
        return None if v is None else round(v * 1e6)

    events = []
    for c in calls:
        events.append(
            [
                c.task,
                c.turn + 1,
                c.model,
                c.replica,
                int(c.high),
                micros(c.arrival),
                micros(c.start),
                micros(c.end),
                int(c.next is None),
                int(c.correct),
                int(c.retry),
                int(c.switch),
                c.cached,
                (
                    ACTIONS[c.action_id].level
                    if opt
                    else SETTINGS["models"][c.model]["roles"][
                        "review" if c.high else "light"
                    ]
                ),
                c.visible,
                c.thinking,
            ]
        )
    regular = [c for c in calls if not c.retry]
    if not regular:
        raise ValueError("回放期未产生新对话，请增加时长或人数")
    reference = {
        k: round(sum(getattr(c, attr) for c in regular) / len(regular))
        for k, attr in (("input", "prompt"), ("visible", "visible"))
    }
    # Forward the full warm history for rendering in-flight and already queued calls.
    observed = [event for event in events if event[5] >= warmup * 1000000]
    rate = metrics["rate"] if pace else None if fixed else users / 60
    if wave and not pace:
        rate = sum(p["count"] * (p["end"] - p["start"]) for p in phases) / (
            60 * (cfg.horizon - warmup)
        )
    payload = dict(
        users=users,
        warmup=warmup,
        rate=rate,
        phases=phases,
        machine_s=totals,
        fixed=fixed,
        horizon=cfg.horizon - warmup,
        **metadata(tasks, cfg.synthetic),
        seed=seed,
        calls=events,
        distribution=distribution(tasks, observed),
        answer_means=answer_means(tasks, observed),
        reference=reference,
        stats=metrics,
        reliability=opt.reliability if opt else None,
        router_ms=opt.router_ms if opt else None,
        router=opt.router if opt else None,
        alpha_mode=mode,
        alpha=opt.external_weight if opt and mode == "fixed" else None,
        alpha_trace=trace,
        arrivals=[micros(t.arrival) for t in tasks],
    )
    return gzip.compress(
        json.dumps(payload, separators=(",", ":"), allow_nan=False).encode(),
        compresslevel=1,
        mtime=0,
    )

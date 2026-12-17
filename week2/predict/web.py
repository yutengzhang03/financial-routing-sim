"""Demo payloads for the W2 predictive experiment, separate from the rule reports."""

import gzip
import json
from functools import lru_cache
from pathlib import Path

from week2.switch.conversation import parameters, incoming, metadata, RELIABILITY
from week2.switch.pressure import load_mode, replay_data
from week2.switch.mix import CARDS, DEFAULT_MIX, validate, workload, CLASS
from week2.demo.custom import allocation
from week2.demo.distribution import distribution, answer_means
from week2.demo.verification import RATE_FIELDS, replay_settings
from week2.switch.policy import BANK, Config, stream
from .engine import Options, simulate
from .solver import ACTIONS

SEED = 101
TARGETS = tuple(range(90, 100))


def generate(params):
    if not isinstance(params, dict) or set(params).difference(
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
            "variant",
            "pace",
        },
    ) != {
        "users",
        "policy",
        "cards",
        "input",
        "visible",
        "horizon",
        "gap",
        "cache",
        "target",
    }:
        raise ValueError("仿真参数不完整")
    synthetic, seed, mix = parameters(params)
    allocation(params["cards"])
    if (
        params["policy"] not in ("predict", "ideal")
        or type(params["cache"]) is not bool
        or params["gap"] != 1
    ):
        raise ValueError("预测实验使用基准能力矩阵")
    from week3.lab.people import PACES
    from week3.lab.paired import MODES as VARIANTS
    from week3.study import MEASURED

    variant = params.get("variant", "original")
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
    if params["target"] not in TARGETS or params["horizon"] not in (90, 120, 180, 600):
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
    from week3.router import MODES, latency

    router = params.get("router", "simulated")
    if router not in MODES:
        raise ValueError("演示仅支持覆盖全量题目的路由器")
    opt = Options(
        router=router,
        calibrate=VARIANTS[variant][0],
        external_weight=VARIANTS[variant][1],
        router_ms=latency(router, params.get("historical", False)),
        target=params["target"] / 100,
        ideal=params["policy"] == "ideal",
        reliability=RELIABILITY,
    )
    return replay(
        params["users"],
        cfg,
        opt,
        mix,
        load_mode(params),
        seed,
        warmup,
        pace,
    )


@lru_cache(maxsize=8)
def replay(
    users, cfg, opt, mix=DEFAULT_MIX, fixed=False, seed=SEED, warmup=0, pace=None
):
    totals = None
    if pace:
        from week3.lab.people import interactive

        tasks, calls, metrics, totals = interactive(
            cfg, opt, users, pace, seed, mix, warmup
        )
    elif fixed:
        tasks, _, calls, metrics = replay_data(cfg, users, seed, mix, opt)
    else:
        tasks = incoming(users, seed, cfg.horizon, mix, cfg.synthetic)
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
                ACTIONS[c.action_id].level,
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
    payload = dict(
        users=users,
        warmup=warmup,
        rate=metrics["rate"] if pace else None if fixed else users / 60,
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
        reliability=opt.reliability,
        router_ms=opt.router_ms,
        router=opt.router,
        arrivals=[micros(t.arrival) for t in tasks],
    )
    return gzip.compress(
        json.dumps(payload, separators=(",", ":"), allow_nan=False).encode(),
        compresslevel=1,
        mtime=0,
    )


def example_predictions(cfg, target, reliability=Options().reliability):
    source = json.loads((Path(__file__).parents[1] / "demo/examples.json").read_text())
    tasks = stream(300, SEED)
    selected = {
        item["id"]: next(t.id for t in tasks if t.case == item["benchmark"]["case"])
        for item in source
    }
    result = {k: {} for k in selected}
    for key in ("predict", "ideal"):
        _, plans, _ = simulate(
            tasks,
            SEED,
            Options(ideal=key == "ideal", target=target, reliability=reliability),
            cfg,
            details=True,
        )
        for name, index in selected.items():
            task, calls = plans[index]
            rows = []
            for c in calls:
                rows.append(
                    dict(
                        turn=c.turn + 1,
                        model=c.model,
                        replica=c.replica,
                        effort=ACTIONS[c.action_id].level,
                        level="high" if c.high else "low",
                        signal=BANK[task.case][c.turn]["signal"],
                        retry=c.retry,
                        correct=c.correct,
                        inherited=c.inherited,
                        switch=c.switch,
                        transfer=c.transfer,
                        arrival=c.arrival,
                        start=c.start,
                        done=c.end,
                        input=c.prompt,
                        cached=c.cached,
                        prefill=c.processed - c.cached,
                        thinking=c.thinking,
                        visible=c.visible,
                        output=c.output,
                        decision=c.decision,
                    )
                )
            result[name][key] = dict(
                sample=index,
                origin=task.arrival,
                calls=rows,
                latency_s=calls[-1].end - task.arrival,
                correct=calls[-1].correct,
                totals=dict(output=sum(c.output for c in calls)),
            )
    return result


def export_examples():
    result = example_predictions(Config(), Options().target)
    path = Path(__file__).with_name("results") / "examples.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    export_examples()

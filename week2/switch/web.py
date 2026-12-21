"""Bridge the paired W2 simulation and the local dashboard."""

import gzip
import json
from functools import lru_cache
from pathlib import Path

from week2.switch.conversation import parameters, incoming, metadata, MIX
from week2.switch.pressure import load_mode, replay_data
from week2.switch.mix import CARDS, DEFAULT_MIX, validate, workload, CLASS
from week2.switch.hardware import allocation
from week2.switch.distribution import distribution, answer_means
from week2.switch.verification import RATE_FIELDS, replay_settings, DEFAULT_PERCENT
from .engine import simulate
from .policy import BANK, POLICIES, SETTINGS, Config, chain, stream

SEED = 101
LOADS = {"light": 450, "busy": 650, "near": 800, "heavy": 900}


def reference(plans):
    base = [c for _, cs in plans for c in cs if not c.retry]
    return dict(
        input=round(sum(c.prompt for c in base) / len(base)),
        visible=round(sum(c.visible for c in base) / len(base)),
    )


@lru_cache(maxsize=1)
def defaults():
    cfg = Config(
        cards=CARDS,
        extended=True,
        synthetic=True,
        styles=True,
        revised=True,
        regenerate=DEFAULT_PERCENT / 100,
        tuned=True,
        refined=True,
    )
    return {
        key: dict(
            users=n,
            rate=n / 60,
            **reference(
                [
                    (t, chain(t, SEED, cfg, cfg.layout))
                    for t in incoming(n, SEED, cfg.horizon, MIX, True)
                ]
            ),
        )
        for key, n in LOADS.items()
    }


def generate(params):
    if not isinstance(params, dict) or set(params).difference(
        RATE_FIELDS, {"mix", "fixed", "seed", "synthetic", "warmup", "optimized"}
    ) != {
        "users",
        "policy",
        "cards",
        "input",
        "visible",
        "horizon",
        "gap",
        "cache",
    }:
        raise ValueError("参数不完整")
    synthetic, seed, mix = parameters(params)
    allocation(params["cards"])
    if params["policy"] not in tuple(POLICIES) or type(params["cache"]) is not bool:
        raise ValueError("请检查路由策略及缓存模式")
    for k, lo, hi in (("users", 60, 2400), ("input", 256, 8192), ("visible", 1, 1024)):
        value = params[k]
        if k != "users" and value is None:
            continue
        if type(value) is not int or not lo <= value <= hi:
            raise ValueError("参数超出支持范围")
    if params["horizon"] not in (30, 60, 90, 120, 180, 600) or params["gap"] not in (
        0.5,
        1,
        1.25,
    ):
        raise ValueError("请检查时间与能力差距")
    warmup, profile = replay_settings(params)
    cfg = Config(
        **profile,
        synthetic=synthetic,
        extended=synthetic,
        styles=True,
        revised=True,
        policy=params["policy"],
        cards=tuple(params["cards"]),
        horizon=params["horizon"] + warmup,
        prompt=params["input"],
        visible=params["visible"],
        gap=params["gap"],
        cache=params["cache"],
    )
    if cfg.policy in ("H", "M", "L") and not cfg.layout[cfg.policy]:
        raise ValueError("该模型池没有 GPU，请先分配显卡。")
    return replay(
        params["users"],
        cfg,
        mix,
        load_mode(params),
        seed,
        warmup,
    )


@lru_cache(maxsize=16)
def replay(users, cfg, mix=DEFAULT_MIX, fixed=False, seed=SEED, warmup=0):
    if fixed:
        tasks, plans, calls, stats = replay_data(cfg, users, seed, mix)
    else:
        tasks = incoming(users, seed, cfg.horizon, mix, cfg.synthetic)
        stats, plans, calls = simulate(tasks, seed, cfg, trace=True)

    def micros(t):
        return None if t is None else round(t * 1e6)

    events = [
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
            SETTINGS["models"][c.model]["roles"]["review" if c.high else "light"],
            c.visible,
            c.thinking,
        ]
        for c in calls
    ]
    # Forward the full warm history for rendering in-flight and already queued calls.
    observed = [event for event in events if event[5] >= warmup * 1000000]
    payload = dict(
        users=users,
        warmup=warmup,
        rate=None if fixed else users / 60,
        fixed=fixed,
        horizon=cfg.horizon - warmup,
        arrivals=[micros(t.arrival) for t in tasks],
        **metadata(tasks, cfg.synthetic),
        seed=seed,
        calls=events,
        distribution=distribution(tasks, observed),
        answer_means=answer_means(tasks, observed),
        reference=reference(plans),
        stats=stats,
    )
    return gzip.compress(
        json.dumps(payload, separators=(",", ":"), allow_nan=False).encode(),
        compresslevel=1,
        mtime=0,
    )


@lru_cache(maxsize=6)
def examples(
    detection=Config().detection,
    false_alarm=Config().false_alarm,
    *,
    styles=False,
    revised=False,
    regenerate=None,
    tuned=False,
    refined=False,
):
    # First occurrence of each displayed case in the 300-user paired experiment.
    source = json.loads((Path(__file__).parents[1] / "demo/examples.json").read_text())
    tasks = stream(300, SEED)
    selected = {item["benchmark"]["case"]: item for item in source}
    for case, item in selected.items():
        item["scenarios"] = {}
        item["cohort_size"] = len(tasks)
        item["sample"] = next(t.id for t in tasks if t.case == case)
    for policy in ("joint", "entry_step", "cascade"):
        config = Config(
            policy,
            detection=detection,
            false_alarm=false_alarm,
            regenerate=regenerate,
            styles=styles,
            revised=revised,
            tuned=tuned,
            refined=refined,
            cards=CARDS if revised else Config().cards,
        )
        _, plans, _ = simulate(tasks, SEED, config, trace=True, finish_all=True)
        for case, item in selected.items():
            t, calls = plans[item["sample"]]
            assert t.case == case and calls[-1].end is not None
            rows = []
            for c in calls:
                roles = SETTINGS["models"][c.model]["roles"]
                rows.append(
                    dict(
                        turn=c.turn + 1,
                        model=c.model,
                        replica=c.replica,
                        effort=roles["review" if c.high else "light"],
                        level="high" if c.high else "low",
                        signal=BANK[case][c.turn]["signal"],
                        retry=c.retry,
                        correct=c.correct,
                        inherited=c.inherited,
                        switch=c.switch,
                        transfer=c.transfer,
                        arrival=c.arrival,
                        start=c.start,
                        done=c.end,
                        input=c.prompt,
                        prefill=c.processed - c.cached,
                        cached=c.cached,
                        thinking=c.thinking,
                        visible=c.visible,
                        output=c.output,
                    )
                )
            item["scenarios"][policy] = dict(
                calls=rows,
                latency_s=calls[-1].end - t.arrival,
                correct=calls[-1].correct,
                totals=dict(output=sum(c.output for c in calls)),
            )
    return [
        dict(
            id=item["id"],
            sample=item["sample"],
            cohort_size=len(tasks),
            seed=SEED,
            benchmark=item["benchmark"],
            scenarios=item["scenarios"],
        )
        for item in source
    ]

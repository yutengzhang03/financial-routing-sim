"""Paired, fixed-load examples. The cluster shares the threshold and regeneration probability."""

import gzip
import json
from functools import lru_cache

from week2.predict.engine import Options
from week2.predict.web import TARGETS, example_predictions
from week2.switch.policy import Config
from week2.switch.mix import CARDS
from week2.switch.conversation import parameters, RELIABILITY
from week2.switch.web import examples
from .verification import DEFAULT_TARGET, RATE_FIELDS, defaults, rates


def controls():
    return dict(**defaults(), target=DEFAULT_TARGET)


def generate(params):
    if isinstance(params, dict) and "refined" not in params:
        params = dict(params, refined=False)
    if not isinstance(params, dict) or set(params).difference(
        {"styles", "synthetic", "seed", "mix"}
    ) != {
        *RATE_FIELDS,
        "target",
    }:
        raise ValueError("单任务参数不完整")
    synthetic, seed, mix = parameters(params)
    target = params["target"]
    if type(target) is not int or target not in TARGETS:
        raise ValueError("无效的单步门槛")
    styles = params.get("styles", True)
    if type(styles) is not bool:
        raise ValueError("请检查回答形式")
    if synthetic:
        return user_review(
            Config(
                **rates(params),
                styles=True,
                revised=True,
                synthetic=True,
                extended=True,
                cards=CARDS
            ),
            target / 100,
            seed,
            mix,
        )
    return paired(
        Config(
            **rates(params),
            styles=styles,
            revised=styles,
            cards=CARDS if styles else Config().cards
        ),
        target / 100,
        RELIABILITY,
    )


@lru_cache(maxsize=6)
def paired(cfg, target, reliability=Options().reliability):
    predictions = example_predictions(cfg, target, reliability)
    rows = []
    for item in examples(
        cfg.detection,
        cfg.false_alarm,
        styles=cfg.styles,
        revised=cfg.revised,
        regenerate=cfg.regenerate,
        tuned=cfg.tuned,
        refined=cfg.refined,
    ):
        scenarios = {**item["scenarios"], **predictions[item["id"]]}
        rows.append(dict(item, scenarios=scenarios))
    return gzip.compress(
        json.dumps(rows, ensure_ascii=False, allow_nan=False).encode(),
        compresslevel=1,
        mtime=0,
    )


@lru_cache(maxsize=6)
def user_review(cfg, target, seed, mix):
    from week2.predict.solver import ACTIONS
    from week2.predict.engine import simulate as predict
    from week2.switch.engine import simulate as rules
    from week2.switch.policy import SETTINGS
    from week2.switch.conversation import incoming, NAMES

    tasks = incoming(300, seed, cfg.horizon, mix, True)
    # Select by dialogue structure only, before seeing any outcome.
    choices = []
    for kind in ("换角度", "回看", "追问", None, None, None):
        for t in tasks:
            if t.id in choices or not 2 <= len(t.turns) <= 5:
                continue
            if kind is None or any(s["kind"] == kind for s in t.turns):
                choices.append(t.id)
                break
    if not choices:
        choices = [0]
    samples = {}
    for i in choices:
        t = tasks[i]
        turns = [
            [
                ("file", "diff", "percent")[s["difficulty"]],
                s["kind"] + " · " + NAMES[s["difficulty"]],
                s["question"],
                "",
            ]
            for s in t.turns
        ]
        samples[i] = dict(
            id="user-" + str(i),
            sample=i,
            cohort_size=len(tasks),
            seed=seed,
            example=dict(
                company=t.topic,
                topic=t.turns[0]["metric"],
                unit="模拟结果",
                turns=turns,
            ),
            scenarios={},
        )
    for policy in ("predict", "ideal", "joint"):
        if policy == "joint":
            _, plans, _ = rules(tasks, seed, cfg, trace=True, finish_all=True)
        else:
            _, plans, _ = predict(
                tasks,
                seed,
                Options(
                    target=target, ideal=policy == "ideal", reliability=RELIABILITY
                ),
                cfg,
                details=True,
            )
        for i, row in samples.items():
            t, calls = plans[i]
            records = []
            for c in calls:
                role = "review" if c.high else "light"
                effort = (
                    SETTINGS["models"][c.model]["roles"][role]
                    if policy == "joint"
                    else ACTIONS[c.action_id].level
                )
                s = t.turns[c.turn]
                records.append(
                    dict(
                        turn=c.turn + 1,
                        model=c.model,
                        replica=c.replica,
                        effort=effort,
                        level="high" if c.high else "low",
                        signal=s["signal"],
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
                        observed=getattr(c, "observed", None),
                        parents=s["parents"],
                        decision=getattr(c, "decision", None),
                    )
                )
            row["scenarios"][policy] = dict(
                sample=i,
                origin=t.arrival,
                calls=records,
                latency_s=calls[-1].end - t.arrival,
                correct=calls[-1].correct,
                totals=dict(output=sum(c.output for c in calls)),
            )
    return gzip.compress(
        json.dumps(
            list(samples.values()), ensure_ascii=False, allow_nan=False
        ).encode(),
        compresslevel=1,
        mtime=0,
    )

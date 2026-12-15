"""Demo payloads for the W2 predictive experiment, separate from the rule reports."""

import gzip
import json
from functools import lru_cache
from pathlib import Path

from week2.demo.custom import allocation
from week2.switch.policy import BANK, Config, stream
from .engine import Options, simulate
from .solver import ACTIONS

SEED = 101


def generate(params):
    if not isinstance(params, dict) or set(params) != {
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
    allocation(params["cards"])
    if (
        params["policy"] not in ("predict", "ideal")
        or type(params["cache"]) is not bool
        or params["gap"] != 1
    ):
        raise ValueError("预测实验使用基准能力矩阵")
    for k, lo, hi in (("users", 60, 2400), ("input", 256, 8192), ("visible", 1, 1024)):
        v = params[k]
        if k != "users" and v is None:
            continue
        if type(v) is not int or not lo <= v <= hi:
            raise ValueError("参数超出支持范围")
    if params["target"] not in (90, 93, 95, 96, 97, 98, 99) or params["horizon"] not in (90, 120, 180):
        raise ValueError("请选择可用的质量门槛和时长")
    cfg = Config(
        cards=tuple(params["cards"]),
        horizon=params["horizon"],
        cache=params["cache"],
        prompt=params["input"],
        visible=params["visible"],
    )
    opt = Options(target=params["target"] / 100, ideal=params["policy"] == "ideal")
    return replay(params["users"], cfg, opt)


@lru_cache(maxsize=8)
def replay(users, cfg, opt):
    tasks = stream(users, SEED, cfg.horizon)
    metrics, _, calls = simulate(tasks, SEED, opt, cfg, finish_all=False)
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
            ]
        )
    regular = [c for c in calls if not c.retry]
    reference = {
        k: round(sum(getattr(c, attr) for c in regular) / len(regular))
        for k, attr in (("input", "prompt"), ("visible", "visible"))
    }
    payload = dict(
        users=users,
        rate=users / 60,
        horizon=cfg.horizon,
        cases=[t.case for t in tasks],
        calls=events,
        reference=reference,
        stats=metrics,
        arrivals=[micros(t.arrival) for t in tasks],
    )
    return gzip.compress(
        json.dumps(payload, separators=(",", ":"), allow_nan=False).encode(), compresslevel=1, mtime=0
    )


def export_examples():
    source = json.loads((Path(__file__).parents[1] / "demo/examples.json").read_text())
    tasks = stream(300, SEED)
    selected = {
        item["id"]: next(t.id for t in tasks if t.case == item["benchmark"]["case"]) for item in source
    }
    result = {k: {} for k in selected}
    for key in ("predict", "ideal"):
        _, plans, _ = simulate(tasks, SEED, Options(ideal=key == "ideal"), details=True)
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
    path = Path(__file__).with_name("results") / "examples.json"
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    export_examples()

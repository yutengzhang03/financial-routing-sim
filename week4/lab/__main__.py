"""Run python3 -m week4.lab --help. Outputs are local and never silently replaced."""

import argparse, json, sys
from pathlib import Path
from .dataset import build, coverage, queries
from .hardware import simulated, native, config, summary, convert
from .local import service, request_plan, collect
from .pipeline import archived, read, run_eval, exports, as_features, to_console
from .router import features, predict, fit


def write(path, value):
    path = Path(path)
    with path.open("x", encoding="utf-8") as f:
        if path.suffix == ".jsonl":
            for item in value:
                f.write(json.dumps(item, ensure_ascii=False, allow_nan=False) + "\n")
        else:
            json.dump(value, f, ensure_ascii=False, allow_nan=False, indent=2)
            f.write("\n")


def cli():
    parser = argparse.ArgumentParser(description="Finroute · W4 本地测试与评测")
    modes = parser.add_subparsers(required=True, dest="action")
    for key, label in [
        ("plans", "根据 W4 硬件导出文件生成各模型池测试计划"),
        ("gpu", "采集硬件计时"),
        ("profile", "汇总测点，生成 W4 性能文件"),
        ("mixed", "用独立混合请求校验单副本仿真"),
        ("collect", "规划或调用本机模型作答"),
        ("build", "判分、分组及导出标签"),
        ("train", "训练逐候选逻辑回归"),
        ("predict", "从盲输入生成分数"),
        ("evaluate", "评估自有 Router 或重放本地基线"),
        ("archive", "导入旧项目配对结果"),
    ]:
        p = modes.add_parser(key, help=label)
        p.add_argument("source", type=Path)
        p.add_argument("--out", type=Path, required=True)
        if key == "gpu":
            p.add_argument(
                "--backend",
                choices=["simulation", "cuda", "cpu", "service"],
                required=True,
            )
            p.add_argument("--checkpoint")
            p.add_argument("--url")
        if key == "profile":
            p.add_argument("--base")
        if key == "mixed":
            p.add_argument("--url")
            p.add_argument("--base", required=True)
        if key == "collect":
            p.add_argument("--models", required=True)
            p.add_argument("--execute", action="store_true")
            p.add_argument("--limit", type=int)
        if key == "predict":
            p.add_argument("--model", required=True)
            p.add_argument("--w4", action="store_true")
        if key == "evaluate":
            p.add_argument(
                "--part", choices=["validation", "test"], default="validation"
            )
            p.add_argument("--tau", type=float, default=0.8)
            p.add_argument("--predictions")
            p.add_argument("--external-only", action="store_true")
    args = parser.parse_args()
    out = args.out
    if out.exists():
        parser.error("目录已存在，请指定新的输出目录")
    key = args.action
    data = read(args.source) if key not in ("archive", "predict", "train") else None
    if key == "collect":
        models = read(args.models)
        jobs = request_plan(data, models)
        build(data)
        print("计划请求", len(jobs), "次。无自动重试。")
        if not args.execute:
            return
        if args.limit != len(jobs):
            parser.error("必须指定 --limit 等于计划请求数")
    out.mkdir(parents=True, exist_ok=False)
    if key == "plans":
        from .hardware import plans

        for name, plan in plans(data).items():
            write(out / (name + ".json"), plan)
    elif key == "collect":
        obs = list(data.get("observations", []))
        with (out / "journal.jsonl").open("x") as f:
            for row, m in jobs:
                event = collect(row, m, models[m])
                obs.append(event)
                f.write(json.dumps(event, ensure_ascii=False) + "\n")
                f.flush()
        write(out / "dataset.json", dict(data, observations=obs))
    elif key == "gpu":
        plan = config(data)
        if args.backend == "service":
            if not args.url:
                parser.error("缺少本地 --url")
            raw = service(plan, args.url)
        elif args.backend == "simulation":
            raw = simulated(plan)
        else:
            if not args.checkpoint:
                parser.error("缺少本地 --checkpoint")
            raw = native(plan, args.checkpoint, args.backend)
        write(out / "raw.json", raw)
        write(out / "summary.json", summary(raw))
    elif key == "mixed":
        from .hardware import validate_mixed
        from .local import mixed_service

        profile = read(args.base)
        if args.url:
            from .hardware import match_profile

            match_profile(config(data), profile)
            data = mixed_service(data, args.url)
            write(out / "raw.json", data)
        write(out / "mixed.json", validate_mixed(data, profile))
    elif key == "profile":
        write(out / "summary.json", summary(data))
        profile, detail = convert(data, read(args.base) if args.base else None)
        write(out / "hardware.json", profile)
        write(out / "validation.json", detail)
    elif key == "build":
        rows = build(data)
        for part, items in exports(rows).items():
            write(out / (part + ".jsonl"), items)
        write(out / "queries.jsonl", list(queries(data).values()))
        write(out / "coverage.json", coverage(rows))
    elif key in ("train", "predict"):
        rows = [
            json.loads(line)
            for line in args.source.read_text(encoding="utf-8-sig").splitlines()
            if line.strip()
        ]
        if key == "train":
            if not all(t["split"] == "train" for t in rows):
                parser.error("训练输入只能包含 train")
            write(
                out / "model.json",
                fit([dict(features(t), labels=t["labels"]) for t in rows]),
            )
        else:
            inputs = list(queries(dict(tasks=rows)).values())
            scores, ms = predict(read(args.model), [features(r) for r in inputs])
            write(out / "predictions.json", {"导入模型": scores})
            write(out / "timing.json", dict(mean_model_ms=ms))
            if args.w4:
                write(out / "w4.json", to_console(inputs, scores))
    else:
        if key == "archive":
            rows = archived(args.source)
            write(out / "paired.json", rows)
            result = run_eval(rows, "validation", 0.8)
        else:
            rows = as_features(data)
            custom = (
                read(args.predictions) if args.predictions else data.get("predictions")
            )
            result = run_eval(
                rows,
                args.part,
                args.tau,
                custom,
                data.get("estimated_costs"),
                learn=not args.external_only
                and any(r["split"] == "train" for r in rows),
            )
        for k, v in result.items():
            if v is not None:
                write(out / (k + ".json"), v)
        print(
            "完整评估样本", result["report"]["n"], "排除", result["report"]["excluded"]
        )
    print(out)


if __name__ == "__main__":
    try:
        cli()
    except (
        KeyError,
        ValueError,
        TypeError,
        ImportError,
        OSError,
        RuntimeError,
        AttributeError,
        OverflowError,
    ) as e:
        sys.exit("finroute-lab: " + str(e))

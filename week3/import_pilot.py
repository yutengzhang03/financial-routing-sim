"""Compile locally verified Decisions records. Does not perform inference."""

from pathlib import Path
from collections import defaultdict
from statistics import median
from hashlib import sha256
import csv, json, argparse
from .pilot import FILE, validate
from .router import load
from week2.predict.solver import HIGH_ACTIONS

LABELS = {
    "LingDT": "LingDT",
    "Decider": "Decider",
    "Flash": "Decider Flash",
    "Nemotron": "Nemotron 8B",
    "Drex": "Drex Finance",
    "Joey": "Joey 1",
}


def digest(raw):
    return sha256(raw).hexdigest()


def choose(rows):
    # No model outputs are used in the selection. All tasks have 3 turns.
    by = defaultdict(list)
    for i, r in enumerate(rows):
        by[r["case"]].append((i, r))
    out = []
    reports = set()
    for pattern in [("lookup", "single", "multi"), ("single", "lookup", "multi")]:
        n = 0
        for case in sorted(by, key=lambda k: digest(("W3-matched12/" + k).encode())):
            key = case.split("_", 1)[1].rsplit("/", 1)[0]
            if key in reports or tuple(r["label"] for _, r in by[case]) != pattern:
                continue
            reports.add(key)
            out.extend(by[case])
            n += 1
            if n == 2:
                break
    if len(reports) != 4:
        raise ValueError("missing sample")
    return out


def build(runs):
    src = runs / "jev-w3/convfinqa"
    dst = runs / "openrouter-w3/matched12"
    if digest((src / "decisions.csv").read_bytes()) != load()["sha256"]["jev"]:
        raise ValueError("Jev source changed")
    with (src / "decisions.csv").open(encoding="utf-8-sig") as f:
        selected = choose(csv.DictReader(f))
    cases = list(dict.fromkeys(r["case"] for _, r in selected))
    models = {}
    for prefix, label in [("Jev", "Jev"), *LABELS.items()]:
        turns = defaultdict(list)
        versions = set()
        timings = []
        for index, row in selected:
            case, t = row["case"], int(row["turn"]) - 1
            base = src / "journal" / f"{index:03d}.body"
            ref = json.loads(base.read_bytes())
            if prefix == "Jev":
                path = base.with_suffix(".json")
            else:
                path = dst / f"{prefix}-{index:03d}.json"
                if (
                    not path.exists()
                    or json.loads(path.read_bytes())["status"] != "verified"
                ):
                    break
            rec = json.loads(path.read_bytes())
            raw = path.with_suffix(".body").read_bytes()
            body = json.loads(raw)
            if (
                rec["case"] != case
                or rec["turn"] != t + int(prefix != "Jev")
                or digest(raw) != rec.get("request_hash", rec.get("sha256"))
                or body["state"] != ref["state"]
                or any(
                    body["questions"][k] != ref["questions"][k]
                    for k in ["route", "difficulty"]
                )
            ):
                raise ValueError("Inputs did not match")
            resp = rec["response"]
            ans = resp["answers"]
            versions.add(resp["model"])
            scores = ans["difficulty"]["probabilities"]
            if len(turns[case]) != t:
                raise ValueError("Wrong turn order")
            direct = ans["route"]["choice"].replace("_", "/", 1)
            if direct not in {a.name for a in HIGH_ACTIONS}:
                raise ValueError("Unknown action")
            turns[case].append(
                dict(
                    difficulty=[scores[k] for k in ["lookup", "single", "multi"]],
                    direct=direct,
                    choice=ans["difficulty"]["choice"],
                )
            )
            timings.append(rec["wall_ms"])
        if len(timings) != 12:
            print("No complete batch:", prefix)
            continue
        if len(versions) != 1:
            raise ValueError("Mixed checkpoints")
        models["pilot-" + prefix.lower()] = dict(
            label=label, version=versions.pop(), ms=median(timings), turns=turns
        )
    models["pilot-routefm"] = dict(
        label="RouteFM", ms=load()["latency_ms"]["routefm"], version="RouteFM-BGE"
    )
    result = validate(dict(cases=cases, models=models))
    print(cases, list(models))
    FILE.write_text(
        json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=Path, required=True)
    build(parser.parse_args().runs)

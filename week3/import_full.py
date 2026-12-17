"""Validate and export only complete, version-consistent 427-turn Decisions batches."""

from pathlib import Path
from decimal import Decimal
from collections import Counter, defaultdict
from statistics import median
import argparse, csv, json
from .import_pilot import digest, choose
from .router import load
from .study import OUT, write
from week2.switch.policy import BANK
from week2.predict.solver import HIGH_ACTIONS


def build(runs):
    src = runs / "jev-w3/convfinqa"
    d = runs / "openrouter-w3"
    if digest((src / "decisions.csv").read_bytes()) != load()["sha256"]["jev"]:
        raise ValueError("Wrong source")
    with (src / "decisions.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    sample = {i for i, r in choose(rows)}
    assert len(sample) == 12 and len(rows) == 427
    result = {}
    audits = []
    for prefix, label, ident in [
        ("Drex", "Drex Finance", "nace-ai/drex-max-finance"),
        ("Joey", "Joey 1", "baseten/joey-1"),
        ("Nemotron", "Nemotron 8B", "nvidia/nemotron-3.5-decision-8b"),
    ]:
        versions = set()
        turns = defaultdict(list)
        timing = []
        direct = []
        audit = Counter()
        cost = Decimal(0)
        pending = []
        for i, row in enumerate(rows):
            path = (
                d
                / ("matched12" if i in sample else "full427")
                / f"{prefix}-{i:03}.json"
            )
            if not path.exists():
                pending.append(i)
                continue
            rec = json.loads(path.read_bytes())
            if rec["status"] != "verified":
                pending.append(i)
                continue
            raw = path.with_suffix(".body").read_bytes()
            body = json.loads(raw)
            case = row["case"]
            t = int(row["turn"]) - 1
            ref = json.loads((src / "journal" / f"{i:03}.body").read_bytes())
            if (
                rec["case"] != case
                or rec["turn"] != t + 1
                or rec["request_hash"] != digest(raw)
                or body["state"] != ref["state"]
                or body["model"].removesuffix(":free") != ident
                or body["questions"]
                != {k: ref["questions"][k] for k in ("route", "difficulty")}
            ):
                raise ValueError("Question mismatch")
            response = rec["response"]
            versions.add(response["model"])
            usage = response["usage"]
            cost += Decimal(str(usage["cost"]))
            for key in ["input_tokens", "output_tokens"]:
                audit[key] += int(usage[key])
            answers = response["answers"]
            a = answers["difficulty"]
            p = [a["probabilities"][k] for k in ("lookup", "single", "multi")]
            if not all(0 <= v <= 1 for v in p) or abs(sum(p) - 1) > 0.061:
                raise ValueError("invalid probabilities")
            turns[case].append(p)
            direct.append(answers["route"]["choice"].replace("_", "/", 1))
            timing.append(rec["wall_ms"])
            truth = BANK[case][t]["difficulty"]
            audit[a["choice"]] += 1
            audit["hits"] += a["choice"] == ("lookup", "single", "multi")[truth]
            audit["n" + str(truth)] += 1
            audit["correct" + str(truth)] += (
                a["choice"] == ("lookup", "single", "multi")[truth]
            )
        if pending:
            print(prefix, "excluded", len(pending), "missing or incomplete")
            continue
        assert (
            len(versions) == 1
            and set(turns) == set(BANK)
            and all(len(turns[k]) == len(s) for k, s in BANK.items())
        )
        assert set(direct) <= {a.name for a in HIGH_ACTIONS}
        key = prefix.lower()
        result[key] = dict(
            label=label,
            version=versions.pop(),
            ms=round(median(timing), 3),
            cases=turns,
        )
        audits.append(
            dict(
                model=key,
                turns=len(timing),
                hits=audit["hits"],
                pred_lookup=audit["lookup"],
                pred_single=audit["single"],
                pred_multi=audit["multi"],
                lookup_hits=audit["correct0"],
                single_hits=audit["correct1"],
                multi_hits=audit["correct2"],
                direct_L_off=direct.count("L/off"),
                input_tokens=audit["input_tokens"],
                output_tokens=audit["output_tokens"],
                usd=str(cost),
                p50_ms=result[key]["ms"],
            )
        )
        print(audits[-1])
    from .router import validate_expanded

    validate_expanded(result)
    (OUT.parent / "fixtures/expanded.json").write_text(
        json.dumps(result, separators=(",", ":"), allow_nan=False) + "\n"
    )
    write("api_summary.csv", audits)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=Path, required=True)
    build(parser.parse_args().runs)

"""Optional re-extraction from local historical logs. Exports IDs and timings only."""

import csv, json, sys
from pathlib import Path
from statistics import median
from week3.import_pilot import choose, digest
from week3.router import load, expanded, latency
from week3.openai_decisions import import_luna
from .common import write, BANK


def build(runs):
    src = runs / "jev-w3" / "convfinqa"
    path = src / "decisions.csv"
    assert digest(path.read_bytes()) == load()["sha256"]["jev"]
    with path.open(encoding="utf-8-sig") as file:
        rows = list(csv.DictReader(file))
    assert {(r["case"], int(r["turn"])) for r in rows} == {
        (case, t + 1) for case, steps in BANK.items() for t in range(len(steps))
    }
    subset = {i for i, r in choose(rows)}
    assert len(rows) == 427 and len(subset) == 12
    luna, _, details = import_luna(runs, rows)
    assert luna["cases"] == expanded()["luna"]["cases"]
    out = []
    for i, r in enumerate(rows):
        case, t = r["case"], int(r["turn"])
        assert details[i]["index"] == i
        info = dict(
            case=case,
            turn=t,
            jev=float(r["wall_ms"]),
            luna=float(details[i]["wall_ms"]),
        )
        base = json.loads((src / "journal" / f"{i:03}.body").read_bytes())
        for prefix in ("Drex", "Joey", "Decider12", "Flash12", "Nemotron"):
            k = prefix.lower()
            sub = "full427" if k in ("drex", "joey") else "complete-v12"
            if i in subset and k in ("drex", "joey", "nemotron"):
                sub = "matched12"
            f = runs / "openrouter-w3" / sub / f"{prefix}-{i:03}.json"
            rec = json.loads(f.read_bytes())
            raw = f.with_suffix(".body").read_bytes()
            body = json.loads(raw)
            assert rec["status"] == "verified" and (rec["case"], rec["turn"]) == (
                case,
                t,
            )
            assert rec["request_hash"] == digest(raw) and body["state"] == base["state"]
            assert body["questions"] == {
                k: base["questions"][k] for k in ("route", "difficulty")
            }
            resp = rec["response"]
            assert resp["model"] == expanded()[k]["version"]
            probs = resp["answers"]["difficulty"]["probabilities"]
            assert [probs[j] for j in ("lookup", "single", "multi")] == expanded()[k][
                "cases"
            ][case][t - 1]
            info[k] = float(rec["wall_ms"])
        out.append(info)
    for k in set(out[0]) - {"case", "turn"}:
        v = sorted(t[k] for t in out)
        assert 0 < v[0] <= v[-1] and abs(median(v) - latency(k, True)) < 0.001
        print(k, median(v), v[405], max(v))
    write("timing_ms.csv", out)


if __name__ == "__main__":
    build(Path(sys.argv[1]))

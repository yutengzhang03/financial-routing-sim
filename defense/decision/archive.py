"""Audit the authentic published-model Decisions responses. No API requests."""

from pathlib import Path
import csv, hashlib, json, statistics, os
from collections import Counter
from week3.import_pilot import choose
from week3.router import expanded
from week2.switch.policy import BANK
from week2.predict.solver import HIGH_ACTIONS

DST = Path(__file__).resolve().parent / "results"

names = ["lookup", "single", "multi"]


def extract():
    if not os.environ.get("GF_RUNS"):
        raise SystemExit("Set GF_RUNS to the directory with the original offline archives.")
    root = Path(os.environ["GF_RUNS"])
    DST.mkdir(exist_ok=True)
    with (root / "jev-w3/convfinqa/decisions.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    reused = {i for i, _ in choose(rows)}
    out = []
    for model, prefix in [
        ("joey", "Joey"),
        ("nemotron", "Nemotron"),
        ("flash12", "Flash12"),
        ("decider12", "Decider12"),
        ("drex", "Drex"),
    ]:
        ref = expanded()[model]
        turns = []
        for i, row in enumerate(rows):
            base = "full427" if prefix in ("Drex", "Joey") else "complete-v12"
            if i in reused and prefix in ("Joey", "Nemotron", "Drex"):
                base = "matched12"
            f = root / "openrouter-w3" / base / f"{prefix}-{i:03}.json"
            raw = f.with_suffix(".body").read_bytes()
            r = json.loads(f.read_bytes())
            k, t = r["case"], int(r["turn"]) - 1
            assert k == row["case"] and t == int(row["turn"]) - 1
            assert (
                r["status"] == "verified" and r["response"]["model"] == ref["version"]
            )
            assert hashlib.sha256(raw).hexdigest() == r["request_hash"]
            answer = r["response"]["answers"]
            label = answer["route"]["choice"]
            action = label.replace("_", "/", 1)
            assert action in {a.name for a in HIGH_ACTIONS}
            difficulty = answer["difficulty"]
            prob = [difficulty["probabilities"][c] for c in names]
            assert prob == ref["cases"][k][t]
            turns.append(
                dict(
                    case=k,
                    turn=t,
                    action=action,
                    prob=prob,
                    choice=difficulty["choice"],
                    correct=int(
                        names[BANK[k][t]["difficulty"]] == difficulty["choice"]
                    ),
                    ms=r["wall_ms"],
                )
            )
        assert len({(v["case"], v["turn"]) for v in turns}) == len(turns) == 427
        (DST / f"{model}.json").write_text(json.dumps(turns, separators=(",", ":")))
        rec = Counter(x["action"] for x in turns)
        out.append(
            dict(
                key=model,
                version=ref["version"],
                n=len(turns),
                hits=sum(x["correct"] for x in turns),
                p50_ms=statistics.median(x["ms"] for x in turns),
                L_off=rec["L/off"],
                top=rec.most_common(1)[0][0],
                top_n=rec.most_common(1)[0][1],
            )
        )
    with (DST / "archive.csv").open("w") as f:
        w = csv.DictWriter(f, list(out[0]))
        w.writeheader()
        w.writerows(out)


if __name__ == "__main__":
    extract()

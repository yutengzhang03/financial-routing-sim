"""Offline import of official /v1/decisions logs. No credentials or network."""

from collections import Counter, defaultdict
from decimal import Decimal
from hashlib import sha256
from statistics import median
import json, csv

from week2.predict.solver import HIGH_ACTIONS
from week2.switch.policy import BANK

API_MODEL = "gpt-6-luna"
LEVELS = ("lookup", "single", "multi")


def usage_cost(usage):
    """2026-12-17 standard pricing, no regional premium. Cache counts are included."""
    d = usage["input_tokens_details"]
    read, write = d["cached_tokens"], d["cache_write_tokens"]
    plain = usage["input_tokens"] - read - write
    if min(plain, read, write, usage["output_tokens"]) < 0:
        raise ValueError("Invalid token usage")
    if (
        "cache_write_tokens_details" in d
        and d["cache_write_tokens_details"].get("ttl_30m_tokens") != write
    ):
        raise ValueError("Check cache TTL")
    return (
        Decimal("0.10") * plain + Decimal("0.01") * read + Decimal("0.125") * write
    ) / 1000000


def answer_map(answers, questions):
    if len(answers) != 2:
        raise ValueError("Two judgments required")
    out = {}
    for a, q in zip(answers, questions, strict=True):
        if a["name"] != q["name"] or a["type"] != "choice":
            raise ValueError("Wrong question or refused")
        probs = {v["value"]: v["probability"] for v in a["probabilities"]}
        if (
            len(probs) != len(a["probabilities"])
            or set(probs) != {c["value"] for c in q["choices"]}
            or abs(sum(probs.values()) - 1) > 0.06
            or not all(0 <= p <= 1 for p in probs.values())
            or not 0 <= a["confidence"] <= 1
            or probs[a["choice"]] + 1e-4 < max(probs.values())
        ):
            raise ValueError("Invalid choice probability")
        out[q["name"]] = (a["choice"], probs)
    return out


def import_luna(runs, rows):
    directory = runs / "openai-decisions-w3/journal"
    ref = runs / "jev-w3/convfinqa/journal"
    with (runs / "jev-w3/convfinqa/incremental.csv").open() as f:
        check = {(x["case"], int(x["turn"])): x for x in csv.DictReader(f)}
    turns = defaultdict(list)
    versions = set()
    latency = []
    totals = Counter()
    labels = Counter()
    direct = Counter()
    cost = Decimal(0)
    details = []
    for i, row in enumerate(rows):
        path = directory / f"{i:03}.json"
        rec = json.loads(path.read_bytes())
        case = row["case"]
        t = int(row["turn"]) - 1
        raw = path.with_suffix(".body").read_bytes()
        body = json.loads(raw)
        old = json.loads((ref / f"{i:03}.body").read_bytes())
        questions = [
            dict(
                name=k,
                type="choice",
                instructions=old["questions"][k]["instructions"],
                choices=[
                    dict(value=v, description=desc)
                    for v, desc in old["questions"][k]["criteria"].items()
                ],
            )
            for k in ("route", "difficulty")
        ]
        if (
            rec["status"] != "verified"
            or rec["http"] != 200
            or rec["case"] != case
            or rec["turn"] != t + 1
            or len(turns[case]) != t
            or rec["sha256"] != sha256(raw).hexdigest()
            or body != dict(model=API_MODEL, input=old["state"], questions=questions)
        ):
            raise ValueError(f"Input mismatch for turn {i}")
        resp = rec["response"]
        if resp["model"] != API_MODEL and not resp["model"].startswith(API_MODEL + "-"):
            raise ValueError("Model mismatch")
        versions.add(resp["model"])
        answers = answer_map(resp["answers"], questions)
        choice, prob = answers["difficulty"]
        selected = answers["route"][0].replace("_", "/", 1)
        if selected not in {a.name for a in HIGH_ACTIONS}:
            raise ValueError("Invalid action")
        direct[selected] += 1
        truth = LEVELS[BANK[case][t]["difficulty"]]
        labels[choice] += 1
        labels[truth + "_hits"] += int(truth == choice)
        turns[case].append([prob[k] for k in LEVELS])
        latency.append(rec["wall_ms"])
        u = resp["usage"]
        c = usage_cost(u)
        if Decimal(rec["cost_usd"]) != c:
            raise ValueError("Price mismatch")
        cost += c
        detail = dict(
            index=i,
            input_tokens=u["input_tokens"],
            cached_tokens=u["input_tokens_details"]["cached_tokens"],
            write_tokens=u["input_tokens_details"]["cache_write_tokens"],
            output_tokens=u["output_tokens"],
            wall_ms=rec["wall_ms"],
            usd=format(c, "f"),
            difficulty=choice,
            direct=selected,
        )
        prior = check[case, t + 1]
        if prior["full"] != truth:
            raise ValueError("Cumulative label mismatch")
        detail.update(
            reference=truth,
            remaining=prior["remaining"],
            reused_ops=int(prior["reused_ops"]),
        )
        details.append(detail)
        totals.update(
            {
                k: detail[k]
                for k in [
                    "input_tokens",
                    "cached_tokens",
                    "write_tokens",
                    "output_tokens",
                ]
            }
        )
    if (
        len(versions) != 1
        or set(turns) != set(BANK)
        or any(len(turns[k]) != len(v) for k, v in BANK.items())
    ):
        raise ValueError("Incomplete Luna coverage")
    model = dict(
        label="GPT-6 Luna",
        version=versions.pop(),
        ms=round(median(latency), 3),
        cases=turns,
    )
    summary = dict(
        model="luna",
        turns=len(latency),
        hits=sum(labels[k + "_hits"] for k in LEVELS),
        **{"pred_" + k: labels[k] for k in LEVELS},
        **{k + "_hits": labels[k + "_hits"] for k in LEVELS},
        direct_L_off=direct["L/off"],
        input_tokens=totals["input_tokens"],
        output_tokens=totals["output_tokens"],
        usd=format(cost, "f"),
        p50_ms=model["ms"],
    )
    print(summary, dict(totals))
    return model, summary, details

"""Rebuild sanitized fixtures from the completed local ledger. No network access."""

import argparse, json
from decimal import Decimal as D
from pathlib import Path
from statistics import median
from itertools import product
from .prepare import build
from .common import digest, read, OUT, dump
from .budget import PRICES

NAMES = ("jev", "decider12", "flash12", "nemotron", "joey", "drex", "luna")
SLUG = dict(zip(NAMES, PRICES, strict=True))
REV = dict(
    zip(
        NAMES,
        ("20261014", "20261016", "20261016", "20261208", "20261029", "20261110", ""),
        strict=True,
    )
)
HERE = Path(__file__).parent
TEMPLATE = HERE / "questions.json"
DIGEST = "4917fc125833ed2154269ff900a9ba4f2bdb86d0db2bde4a8a804b68e030fe8f"


def public(raw):
    if digest(TEMPLATE.read_bytes()) != DIGEST:
        raise ValueError("Changed instructions")
    for file, meta in json.loads((HERE / "sources.json").read_text()).items():
        if digest((raw / file).read_bytes()) != meta["sha256"]:
            raise ValueError(file)
    rows, _ = build(raw)
    manifest = {
        x["id"]: x["prompt_hash"]
        for x in read("items.csv")
        if x["part"] == "eval" and x["dataset"] in ("FinQA", "TAT-QA")
    }
    selected = [
        [r for r in rows if r["part"] == "eval" and r["dataset"] == ds]
        for ds in ("FinQA", "TAT-QA")
    ]
    result = [x for pair in zip(*selected, strict=True) for x in pair]
    if (
        len(result) != 600
        or len(manifest) != 600
        or any(digest(x["prompt"]) != manifest.get(x["id"]) for x in result)
    ):
        raise ValueError("Not the approved set")
    return result


def payload(name, state):
    qs = json.loads(TEMPLATE.read_bytes())
    if name != "luna":
        return dict(model=SLUG[name], state=state, questions=qs)
    questions = [
        dict(
            name=k,
            type="choice",
            instructions=x["instructions"],
            choices=[dict(value=a, description=b) for a, b in x["criteria"].items()],
        )
        for k, x in qs.items()
    ]
    return dict(model=SLUG[name], input=state, questions=questions)


def parse(name, data):
    u = data["usage"]
    n = u["input_tokens"]
    if not isinstance(n, int) or n <= 0 or u["output_tokens"] < 0:
        raise ValueError("usage")
    if name == "luna":
        details = u["input_tokens_details"]
        cached = details["cached_tokens"]
        writes = details["cache_write_tokens"]
        if min(cached, writes, n - cached - writes) < 0:
            raise ValueError("usage details")
        cost = (
            D(".10") * (n - cached - writes) + D(".01") * cached + D(".125") * writes
        ) / 1000000
        held = cost * D("1.2")
    else:
        cost = held = D(str(u["cost"]))
    return cost, held


def audit(raw, journal):
    samples = public(raw)
    files = list(journal.glob("*.json"))
    if len(files) != len(samples) * len(NAMES):
        raise ValueError("Incomplete ledger")
    results = []
    for i, r in enumerate(samples):
        for name in NAMES:
            path = journal / f"{name}-{i:03}.json"
            x = json.loads(path.read_bytes())
            body = json.dumps(
                payload(name, r["prompt"]), ensure_ascii=False, separators=(",", ":")
            ).encode()
            if (
                x["id"] != r["id"]
                or x["sha"] != digest(body)
                or body != path.with_suffix(".body").read_bytes()
                or x["status"] != "ok"
                or x["http"] != 200
            ):
                raise ValueError(path.name)
            target = SLUG[name] if name == "luna" else SLUG[name] + "-" + REV[name]
            if x["version"] != target:
                raise ValueError("Wrong version")
            u = x["usage"]
            cost, hold = parse(name, x)
            if cost != D(x["cost"]) or hold != D(x["hold"]):
                raise ValueError("Price mismatch")
            cache = u.get("input_tokens_details", {})
            p = x["probs"]
            if (
                len(p) != 3
                or not all(0 <= v <= 1 for v in p)
                or abs(sum(p) - 1) > 0.061
            ):
                raise ValueError("bad probabilities")
            results.append(
                dict(
                    dataset=r["dataset"],
                    id=r["id"],
                    router=name,
                    version=target,
                    lookup=p[0],
                    single=p[1],
                    multi=p[2],
                    choice=x["difficulty"],
                    direct=x["route"],
                    ms=x["ms"],
                    input_tokens=u["input_tokens"],
                    output_tokens=u["output_tokens"],
                    cache_read=cache.get("cached_tokens", ""),
                    cache_write=cache.get("cache_write_tokens", ""),
                    usd=str(cost),
                    request_sha256=x["sha"],
                )
            )
    dump("api.csv", results)
    usage = []
    for name, ds in product(NAMES, ["FinQA", "TAT-QA"]):
        g = [x for x in results if x["router"] == name and x["dataset"] == ds]
        usage.append(
            dict(
                router=name,
                dataset=ds,
                version=g[0]["version"],
                n=len(g),
                ms_median=median(x["ms"] for x in g),
                input_tokens=sum(x["input_tokens"] for x in g),
                output_tokens=sum(x["output_tokens"] for x in g),
                usd=str(sum(D(x["usd"]) for x in g)),
            )
        )
    dump("usage.csv", usage)
    print(len(results), sum(D(r["usd"]) for r in results))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("raw", type=Path)
    p.add_argument("journal", type=Path)
    a = p.parse_args()
    audit(a.raw, a.journal)

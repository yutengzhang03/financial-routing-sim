"""Offline planning only. Token estimates are from previous billed usage, not a quote."""

from statistics import fmean
from math import ceil
from .common import dump, read

# Snapshot from the public OpenRouter decisions catalog and the OpenAI Luna model card.
# (input USD per million, previous 427-turn input tokens). No cache discounts.
PRICES = {
    "typesafe/jev-1.14": (0.042, 984615),
    "perplexity/pplx-decider-v1.2": (0.020, 636157),
    "perplexity/pplx-decider-flash-v1.2": (0.010, 636157),
    "nvidia/nemotron-3.5-decision-8b": (0.042, 1201107),
    "baseten/joey-1": (0.010, 651529),
    "nace-ai/drex-max-finance": (0.060, 636157),
    "gpt-6-luna": (0.10, 615491),
}


def main():
    items = read("items.csv")
    base = [r for r in items if r["dataset"] == "ConvFinQA"]
    assert len(base) == 427
    reference = fmean(int(r["M_prompt"]) for r in base)
    rows = []
    for name, (price, old) in PRICES.items():
        for ds in ("FinQA", "TAT-QA"):
            for part in ("eval", "reserve"):
                g = [r for r in items if r["part"] == part and r["dataset"] == ds]
                # Estimate fixed overhead using old billed usage minus the W3 input length proxy.
                estimate = sum(int(r["M_prompt"]) for r in g) + len(g) * max(
                    0, old / 427 - reference
                )
                rows.append(
                    dict(
                        model=name,
                        dataset=ds,
                        part=part,
                        calls=len(g),
                        usd_per_million=price,
                        approx_input=ceil(estimate),
                        usd=price * ceil(estimate) / 1e6,
                        historical_usd=price * len(g) * old / 427 / 1e6,
                    )
                )
    dump("budget.csv", rows)
    for part in ("eval", "reserve"):
        g = [x for x in rows if x["part"] == part]
        print(
            part,
            sum(i["calls"] for i in g),
            sum(i["usd"] for i in g),
            sum(i["historical_usd"] for i in g),
        )


if __name__ == "__main__":
    main()

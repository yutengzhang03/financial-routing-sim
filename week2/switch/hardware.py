"""GPU allocation and capacity metadata used by both replay servers."""

from week2.baseline.day4 import LAYOUT, SETTINGS
from week2.baseline.replay import profiles
from week2.batching import (
    DEFAULT_CAPS,
    REFERENCE_CONTEXT,
    RESERVE_CONTEXT,
    STEP_SECONDS,
    decode_time,
    memory_limit,
)


def allocation(cards):
    if (
        type(cards) not in (tuple, list)
        or len(cards) != 3
        or any(type(n) is not int or n < 0 for n in cards)
        or sum(cards) != 48
        or cards[0] % 4
    ):
        raise ValueError("共需分配 48 张卡，大模型每 4 张卡组成一个副本。")
    return dict(H=cards[0] // 4, M=cards[1], L=cards[2])


def model_table(layout=LAYOUT):
    rows = []
    for tier, profile in profiles().items():
        cap = DEFAULT_CAPS["HML".index(tier)]
        budget = SETTINGS["models"][tier]

        def thinking(role):
            return budget["roles"][role]

        rows.append(
            dict(
                name=budget["name"],
                cards=profile["gpus"] * layout[tier],
                replicas=layout[tier],
                prefill=round(profile["prefill_tokens_per_second"]),
                decode=[
                    round(b / decode_time(tier, b, REFERENCE_CONTEXT)) for b in (1, cap)
                ],
                limit=cap,
                memory_limit=memory_limit(tier),
                reserve=RESERVE_CONTEXT,
                step_ms=round(STEP_SECONDS * 1000),
                kv=profile["kv_budget_bytes"] // 2**30,
                low=thinking("light"),
                high=thinking("review"),
            )
        )
    return rows

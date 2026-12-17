"""First-order interference from inserting a request in a continuous batch."""

from itertools import islice
from week2.batching import decode_time


def impact(model, replica, limit, *, prompt, new_tokens, prefill):
    # Estimate who will share a decode batch at admission. Use public estimates
    # less progress only. No hidden completion length, EOS or future arrivals.
    peers = [
        (
            max(1, c.estimated_tokens - 1 - max(0, c.generated - 1)),
            c.prompt + c.generated,
        )
        for c in replica.active
        if c.end is None
    ]
    # Coalesce simultaneous completions. If full, the earliest remaining peer
    # must finish before insertion. Older queued requests get the slots first.
    peers.extend(
        (max(1, c.estimated_tokens - 1), c.prompt)
        for c in islice(replica.waiting, limit - 1)
    )
    if len(peers) >= limit:
        peers.sort(reverse=True)
        peers = peers[: limit - 1]
    n = len(peers)
    if not n:
        return 0.0
    avg = sum(x[1] for x in peers) / n
    old = decode_time(model, n, avg)
    new = decode_time(model, n + 1, (n * avg + prompt) / (n + 1))
    overlap = sum(min(rem, max(0, new_tokens - 1)) for rem, _ in peers)
    return n * prefill + max(0, new - old) * overlap

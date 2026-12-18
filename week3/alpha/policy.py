"""Shared by the offline comparison and the interactive W3 clock."""

from week2.predict.engine import ACTIONS

DYNAMIC = ("boost", "guard", "ramp")


def ramp(peers):
    # Most populated candidate replica, excluding the incoming request.
    return max(0.0, min(1.0, (peers - 1) / 2))


def weight(policy, peers, full, cached, extra_wait, occupancy):
    if policy == "double":
        return 2.0
    if policy == "boost":
        # Emphasize interference while there is headroom to move work.
        # At saturation the baseline weight is restored.
        u = min(1.0, occupancy)
        return (1.0 if cached else ramp(peers)) * (1.0 + 4 * u * (1 - u))
    if policy == "ramp":
        return ramp(peers) * (0.25 if full else 1.0)
    if policy == "guard":
        if extra_wait:
            return 0.0
        return 1.0 if cached else ramp(peers)
    raise ValueError(policy)


def choose_dynamic(policy, limits, viable, first, retry, detail):
    """Select once using only the current candidate replicas and predicted costs."""
    effects = detail["effects"]
    values = [(p.expected(first, retry), -p.p_final, p) for p in viable]
    best = min(values, key=lambda v: v[:2])[2]

    def pick(a):
        return min(values, key=lambda v: (v[0] + a * effects[v[2].first], v[1]))[2]

    models = {ACTIONS[p.first].model for p in viable}
    peers = max(detail[m][0].load() for m in models)
    full = all(detail[m][1] > 0 for m in models)
    cached = any(detail[p.first][1] > 0 for p in viable)
    fixed = pick(1.0)
    extra = detail[fixed.first][2] > detail[best.first][2] + 1e-12
    occupancy = max(detail[m][0].load() / limits[m] for m in models)
    a = weight(policy, peers, full, cached, extra, occupancy)
    result = best if a == 0 else fixed if a == 1 else pick(a)
    return result, a, extra, result.first != fixed.first

"""GPU SKU specifications and explicit simulation assumptions. See GPU_PRESETS.md."""

from dataclasses import dataclass
from copy import deepcopy


@dataclass(frozen=True)
class Device:
    memory: int  # nominal decimal GB per GPU
    bandwidth: float | None  # vendor GB/s, never treated as measured token throughput
    prefill: float  # assumed relative to the W3 H100 SXM reference
    # Each tuple is (GPUs per replica, concurrency cap, GiB of KV per GPU).
    sizing: tuple = ((4, 24, 16), (1, 32, 18), (1, 48, 32))


LARGE = ((4, 32, 24), (1, 40, 24), (1, 56, 40))
XL = ((4, 40, 32), (1, 48, 32), (1, 64, 48))
SMALL = ((8, 12, 7), (2, 20, 7), (1, 32, 16))
# Keep the original public names and file identifiers for old plans.
DEVICES = {
    "H100 SXM": Device(80, 3350, 1),
    "H200 SXM": Device(141, 4800, 1.05, LARGE),
    "A100 SXM": Device(80, 2039, 0.40, ((4, 16, 16), (1, 24, 18), (1, 32, 32))),
    "B200": Device(180, 8000, 1.70, XL),
    "B300": Device(288, 8000, 1.90, XL),
    "H100 NVL": Device(94, 3900, 0.85),
    "H800 PCIe": Device(80, 2000, 0.68),
    "H800 NVL": Device(94, 3900, 0.78),
    "A100 PCIe": Device(80, 1935, 0.35, ((4, 16, 16), (1, 24, 18), (1, 32, 32))),
    "A100 SXM 40GB": Device(40, 1555, 0.32, SMALL),
    "L40S": Device(48, 864, 0.29, ((8, 12, 10), (2, 20, 12), (1, 32, 20))),
    "L4": Device(24, 300, 0.095, ((16, 3, 2), (4, 4, 2), (1, 8, 5))),
    "MI300X": Device(192, 5300, 1.10, LARGE),
    "MI325X": Device(256, 6000, 1.20, LARGE),
    "自定义": Device(80, None, 1),
}
GPUS = {k: d.memory for k, d in DEVICES.items()}


def preset(name, base):
    d = DEVICES[name]
    pools = deepcopy(base)
    if name == "H100 SXM":
        return pools
    for i, m in enumerate("HML"):
        p = pools[m]
        p["cards"] = 0
        if d.bandwidth is None:
            p["source"] = "自定义 · 待校准"
            continue
        n, limit, kv = d.sizing[i]
        # Sublinear scaling and extra communication penalty for larger TP groups.
        extra = n / p["size"]
        comm = extra ** (-0.35)
        p.update(
            size=n,
            limit=limit,
            kv=kv,
            prefill=round(p["prefill"] * d.prefill * comm),
            decode=round(p["decode"] * (d.bandwidth / 3350) ** 0.75 * comm, 2),
            source="卡型估算 · 非实测",
            curve=[],
        )
    return pools


def catalogue(base):
    return {
        k: dict(bandwidth=d.bandwidth, pools=preset(k, base))
        for k, d in DEVICES.items()
    }

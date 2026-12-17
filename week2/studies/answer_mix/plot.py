"""Plot paired high-concurrency and sustained demand, separately."""

import csv
from statistics import mean
from week2.switch.plot import plt, PercentFormatter
from .experiment import OUT

with (OUT / "closed.csv").open() as f:
    closed = list(csv.DictReader(f))
with (OUT / "open.csv").open() as f:
    opened = list(csv.DictReader(f))


def values(key, fixed):
    rows = closed if fixed else opened
    scenarios = (
        [
            ("36/9/3", "0", 800),
            ("36/9/3", "1", 800),
            ("36/10/2", "1", 800),
            ("36/11/1", "1", 800),
        ]
        if fixed
        else [("36/10/2", "1", n) for n in [750, 800, 825, 850]]
    )
    result = []
    for gpu, rev, n in scenarios:
        batch = [
            float(r[key])
            for r in rows
            if int(r["users"]) == n and r["cards"] == gpu and r["revised"] == rev
        ]
        assert len(batch) == 5
        result.append(mean(batch))
    return result


fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.8))
fig.subplots_adjust(left=0.062, right=0.98, top=0.77, bottom=0.31, wspace=0.19)
for i, ax in enumerate(axes):
    fixed = i == 0
    ax.set_title(
        [
            "固定 800 项并发，比较解题率和配卡",
            "持续请求，固定新解题率和 36 / 10 / 2 卡",
        ][i],
        loc="left",
        pad=13,
        weight="bold",
        fontsize=13,
    )
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.spines["bottom"].set_color("#dde6ed")
    if fixed:
        ax.axvspan(1.53, 2.47, color="#e9f6f4", zorder=-1)
    ax.set_axisbelow(True)
    ax.grid(axis="y", color="#dae5ec")
    ax.tick_params(length=0, pad=7)
    for j, (m, name, color) in enumerate(
        zip("HML", ("大模型", "中模型", "小模型"), ("#8166c9", "#317abc", "#07836d"))
    ):
        series = values(m, fixed)
        bars = ax.bar(
            [k + (j - 1) * 0.28 for k in range(4)],
            series,
            width=0.25,
            color=color,
            label=name,
        )
        ax.bar_label(
            bars,
            labels=[f"{v:.0%}" for v in series],
            padding=3,
            fontsize=9,
            color="#1b374e",
        )
    ax.set_ylim(0, 1.14)
    if fixed:
        labels = [
            f"{s}\n{c}\n{t:.2f} 项/秒"
            for s, c, t in zip(
                ["旧假设", "新假设", "当前默认", "新假设"],
                ["36 / 9 / 3", "36 / 9 / 3", "36 / 10 / 2", "36 / 11 / 1"],
                values("throughput", True),
            )
        ]
    else:
        labels = [
            f"{n/60:.2f} 项/秒\n{r:+.2f} 条/分"
            for n, r in zip((750, 800, 825, 850), values("drift", False))
        ]
    ax.set_xticks(range(4), labels, fontsize=10)
    ax.yaxis.set_major_formatter(PercentFormatter(1, 0))
fig.legend(
    *axes[0].get_legend_handles_labels(),
    loc="upper center",
    ncol=3,
    frameon=False,
    fontsize=12,
)
fig.text(
    0.062,
    0.12,
    "左图完成一项即补入一项，标注任务吞吐。右图标注持续请求下的排队增速。每秒 14.17 项时，三池接近满载但队列持续增长。",
    fontsize=10.6,
)
fig.text(
    0.062,
    0.054,
    "柱高为并发槽占用率，五个种子均值。左图压测 15 分钟，去掉前 3 分钟。右图持续 20 分钟，去掉前 5 分钟。",
    fontsize=10,
    color="#45617c",
)
fig.savefig(OUT / "comparison.png", dpi=130, facecolor="white")

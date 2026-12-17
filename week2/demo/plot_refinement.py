"""Rebuild the default-traffic comparison: python3 -m week2.demo.plot_refinement"""

import csv
from statistics import mean
from .tuning import OUT
from week2.switch.plot import plt, PercentFormatter

with (OUT / "refinement.csv").open() as f:
    samples = [r for r in csv.DictReader(f) if r["users"] == "800"]


def value(mode, k, group):
    b = [
        float(r[k]) for r in samples if r["mode"] == mode and int(r["refined"]) == group
    ]
    assert len(b) == 5
    return mean(b)


fig, (left, right) = plt.subplots(
    1, 2, figsize=(13, 5.5), gridspec_kw={"width_ratios": [1.05, 1]}
)
fig.subplots_adjust(left=0.068, right=0.973, bottom=0.225, top=0.755, wspace=0.24)
fig.text(
    0.062,
    0.91,
    "高流量（13.33 项/秒），减少大模型首答后的耗时与准确率",
    fontsize=18,
    weight="bold",
)
colors = ["#8468c2", "#3379b4", "#008579"]
for a, headline in [(left, "每个步骤的首答分配"), (right, "整题平均耗时与模拟准确率")]:
    a.spines[["left", "top", "right"]].set_visible(False)
    a.spines["bottom"].set_color("#d4dfe6")
    a.set_axisbelow(True)
    a.grid(axis="y", color="#d9e4ec")
    a.tick_params(length=0, pad=7)
    a.set_title(headline, loc="left", weight="bold", fontsize=13, pad=12)
for i in (0, 1):
    values = [value("paired", "share" + m, i) for m in "HML"]
    bars = left.bar(
        [j + (i - 0.5) * 0.36 for j in range(3)],
        values,
        0.33,
        color=colors,
        alpha=1 if i else 0.55,
    )
    left.bar_label(bars, labels=[f"{v:.1%}" for v in values], padding=3, fontsize=10)
left.set_ylim(0, 0.53)
left.set_xticks([0, 1, 2], ["大模型", "中模型", "小模型"])
left.yaxis.set_major_formatter(PercentFormatter(1, 0))
left.set_xlabel("浅色为上一版，深色为微调版", fontsize=10)
bars = right.bar(
    [0, 1],
    [value("paired", "latency", i) for i in (0, 1)],
    color=["#7390a7", "#007e71"],
    width=0.52,
)
right.set_xticks([0, 1], ["上一版", "微调版"])
right.set_ylim(0, 43)
right.set_ylabel("秒", rotation=0, labelpad=10)
right.bar_label(
    bars,
    labels=[
        f"{value('paired','latency',i):.2f} 秒\n{value('paired','accuracy',i):.2%}"
        for i in (0, 1)
    ],
    padding=5,
    fontsize=11,
)
fig.text(
    0.062,
    0.086,
    "36 / 10 / 2 卡，94% 本步门槛，3% 重新生成。五个种子分别持续提交 180 秒，全部任务跟踪至结束。",
    fontsize=10,
)
fig.text(
    0.062,
    0.033,
    "仅改变中小模型的解题率假设，预测与模拟作答同步更新。实际模型未测，结果为情景对照。",
    fontsize=10,
    color="#546879",
)
fig.savefig(OUT / "refinement.png", dpi=130, facecolor="white")

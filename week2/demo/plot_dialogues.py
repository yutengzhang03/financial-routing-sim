"""Render the conversation and classification checks."""

import csv
from pathlib import Path
from week2.switch.plot import plt, PercentFormatter

root = Path(__file__).with_name("results")
with (root / "dialogues.csv").open() as f:
    rows = [
        r
        for r in csv.DictReader(f)
        if r["seconds"] == "180" and r["reliability"] == "0.9"
    ]


def total(col, source="1"):
    return sum(int(r[col]) for r in rows if r["synthetic"] == source)


fig, (a, b) = plt.subplots(
    1, 2, figsize=(13.3, 5.6), gridspec_kw={"width_ratios": [1.25, 1]}
)
fig.subplots_adjust(left=0.065, right=0.96, top=0.75, bottom=0.26, wspace=0.33)
fig.text(0.055, 0.90, "用户追问的难度如何变化？", fontsize=19, weight="bold")
fig.text(
    0.055,
    0.837,
    f"高流量（13.33 项/秒），五组配对种子，累计 {total('tasks'):,} 段模拟对话、{total('steps'):,} 轮。",
    fontsize=11,
    color="#526b80",
)
a.set_title("相邻两轮的难度变化", loc="left", pad=11, weight="bold")
a.set_axisbelow(True)
a.grid(axis="y", color="#e2e9ef")
a.spines[["left", "right", "top"]].set_visible(False)
a.spines["bottom"].set_color("#c5d3dc")
a.tick_params(length=0, pad=7)
for i, (source, label, col) in enumerate(
    [("0", "原题回放", "#8ba7bd"), ("1", "用户对话", "#038b7d")]
):
    vals = [
        total(k, source) / (total("steps", source) - total("tasks", source))
        for k in ("up", "same", "down")
    ]
    bars = a.bar(
        [k + (i - 0.5) * 0.37 for k in range(3)],
        vals,
        width=0.35,
        color=col,
        label=label,
    )
    a.bar_label(bars, labels=[f"{x:.1%}" for x in vals], padding=4, fontsize=11)
a.set_xticks(range(3), ["变难", "持平", "变简单"])
a.set_ylim(0, 0.68)
a.yaxis.set_major_formatter(PercentFormatter(1, 0))
a.legend(
    loc="upper center", ncol=2, bbox_to_anchor=(0.5, -0.09), frameon=False, fontsize=10
)
b.set_title("模拟分类器给出的难度信号", loc="left", pad=10, weight="bold")
mat = [
    [total(f"true{i}_signal{j}") / total(k) for j in range(3)]
    for i, k in enumerate(("easy", "medium", "hard"))
]
b.imshow(mat, aspect="auto", cmap="GnBu", vmin=-0.1, vmax=1)
for i, row in enumerate(mat):
    for j, x in enumerate(row):
        b.text(
            j,
            i,
            f"{x:.2%}",
            ha="center",
            va="center",
            color="white" if i == j else "#224562",
            fontsize=13,
            weight="bold" if i == j else "normal",
        )
b.set_xticks(range(3), ["判为简单", "判为中等", "判为困难"])
b.set_yticks(range(3), ["简单", "中等", "困难"])
b.set_ylabel("模拟难度")
b.tick_params(length=0, pad=8)
b.spines[:].set_visible(False)
fig.text(
    0.055,
    0.048,
    "默认每轮简单 / 中等 / 困难概率为 55% / 35% / 10%。分类器按 90% / 5% / 5% 抽样，右表按行统计，重新生成不重复计数。",
    fontsize=10,
    color="#4b667b",
)
fig.savefig(root / "dialogues.png", dpi=125, facecolor="white")

"""Make the three dashboard figures from audit tables (Matplotlib, CJK font)."""

import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
from matplotlib import font_manager
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

from .experiment import OUT, USERS

font = Path("/System/Library/Fonts/STHeiti Light.ttc")
if font.exists():
    font_manager.fontManager.addfont(font)
    plt.rcParams["font.sans-serif"] = [font_manager.FontProperties(fname=font).get_name()]
else:
    plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC", "Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams.update(
    {
        "axes.unicode_minus": False,
        "font.size": 11,
        "text.color": "#19364b",
        "axes.labelcolor": "#435e73",
        "xtick.color": "#50697c",
        "ytick.color": "#50697c",
    }
)
with (OUT / "summary.csv").open() as f:
    data = {(r["suite"], r["policy"], int(r["users"])): r for r in csv.DictReader(f)}

ablation = [
    ("base", "entry", "固定两者", "#8797ad"),
    ("base", "entry_step", "只调思考", "#8860bf"),
    ("base", "model", "只换模型", "#cf702c"),
    ("base", "joint", "联合切换", "#008678"),
]
hardware = [
    ("solo", "H", "全大 48 卡", "#744eae"),
    ("solo", "M", "全中 48 卡", "#3374bd"),
    ("solo", "L", "全小 48 卡", "#c4822d"),
    ablation[-1],
]


def panel(ax, title, percent=False):
    ax.set_title(title, loc="left", fontsize=13, pad=10, color="#19364b")
    ax.spines[:].set_visible(False)
    ax.grid(axis="y", color="#dce5ea", lw=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0, pad=6)
    if percent:
        ax.set_ylim(0, 1.03)
        ax.yaxis.set_major_formatter(PercentFormatter(1, 0))


def series(ax, keys, metric):
    for suite, policy, name, color in keys:
        values = [float(data[suite, policy, n][metric]) for n in USERS]
        ax.plot(
            USERS,
            values,
            marker="o",
            markersize=4.2,
            lw=2.6 if policy == "joint" else 1.9,
            color=color,
            label=name,
        )
    ax.set_xticks([60, 600, 900, 1200, 1500, 1800, 2400])
    ax.set_xlabel("活跃用户数")


def save(fig, name, title, subtitle):
    fig.text(0.055, 0.943, title, fontsize=17, weight="bold")
    fig.text(0.055, 0.894, subtitle, fontsize=10, color="#576e80")
    fig.text(
        0.055,
        0.025,
        "ConvFinQA  120 段对话    /    5 个配对种子    /    观察 180 秒    /    每人平均每分钟 1 项任务    /    理论仿真",
        fontsize=9,
        color="#526a80",
    )
    fig.savefig(OUT / name, dpi=175, facecolor="white")
    plt.close(fig)


def draw():
    fig, axes = plt.subplots(2, 2, figsize=(12, 7.7))
    fig.subplots_adjust(left=0.075, bottom=0.12, top=0.78, right=0.968, hspace=0.65, wspace=0.21)
    for ax, (label, key, pct) in zip(
        axes.flat,
        [
            ("60 秒内按时正确率", "good_rate", True),
            ("正确吞吐（项 / 秒）", "goodput", False),
            ("已完成任务 P95（秒）", "p95_s", False),
            ("完成覆盖率", "coverage", True),
        ],
    ):
        panel(ax, label, pct)
        series(ax, ablation, key)
    fig.legend(
        *axes[0, 0].get_legend_handles_labels(),
        loc="upper center",
        bbox_to_anchor=(0.5, 0.875),
        ncol=4,
        frameon=False,
    )
    save(
        fig,
        "users.png",
        "同一批用户下，联合切换何时占优？",
        "首轮模型选择相同，分别开关后续换模型和逐步调档。按时正确率只统计已获得完整 60 秒期限的任务。",
    )

    fig, (a, b) = plt.subplots(1, 2, figsize=(12, 6.1))
    fig.subplots_adjust(left=0.073, bottom=0.16, top=0.78, right=0.97, wspace=0.22)
    panel(a, "同为 48 卡，60 秒内按时正确率", True)
    series(a, hardware, "good_rate")
    a.legend(frameon=False, loc="lower left", fontsize=9)
    panel(b, "联合切换减只换模型（百分点）")
    with (OUT / "ablation.csv").open() as f:
        rows = [
            r for r in csv.DictReader(f) if r["metric"] == "good_rate" and r["effect"] == "effort_at_dynamic"
        ]
    b.axhline(0, color="#526b82", ls="--", lw=1)
    for r in rows:
        x = int(r["users"])
        y, lo, hi = [100 * float(r[k]) for k in ("mean", "lo95", "hi95")]
        b.errorbar(
            x, y, yerr=[[y - lo], [hi - y]], fmt="o", capsize=4, color="#008678" if y > 0 else "#be5b34"
        )
    b.set_xticks([60, 600, 900, 1200, 1500, 1800, 2400])
    b.set_xlabel("活跃用户数")
    save(
        fig,
        "controls.png",
        "比较部署预算和升档的边际收益",
        "左图单模型使用全部 48 卡，联合方案为 32 / 12 / 4 卡。右图固定三池，误差线为配对差的 95% t 区间。",
    )

    fig, axes = plt.subplots(1, 2, figsize=(12, 6.1))
    fig.subplots_adjust(left=0.075, bottom=0.16, top=0.78, right=0.97, wspace=0.20)
    for ax, n in zip(axes, (900, 1500)):
        panel(ax, f"{n:,} 人 · 每秒 {n//60} 项任务")
        for suite, policy, name, color in ablation + hardware[:3]:
            r = data[suite, policy, n]
            x = float(r["mean_s"])
            y = float(r["accuracy"])
            coverage = float(r["coverage"])
            ax.scatter(x, y, s=280 * coverage + 20, color=color, alpha=0.9, edgecolors="white")
            align = "right" if x > 48 else "left"
            offset = -9 if x > 48 else 9
            ax.annotate(
                f"{name}  {coverage:.0%}",
                (x, y),
                xytext=(offset, {"L": -18, "entry": 6, "entry_step": -14 if n == 1500 else 2}.get(policy, 2)),
                textcoords="offset points",
                ha=align,
                fontsize=9,
            )
        ax.set(xlim=(0, 118), ylim=(0.48, 1.03), xlabel="已完成任务平均时延（秒）")
        ax.yaxis.set_major_formatter(PercentFormatter(1, 0))
    save(
        fig,
        "tradeoff.png",
        "已完成任务的模拟准确率与平均时延",
        "纵轴为完成子集准确率。点旁百分比和面积反映完成覆盖率。覆盖率低时，样本选择会显著影响结果。",
    )

    with (OUT / "layout_summary.csv").open() as f:
        layouts = list(csv.DictReader(f))
    fig, (a, b) = plt.subplots(1, 2, figsize=(12, 6.1))
    fig.subplots_adjust(left=0.073, bottom=0.16, top=0.78, right=0.97, wspace=0.22)
    panel(a, "联合切换 · 60 秒按时正确率", True)
    panel(b, "1,200 人 · 窗口结束时的排队调用数")
    labels = ["32/12/4", "28/16/4", "24/20/4", "24/16/8"]
    for label, color in zip(labels, ["#718195", "#008678", "#6a5eaa", "#d88635"]):
        ys = [float(r["good_rate"]) for r in layouts if r["cards"] == label]
        a.plot(USERS, ys, marker="o", ms=4, lw=2.2, label=label, color=color)
    a.set_xticks([60, 600, 900, 1200, 1500, 1800, 2400])
    a.set_xlabel("活跃用户数")
    a.legend(frameon=False, loc="lower left", fontsize=9)
    bottom = [0] * len(labels)
    for k, name, color in zip("HML", ["大模型", "中模型", "小模型"], ["#8974b8", "#3877b3", "#4aa88d"]):
        ns = [float(r["waiting_" + k]) for r in layouts if int(r["users"]) == 1200]
        b.bar(labels, ns, 0.6, bottom=bottom, color=color, label=name)
        bottom = [x + y for x, y in zip(bottom, ns)]
    for i, v in enumerate(bottom):
        b.text(i, v + 22, f"{v:,.0f}", ha="center", size=10)
    b.set_ylim(0, 1500)
    b.set_xlabel("大 / 中 / 小模型卡数")
    b.legend(loc="upper right", frameon=False, ncol=3, fontsize=9)
    save(
        fig,
        "layouts.png",
        "固定规则和用户流量，重新分配 48 张卡",
        "三池均启用。各组沿用相同题目、到达时刻与抽样，右图只计排队调用，运行中的请求另计。",
    )


if __name__ == "__main__":
    draw()

"""Make the dashboard figures from audit tables (Matplotlib, CJK font)."""

import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
from matplotlib import font_manager
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

from .experiment import OUT, USERS, METHODS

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
    DATA = {(r["policy"], int(r["users"])): r for r in csv.DictReader(f)}

LABELS = {
    "H": "固定强模型",
    "joint": "固定规则路由",
    "model": "只换模型",
    "entry_step": "只调思考",
    "task": "首轮定档",
    "cascade": "失败级联",
    "random": "随机路由",
}
COLORS = {
    "H": "#374f88",
    "joint": "#008679",
    "model": "#d1752b",
    "entry_step": "#9a73ad",
    "task": "#8098a9",
    "cascade": "#8098a9",
    "random": "#8098a9",
}


def clean(ax, title):
    ax.set_title(title, loc="left", fontsize=14, pad=14, color="#16384c")
    ax.spines[:].set_visible(False)
    ax.set_axisbelow(True)
    ax.tick_params(length=0, pad=6)


def save(fig, name):
    fig.savefig(OUT / name, dpi=200, facecolor="white")
    plt.close(fig)


def draw():
    fig, axes = plt.subplots(1, 2, figsize=(12, 5.1))
    fig.subplots_adjust(left=0.07, right=0.97, top=0.76, bottom=0.19, wspace=0.22)
    left, right = axes
    policies = ("H", "joint", "model", "entry_step", "random")
    clean(left, "平均端到端耗时（秒，对数轴）")
    clean(right, "每秒 15 项任务时的整项模拟准确率")
    for ax in axes:
        ax.grid(axis="y", color="#dce5ea", lw=0.8)
    for p in policies[:3]:
        left.plot([n / 60 for n in USERS], [float(DATA[p, n]["mean_s"]) for n in USERS],
                  color=COLORS[p], label=LABELS[p], lw=2.4, marker="o", markersize=4.5)
    left.set_xticks([1, 10, 15, 20, 25, 30, 40])
    left.set_xlabel("新任务流量（项/秒）")
    left.set_yscale("log")
    left.set_ylim(1.5, 1500)
    left.set_yticks([2, 5, 10, 30, 100, 300, 1000], ["2", "5", "10", "30", "100", "300", "1,000"])
    left.minorticks_off()
    values = [float(DATA[p, 900]["accuracy"]) for p in policies]
    bars = right.bar(range(len(policies)), values, color=[COLORS[p] for p in policies], width=0.67)
    right.bar_label(bars, labels=[f"{v:.2%}" for v in values], padding=4, fontsize=10)
    right.set_xticks(range(len(policies)), [LABELS[p] for p in policies], fontsize=10)
    right.set_ylim(0, 1.1)
    right.set_yticks([0, 0.25, 0.5, 0.75, 1])
    right.yaxis.set_major_formatter(PercentFormatter(1, 0))
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center", ncol=3, frameon=False, fontsize=12)
    fig.text(
        0.07,
        0.032,
        "36 / 9 / 3 张 H100    ·    180 秒持续提交，全部追踪至完成    ·    5 个种子均值",
        fontsize=10,
        color="#526a80",
    )
    save(fig, "users.png")

    fig, (a, b) = plt.subplots(1, 2, figsize=(12, 5.2))
    fig.subplots_adjust(left=0.14, right=0.97, top=0.84, bottom=0.12, wspace=0.19)
    for ax, key, title in ((a, "mean_s", "平均耗时（秒）"), (b, "accuracy", "模拟准确率")):
        clean(ax, title)
        ax.set_yticks(range(len(METHODS)), [LABELS[p] if ax == a else "" for p in METHODS])
        ax.set_ylim(len(METHODS) - 0.5, -0.5)
        ax.set_xticks([])
        ax.set_xlim(0, max(float(DATA[p,900]["mean_s_hi95"]) for p in METHODS)*1.25 if ax == a else 1.2)
        for i, policy in enumerate(METHODS):
            r = DATA[policy, 900]
            val = float(r[key])
            low, high = [float(r[key + suffix]) for suffix in ("_lo95", "_hi95")]
            ax.barh(i, val, height=0.49, color=COLORS[policy])
            ax.errorbar(val, i, xerr=[[val - low], [high - val]], fmt="none", ecolor="#173449", capsize=3)
            ax.text(
                high + (7 if ax == a else 0.02), i, f"{val:.2f}" if ax == a else f"{val:.2%}", va="center"
            )
    fig.text(
        0.14,
        0.027,
        "每秒 15 项任务   ·   GPU 固定 36 / 9 / 3   ·   横线为五个种子均值的 95% t 区间",
        color="#526a80",
        fontsize=10,
    )
    save(fig, "tradeoff.png")


if __name__ == "__main__":
    draw()

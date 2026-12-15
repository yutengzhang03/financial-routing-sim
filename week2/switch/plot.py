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
    "joint": "联合切换",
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
    for i, (ax, key, title) in enumerate(
        zip(axes, ("mean_s", "accuracy"), ("平均端到端耗时（秒，对数轴）", "模拟任务准确率"))
    ):
        clean(ax, title)
        ax.grid(axis="y", color="#dce5ea", lw=0.8)
        for p in ("H", "joint", "model", "entry_step"):
            ys = [float(DATA[p, n][key]) for n in USERS]
            ax.plot(
                USERS,
                ys,
                color=COLORS[p],
                label=LABELS[p],
                lw=2.6 if p in ("H", "joint") else 1.7,
                marker="o",
                markersize=4.5,
                ls="--" if p == "entry_step" else "-",
            )
        ax.set_xticks([60, 600, 900, 1200, 1500, 1800, 2400])
        ax.set_xlabel("活跃用户数")
        if i == 0:
            ax.set_yscale("log")
            ax.set_ylim(1.5, 1500)
            ax.set_yticks([2, 5, 10, 30, 100, 300, 1000], ["2", "5", "10", "30", "100", "300", "1,000"])
            ax.minorticks_off()
        else:
            ax.set_ylim(0.70, 1.01)
            ax.yaxis.set_major_formatter(PercentFormatter(1, 0))
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center", ncol=4, frameon=False, fontsize=12)
    fig.text(
        0.07,
        0.032,
        "28 / 16 / 4 张 H100    ·    180 秒持续提交，全部追踪至完成    ·    每人平均每分钟 1 项任务    ·    5 个种子均值",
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
        ax.set_xlim(0, 390 if ax == a else 1.2)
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
        "900 人   ·   每秒 15 项任务   ·   GPU 固定 28 / 16 / 4   ·   横线为五个种子均值的 95% t 区间",
        color="#526a80",
        fontsize=10,
    )
    save(fig, "tradeoff.png")


if __name__ == "__main__":
    draw()

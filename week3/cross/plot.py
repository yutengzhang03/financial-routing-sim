"""Regenerate publication figures from the frozen summary."""

from week2.switch.plot import plt
from .common import OUT, read, DATASETS
from .experiment import RATES
from matplotlib.ticker import PercentFormatter
import numpy as np

ink = "#102D44"
muted = "#536D82"
teal = "#00776D"
blue = "#4A79A5"
rust = "#B5622B"
colors = (blue, rust, teal)


def figure(title, note):
    f, axes = plt.subplots(1, 2, figsize=(13.6, 6.25))
    f.subplots_adjust(left=0.079, right=0.956, top=0.695, bottom=0.21, wspace=0.25)
    f.text(0.048, 0.89, title, size=20, color=ink, weight="bold")
    f.text(0.048, 0.812, note, size=11.5, color=muted)
    for ax in axes:
        ax.spines[:].set_visible(False)
        ax.grid(axis="y", color="#DBE6EC")
        ax.tick_params(length=0, pad=7, labelsize=10.2)
        ax.set_axisbelow(True)
    return (f, *axes)


def save(f, name, note):
    f.text(0.048, 0.054, note, size=10.8, color=muted)
    f.savefig(OUT / (name + ".png"), dpi=158, facecolor="white")
    plt.close(f)


def main():
    runs = {
        (x["dataset"], x["scenario"], float(x["rate"]), x["method"]): x
        for x in read("summary.csv")
    }

    def get(ds, rate, key, scenario="natural", policy="expected"):
        return float(runs[ds, scenario, rate, policy][key])

    f, a, b = figure(
        "同样的请求频率，三套题库会产生多少等待？",
        "48 张 H100 · 理想难度标签 · 单轮冷启动 · 各模型每次根据本题的 Token 数计算输入成本",
    )
    a.set_title(
        "期望完成策略的平均耗时（秒）", loc="left", pad=14, weight="bold", color=ink
    )
    b.set_title(
        "第 60、120、180 秒的排队请求数", loc="left", pad=14, weight="bold", color=ink
    )
    for ds, col in zip(DATASETS, colors):
        y = [get(ds, r, "seconds") for r in RATES]
        a.plot(RATES, y, "o-", color=col, lw=2.2, ms=6, label=ds)
        a.text(
            62, y[-1], f"{y[-1]:.2f}", va="center", color=col, weight="bold", size=11
        )
        z = [get(ds, 60, "q" + str(n)) for n in (60, 120, 180)]
        b.plot([60, 120, 180], z, "o-", lw=2.2, ms=6, color=col)
        b.text(
            184, z[-1], f"{z[-1]:.1f}", color=col, va="center", weight="bold", size=11
        )
    a.set(xlim=(5, 70), xticks=RATES, ylim=(0, 20), xlabel="每秒新问题数")
    b.set(
        xlim=(55, 206),
        xticks=[60, 120, 180],
        ylim=(-35, 850),
        xlabel="每秒 60 题，提交开始后的时间（秒）",
    )
    a.legend(loc="upper left", frameon=False)
    save(
        f,
        "pressure",
        "三套题库均回放相同的到达时刻，五个种子取平均。FinQA 和 ConvFinQA 在最高流量下持续积压，完成时间包含停止提交后的处理。",
    )
    f, a, b = figure(
        "控制题目计算量后，耗时差距缩小",
        "左图按原样本抽题。右图将单运算与复合运算各设为 50%，每个数据集使用同一难度顺序。",
    )
    for ax, scenario, title in [
        (a, "natural", "各题库原始样本"),
        (b, "matched", "统一计算难度分布"),
    ]:
        idx = np.arange(3)
        ax.set_title(title + " · 每秒 15 题", loc="left", pad=14, weight="bold")
        for j, (name, col, policy) in enumerate(
            zip(["期望完成", "集群边际延迟"], [blue, teal], ["expected", "cluster"])
        ):
            vals = [get(d, 15, "seconds", scenario, policy) for d in DATASETS]
            rects = ax.bar(
                idx + (j - 0.5) * 0.36, vals, width=0.33, label=name, color=col
            )
            ax.bar_label(rects, fmt="%.3f", padding=3, size=9.2, color=ink)
        ax.set(
            xticks=idx,
            xticklabels=DATASETS,
            ylim=(0, 6.5),
            ylabel="单题平均完成时间（秒）",
        )
    a.legend(loc="upper left", ncol=2, frameon=False)
    save(
        f,
        "matched",
        "对照使用真实输入长度，输出长度与解题率按既有仿真假设生成。计算难度来自标注，不能直接解释为执行模型的实际能力。",
    )


if __name__ == "__main__":
    main()

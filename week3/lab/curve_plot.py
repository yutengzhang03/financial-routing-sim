"""Presentation chart for the 15-dialogues/s condition."""

from .plots import plt, green, ink, muted, grid, copper, blue, OUT, names
from .curve_summary import read
from .router_curve import LEVELS, SIM, MEASURED
from matplotlib.ticker import PercentFormatter


def main():
    values = {
        (x["mode"], x["router"]): x for x in read("summary") if int(x["rate"]) == 900
    }

    def at(m, key, mode="native"):
        return float(values["native" if m == "sim100" else mode, m][key])

    f, axes = plt.subplots(
        2, 3, figsize=(15, 9), gridspec_kw={"height_ratios": [1, 1.27]}
    )
    f.subplots_adjust(
        left=0.139, right=0.956, top=0.787, bottom=0.121, wspace=0.26, hspace=0.66
    )
    f.text(
        0.046,
        0.92,
        "同一个期望调度器，换一种难度预测会怎样？",
        size=22,
        weight="bold",
        color=ink,
    )
    f.text(
        0.047,
        0.865,
        "每秒 15 段新对话，48 张 H100。每组取五次回放的均值，所有路由器的单次决策耗时统一为 8 毫秒。",
        size=12,
        color=muted,
    )
    f.text(0.047, 0.786, "模拟预测", size=13.5, weight="bold", color=green)
    f.text(0.047, 0.748, "按设定命中率", size=10, color=muted)
    f.text(0.047, 0.461, "真实预测回放", size=13.5, weight="bold", color=green)
    order = sorted(MEASURED, key=lambda m: at(m, "seconds"))
    for i, (key, title) in enumerate(
        [
            ("accuracy", "整段模拟准确率"),
            ("seconds", "平均系统耗时（秒）"),
            ("wait", "其中排队（秒）"),
        ]
    ):
        a, b = axes[:, i]
        a.set_title(title, loc="left", weight="bold", size=13.5, pad=14, color=ink)
        for ax in (a, b):
            ax.spines[:].set_visible(False)
            ax.tick_params(length=0, pad=6, labelsize=10.4)
            ax.set_axisbelow(True)
        a.grid(axis="y", color=grid)
        a.set_xticks(LEVELS, [f"{l}%" for l in LEVELS])
        a.margins(x=0.06, y=0.14)
        for mode, color, marker, label in [
            ("hard", copper, "s--", "只用预测类别"),
            ("native", green, "o-", "使用难度概率分布"),
        ]:
            a.plot(
                LEVELS,
                [at(m, key, mode) for m in SIM],
                marker,
                label=label,
                color=color,
                lw=2,
                ms=6,
            )
        b.grid(axis="x", color=grid)
        b.set_yticks(range(len(order)), [names[m] if i == 0 else "" for m in order])
        b.set_ylim(len(order) - 0.5, -0.5)
        b.set_xlim(*[(0.84, 0.94), (0, 83), (0, 30)][i])
        for j, m in enumerate(order):
            v = at(m, key)
            color = green if m == "decider12" else blue
            b.hlines(j, b.get_xlim()[0], v, color=color, alpha=0.32, lw=2.8)
            b.plot(v, j, "o", color=color, ms=6.5)
            b.annotate(
                format(v, [".2%", ".2f", ".3f"][i]),
                (v, j),
                xytext=(8, 0),
                textcoords="offset points",
                va="center",
                fontsize=10.1,
                color=color,
                weight="bold",
            )
        if not i:
            a.yaxis.set_major_formatter(PercentFormatter(1, 0))
            b.xaxis.set_major_formatter(PercentFormatter(1, 0))
            b.set_xticks([0.84, 0.86, 0.88, 0.90, 0.92])
    f.legend(
        *axes[0, 0].get_legend_handles_labels(),
        frameon=False,
        ncol=2,
        loc="upper right",
        bbox_to_anchor=(0.965, 0.907),
        fontsize=11,
    )
    f.text(
        0.047,
        0.037,
        "下排按平均耗时排序，使用八种路由器已保存的输出。答题结果和集群时间来自仿真，排队已包含在系统耗时中。",
        size=11,
        color=muted,
    )
    f.savefig(OUT / "curve.png", dpi=145, facecolor="white")
    plt.close(f)


if __name__ == "__main__":
    main()

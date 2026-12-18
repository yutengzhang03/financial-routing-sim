"""Scheduling and local regret, keeping the two denominators distinct."""

from .plots import plt, ink, green, muted, grid, copper, blue, OUT
from .ideal_summary import read
from .ideal import METHODS


def main():
    runs = read("summary")
    reg = read("regret")
    names = ["随机模型", "最短队列", "最低负载", "期望耗时", "集群感知", "预知输出长度"]
    colors = ["#9FB1BF", "#819BAF", blue, green, "#259D92", "#586687"]
    fig, axes = plt.subplots(2, 2, figsize=(14, 8.6))
    fig.subplots_adjust(
        left=0.113, right=0.95, bottom=0.13, top=0.78, wspace=0.35, hspace=0.6
    )
    fig.text(
        0.048,
        0.91,
        "已知每轮难度后，调度策略还能省多少时间？",
        size=21,
        color=ink,
        weight="bold",
    )
    fig.text(
        0.048,
        0.851,
        "上排按整段对话统计，每秒发起 15 段。下排按单轮统计，覆盖三档流量，每档抽取 100 个决策点。",
        size=12,
        color=muted,
    )
    titles = [
        "平均系统耗时（秒）",
        "其中，平均累计排队（秒）",
        "期望路由选中当轮最快方案的比例",
        "期望路由比当轮最快方案多用的时间（毫秒）",
    ]
    for idx, ax in enumerate(axes.flat):
        ax.spines[:].set_visible(False)
        ax.set_axisbelow(True)
        ax.tick_params(length=0, pad=6, labelsize=10)
        ax.grid(axis="x", color=grid)
        ax.set_title(titles[idx], loc="left", pad=13, size=13, color=ink, weight="bold")
        if idx < 2:
            key = ("seconds", "wait")[idx]
            d = {x["method"]: float(x[key]) for x in runs if int(x["rate"]) == 900}
            vals = [d[k] for k in METHODS]
            bars = ax.barh(names, vals, color=colors, height=0.66)
            ax.set_xlim(0, max(vals) * 1.16)
            ax.bar_label(bars, fmt="%.2f", padding=4, color=ink, fontsize=10.5)
        else:
            d = {
                x["difficulty"]: x
                for x in reg
                if x["method"] == "expected" and x["rate"] == "0"
            }
            cats = ["0", "1", "2", "all"]
            labels = [
                k + "（" + d[t]["n"] + " 轮）"
                for k, t in zip(["简单", "中等", "困难", "合计"], cats)
            ]
            key, scale, fmt = (
                ("hit", 100, "%.1f%%") if idx == 2 else ("regret", 1000, "%.1f")
            )
            vals = [float(d[k][key]) * scale for k in cats]
            bars = ax.barh(labels, vals, color=[blue, blue, blue, green], height=0.57)
            ax.set_xlim(0, max(vals) * 1.21)
            if idx == 2:
                ax.set_xticks([0, 25, 50, 75, 100])
            ax.bar_label(bars, fmt=fmt, padding=5, color=ink, fontsize=11)
        ax.invert_yaxis()
    fig.text(
        0.05,
        0.043,
        "每轮从同一集群状态遍历可行的模型与思考档位，后续沿用原策略。困难轮只有大模型两档可选。整场全局最优尚未求得。",
        size=10.5,
        color=muted,
    )
    fig.savefig(OUT / "ideal.png", dpi=155, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    main()

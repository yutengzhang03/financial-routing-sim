"""Rebuild the comparison shown in the W2 simulation dashboard."""

from pathlib import Path
from statistics import mean
import csv
from week2.switch.plot import plt

OUT = Path(__file__).with_name("results")


def main():
    with (OUT / "steady.csv").open() as f:
        rows = list(csv.DictReader(f))

    def avg(opt, key):
        return mean(float(r[key]) for r in rows if int(r["optimized"]) == opt)

    fig, (a, b) = plt.subplots(
        1, 2, figsize=(12, 4.9), gridspec_kw={"width_ratios": [4, 6]}
    )
    fig.subplots_adjust(top=0.695, bottom=0.20, left=0.065, right=0.97, wspace=0.22)
    fig.text(
        0.044,
        0.895,
        "高流量（13.33 项/秒）   /   中小模型分担更多高档请求",
        weight="bold",
        size=18,
    )
    fig.text(
        0.044,
        0.815,
        "36 / 10 / 2 卡    ·    首答门槛 94%    ·    3 组配对仿真，每组 60 分钟    ·    解题率与思考预算为情景假设",
        color="#61758e",
    )
    for ax in (a, b):
        ax.set_axisbelow(True)
        ax.spines[:].set_visible(False)
        ax.grid(axis="y", color="#e1e9ef")
        ax.tick_params(length=0, pad=6)
    for opt, color, label in [(0, "#aabed3", "调整前"), (1, "#7354d4", "调整后")]:
        bars = a.bar(
            [i + 0.19 * (2 * opt - 1) for i in range(3)],
            [avg(opt, "purple" + m) for m in "HML"],
            0.36,
            color=color,
            label=label,
        )
        a.bar_label(bars, fmt="%.1f", padding=4, size=10)
    a.set(
        xticks=range(3),
        xticklabels=["大模型", "中模型", "小模型"],
        ylim=(0, 155),
        yticks=[0, 40, 80, 120],
    )
    a.set_title("同时运行的高档首答数  /  个", loc="left", size=12, pad=13)
    a.legend(frameon=False)
    for k, label, color in [
        ("last", "近 60 秒", "#1c998a"),
        ("cum", "启动至今", "#7354d4"),
    ]:
        b.plot(
            range(1, 61),
            [avg(1, k + str(i * 60)) for i in range(1, 61)],
            label=label,
            lw=2,
            color=color,
        )
    b.set(xlim=(0, 60), ylim=(10, 50), yticks=[10, 20, 30, 40, 50])
    b.legend(ncol=2, frameon=False, loc="lower right")
    b.set_title("调整后已完成任务的平均耗时  /  秒", loc="left", size=12, pad=13)
    fig.text(
        0.065,
        0.05,
        "左图按占用时间统计，剔除前 10 分钟。右图从冷启动开始，横轴为模拟分钟，耗时包含排队和重新生成。",
        color="#61758e",
        size=10,
    )
    fig.savefig(OUT / "effort.png", dpi=145)
    plt.close(fig)


if __name__ == "__main__":
    main()

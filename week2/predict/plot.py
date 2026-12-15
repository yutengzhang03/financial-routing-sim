"""Regenerate W2 predictive figures using the same fonts and style as the rule brief."""

from week2.switch.plot import DATA, clean, plt, PercentFormatter
from .experiment import OUT, USERS, TARGETS, read

rows = {(r["mode"], int(r["users"]), float(r["target"])): r for r in read(OUT / "summary.csv")}
colors = {"H": "#344f84", "joint": "#bc7042", "predict": "#008477", "ideal": "#8860ba"}
labels = {"H": "固定强模型", "joint": "规则联合", "predict": "模拟概率", "ideal": "理想概率"}


def finish(fig, name, caption):
    fig.text(0.065, 0.025, caption, fontsize=10, color="#4e6981")
    fig.savefig(OUT / name, dpi=190, facecolor="white")
    plt.close(fig)


def draw():
    fig, axes = plt.subplots(1, 2, figsize=(12, 5.15))
    fig.subplots_adjust(left=0.065, right=0.97, bottom=0.19, top=0.76, wspace=0.22)
    for axis, key, title in zip(
        axes, ("mean_s", "accuracy"), ("平均任务耗时（秒，对数轴）", "模拟任务准确率")
    ):
        clean(axis, title)
        axis.grid(axis="y", color="#dae5ec")
        for p in labels:
            values = [float((DATA[p, n] if p in ("H", "joint") else rows[p, n, 0.95])[key]) for n in USERS]
            axis.plot(
                USERS,
                values,
                marker="o",
                ms=4,
                lw=2.1,
                ls="--" if p == "ideal" else "-",
                color=colors[p],
                label=labels[p],
            )
        axis.set_xticks([60, 600, 900, 1200, 1500, 1800, 2400])
        axis.set_xlabel("活跃用户数")
        if key == "mean_s":
            axis.set_yscale("log")
            axis.set_ylim(3, 1600)
            axis.set_yticks([5, 10, 30, 100, 300, 1000], ["5", "10", "30", "100", "300", "1,000"])
            axis.minorticks_off()
        else:
            axis.set_ylim(0.92, 0.98)
            axis.yaxis.set_major_formatter(PercentFormatter(1, 0))
    fig.legend(*axes[0].get_legend_handles_labels(), loc="upper center", ncol=4, frameon=False, fontsize=12)
    finish(
        fig,
        "prediction.png",
        "同一批任务，28 / 16 / 4 张卡。两种预测策略使用 95% 单步门槛。曲线取五个种子的平均值。",
    )

    fig, (a, b) = plt.subplots(1, 2, figsize=(12, 5.1))
    fig.subplots_adjust(left=0.068, right=0.97, bottom=0.19, top=0.8, wspace=0.25)
    clean(a, "900 人 · 单步门槛与整项准确率")
    clean(b, "900 人 · 任务质量与时间的取舍")
    for p in ("predict", "ideal"):
        points = [rows[p, 900, t] for t in TARGETS]
        quality = [float(r["accuracy"]) for r in points]
        times = [float(r["mean_s"]) for r in points]
        a.plot(TARGETS, quality, color=colors[p], marker="o", ms=4, label=labels[p])
        b.plot(times, quality, color=colors[p], marker="o", ms=4, label=labels[p])
    for ax in (a, b):
        ax.set_ylim(0.885, 1.0)
        ax.grid(axis="y", color="#dae5ec")
        ax.yaxis.set_major_formatter(PercentFormatter(1, 0))
        ax.axhline(0.95, color="#72899c", ls="--", lw=1)
    a.plot([0.90, 0.99], [0.90, 0.99], color="#8da5b4", lw=0.8, ls=":")
    a.set_xticks([0.9, 0.92, 0.94, 0.96, 0.98, 0.99])
    a.xaxis.set_major_formatter(PercentFormatter(1, 0))
    a.set_xlabel("单步成功率门槛")
    b.set_xscale("log")
    b.set_xticks([2, 5, 10, 20, 50, 100, 200, 500], ["2", "5", "10", "20", "50", "100", "200", "500"])
    b.minorticks_off()
    b.set_xlabel("平均任务耗时（秒，对数轴）")
    fig.legend(*a.get_legend_handles_labels(), loc="upper center", ncol=2, frameon=False)
    finish(
        fig,
        "frontier.png",
        "每条曲线含 14 档门槛，虚线为 95% 任务准确率示例。理想组掌握当前模拟概率，仍需预测队列与缓存。",
    )


if __name__ == "__main__":
    draw()

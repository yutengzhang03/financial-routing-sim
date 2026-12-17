"""Offline comparison of fixed-decision forecasts and rerouted workloads."""

from .plots import plt, ink, green, muted, grid, copper, read, OUT
from .queue_study import WEIGHTS, RATES


def main():
    scores = [r for r in read("decode_scores.csv") if r["router"] == "all"]
    rows = [
        r
        for r in read("decode_summary.csv")
        if r["router"] == "all"
        and r["reference"] == "queue_only"
        and r["mode"] == "runs"
    ]
    f, axes = plt.subplots(2, 2, figsize=(13.5, 8.5))
    f.subplots_adjust(
        left=0.079, right=0.958, top=0.792, bottom=0.146, wspace=0.23, hspace=0.59
    )
    f.text(
        0.05,
        0.92,
        "Decode 时间校准对预测与调度的影响",
        size=21,
        color=ink,
        weight="bold",
    )
    f.text(
        0.05,
        0.86,
        "四种路由器等权，五个随机种子。上排固定原路由选择，下排允许校准后的预测改变模型与思考档位。",
        size=12,
        color=muted,
    )
    for ax in axes.flat:
        ax.spines[:].set_visible(False)
        ax.set_axisbelow(True)
        ax.tick_params(length=0, pad=6, labelsize=10)
        ax.grid(axis="y", color=grid)
    for j, series in enumerate(
        [("raw", "fitted", "actual"), ("raw_mae", "fitted_mae")]
    ):
        ax = axes[0, j]
        ax.set_title(
            ["每段首答累计生成时间（秒）", "单轮生成时间的平均绝对误差（秒）"][j],
            loc="left",
            pad=12,
            color=ink,
            weight="bold",
        )
        for idx, k in enumerate(series):
            x = [b + 0.235 * (idx - (len(series) - 1) / 2) for b in range(2)]
            vals = [float(r[k]) for r in scores]
            bars = ax.bar(
                x,
                vals,
                0.212,
                color=[muted, green, "#C77B3C"][idx],
                label=["原预测", "校准后", "仿真实际"][idx],
            )
            ax.bar_label(bars, fmt="%.2f", padding=3, color=ink, fontsize=10)
        ax.set_ylim(0, [48, 4.5][j])
        ax.set_xticks([0, 1], ["13.33 段/秒", "15 段/秒"])
        ax.legend(ncol=3, loc="upper left", frameon=False, fontsize=10)
    for j, rate in enumerate(RATES):
        ax = axes[1, j]
        data = {float(r["alpha"]): r for r in rows if int(r["rate"]) == rate}
        ax.set_title(
            f"每秒 {rate/60:.2f} 段新对话，平均系统总耗时（秒）",
            loc="left",
            pad=14,
            color=ink,
            weight="bold",
        )
        for k, c, label, style in [
            ("base_seconds", muted, "仅校准排队", "o--"),
            ("seconds", green, "同时校准排队与生成", "o-"),
        ]:
            ax.plot(
                WEIGHTS,
                [float(data[w][k]) for w in WEIGHTS],
                style,
                color=c,
                label=label,
                lw=2.2,
                markersize=5.5,
            )
        ax.set_xticks(WEIGHTS, [f"{x:g}" for x in WEIGHTS])
        ax.set_xlabel("集群影响权重 α")
        ax.legend(loc="upper right", frameon=False, fontsize=10)
        ax.margins(y=0.15)
    f.text(
        0.05,
        0.034,
        "上排统计各轮首答从首个到最后一个 Token 的耗时，α = 1。下排包含所有轮次的排队、推理、传输、路由和重新生成。",
        fontsize=10.4,
        color=muted,
    )
    f.savefig(OUT / "decode.png", dpi=150, facecolor="white")
    plt.close(f)


if __name__ == "__main__":
    main()

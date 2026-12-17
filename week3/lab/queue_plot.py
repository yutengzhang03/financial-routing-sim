"""Render the two fixed-load comparisons alongside the previous estimator."""

from .plots import plt, ink, green, muted, grid, read, OUT
from .queue_study import WEIGHTS, RATES


def main():
    rows = read("queue_summary.csv")
    f, axes = plt.subplots(2, 2, figsize=(13, 8.3))
    f.subplots_adjust(
        left=0.093, right=0.956, top=0.78, bottom=0.152, wspace=0.21, hspace=0.53
    )
    f.text(
        0.046,
        0.913,
        "排队预测校准前后，集群权重如何影响每段对话的耗时？",
        fontsize=20,
        color=ink,
        weight="bold",
    )
    f.text(
        0.046,
        0.852,
        "四种路由器等权，五个随机种子。横轴为集群影响权重 α，纵轴为秒。",
        fontsize=12,
        color=muted,
    )
    for col, rate in enumerate(RATES):
        data = {
            float(r["alpha"]): r
            for r in rows
            if r["router"] == "all"
            and r["reference"] == "same_alpha"
            and int(r["rate"]) == rate
        }
        for j, (metric, title) in enumerate(
            [("wait", "累计排队"), ("seconds", "系统总耗时")]
        ):
            ax = axes[j][col]
            ax.set_title(
                f"每秒 {rate/60:.2f} 段新对话    /    {title}",
                loc="left",
                pad=11,
                fontsize=13,
                color=ink,
                weight="bold",
            )
            ax.spines[:].set_visible(False)
            ax.tick_params(length=0, pad=6, labelsize=10)
            ax.set_xticks(WEIGHTS, [f"{w:g}" for w in WEIGHTS])
            ax.grid(axis="y", color=grid)
            ax.set_axisbelow(True)
            ax.margins(y=0.13)
            for prefix, color, label, style in [
                ("base_", muted, "原排队估算", "o--"),
                ("", green, "校准后", "o-"),
            ]:
                values = [float(data[w][prefix + metric]) for w in WEIGHTS]
                ax.plot(
                    WEIGHTS,
                    values,
                    style,
                    color=color,
                    linewidth=2.2,
                    markersize=6,
                    label=label,
                )
    f.legend(
        *axes[0][0].get_legend_handles_labels(),
        loc="upper right",
        ncol=2,
        frameon=False,
        bbox_to_anchor=(0.965, 0.902),
    )
    f.text(
        0.046,
        0.05,
        "固定 48 张 H100，按 36 / 10 / 2 分配。所有策略均已校准答对概率。总耗时包含排队和重新生成，不含用户阅读与输入。",
        fontsize=10.5,
        color=muted,
    )
    f.savefig(OUT / "queue.png", dpi=150, facecolor="white")
    plt.close(f)


if __name__ == "__main__":
    main()

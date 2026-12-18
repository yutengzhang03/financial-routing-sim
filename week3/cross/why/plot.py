"""Two comparisons on separate axes. Data come from paired offline replays."""

from week3.cross.plot import figure, plt, ink, blue, teal, rust, muted
from .summarize import get, OUT


def main():
    f, a, b = figure(
        "同批延迟的收益随负载变化，拆开对话也会改变结论",
        "左图比较三套题库的独立单题。右图固定 ConvFinQA 题目和生成抽样，改变缓存、轮次关联与提交间隔。",
    )

    def bars(ax, vals, x, w, c, lab, num):
        rects = ax.bar(x, vals, width=w, color=c, label=lab)
        for r, y in zip(rects, vals):
            ax.annotate(
                num(y),
                (r.get_x() + w / 2, y),
                xytext=(0, 4 if y >= 0 else -4),
                textcoords="offset points",
                color=c,
                ha="center",
                va="bottom" if y >= 0 else "top",
                size=10,
            )

    for ax, title in (
        (a, "每题节省时间（毫秒）"),
        (b, "平均耗时缩短的组数（每档 40 组）"),
    ):
        ax.set_title(title, loc="left", color=ink, pad=22, fontsize=13, weight="bold")
        ax.tick_params(colors=muted)
    for i, (key, c, lab) in enumerate(
        [("pair", teal, "RouteFM 和 Joey"), ("other6", blue, "其余六款")]
    ):
        rows = [r for r in get("load") if r["routers"] == key]
        bars(
            a,
            [float(r["ms"]) for r in rows],
            [j - 0.19 + 0.38 * i for j in range(4)],
            0.34,
            c,
            lab,
            lambda y: f"{y:+.1f}",
        )
    a.set_xticks(range(4), ["7.5", "15", "45", "60"])
    a.axhline(0, color=ink, lw=0.8)
    a.set_ylim(-245, 475)
    a.set_xlabel("每秒独立问题数", labelpad=10, color=ink)
    a.legend(loc="upper right", frameon=False)
    for i, (key, c, label) in enumerate(
        [
            ("chain", teal, "原多轮"),
            ("cold", blue, "关闭缓存"),
            ("flat", rust, "拆开同窗口"),
            ("spread", "#8065AB", "拆开拉长窗口"),
        ]
    ):
        rows = sorted(
            [
                r
                for r in get("turn_effects")
                if r["routers"] == "all" and r["mode"] == key
            ],
            key=lambda r: float(r["rate"]),
        )
        bars(
            b,
            [int(r["wins"]) for r in rows],
            [j - 0.3 + 0.2 * i for j in range(3)],
            0.18,
            c,
            label,
            str,
        )
    b.set_xticks(range(3), ["7.5", "13.33", "15"])
    b.set_ylim(0, 51)
    b.set_yticks(range(0, 41, 10))
    b.set_xlabel("原实验每秒新对话数", labelpad=10, color=ink)
    b.legend(
        ncol=4,
        frameon=False,
        loc="upper center",
        fontsize=9.2,
        handlelength=1.1,
        handletextpad=0.4,
        columnspacing=1,
    )
    f.text(
        0.048,
        0.048,
        "节省时间 = 期望完成耗时 − 集群边际延迟耗时。每组对应一款 Router 和一个随机种子。拆开后拉长窗口，使每秒题数等于原每秒对话数。",
        size=10.2,
        color=muted,
    )
    f.savefig(OUT / "diagnosis.png", dpi=160, facecolor="white")
    plt.close(f)


if __name__ == "__main__":
    main()

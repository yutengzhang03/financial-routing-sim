"""Rebuild all four display panels, using saved offline results only."""

import csv
from week2.switch.plot import plt
from .study import OUT, RATES, SWEEP

ink = "#132e49"
muted = "#526980"
palette = {
    "H": "#30486a",
    "joint": "#8196b1",
    "simulated": "#ba7a32",
    "keyword": "#427ac7",
    "jev": "#008d7b",
    "routefm": "#7851c6",
    "drex": "#137ebb",
    "joey": "#c75162",
}
names = {
    "H": "固定大模型",
    "joint": "固定规则",
    "simulated": "模拟预测",
    "keyword": "关键词估计",
    "jev": "Jev",
    "routefm": "RouteFM",
    "drex": "Drex Finance",
    "joey": "Joey 1",
}
with (OUT / "summary.csv").open() as f:
    data = {
        (r["method"], int(r["per_min"]), int(r["target"]), int(r["historical"])): r
        for r in csv.DictReader(f)
    }


def value(method, rate=800, threshold=94, history=0, key="mean_s"):
    return float(data[method, rate, threshold, history][key])


def canvas(title, note, width=(1, 1)):
    fig, axes = plt.subplots(
        1, 2, figsize=(12.6, 5.85), gridspec_kw={"width_ratios": width}
    )
    fig.subplots_adjust(left=0.098, right=0.947, top=0.72, bottom=0.22, wspace=0.4)
    fig.text(0.052, 0.895, title, fontsize=19, color=ink, weight="bold")
    fig.text(0.052, 0.813, note, fontsize=11, color=muted)
    for ax in axes:
        ax.spines[:].set_visible(False)
        ax.set_axisbelow(True)
        ax.tick_params(length=0, pad=6, labelsize=10.5)
    return fig, axes


def save(fig, key, caption):
    fig.text(0.052, 0.046, caption, fontsize=10, color=muted)
    fig.savefig(OUT / (key + ".png"), dpi=160, facecolor="white")
    plt.close(fig)


def draw():
    fig, (a, b) = canvas(
        "同一批财报问题，四种 Router 如何权衡速度与准确率？",
        "ConvFinQA   /   13.33 项新任务/秒     ·     同一批任务，持续提交 180 秒后追踪至完成     ·     五组配对均值",
    )
    fig.subplots_adjust(left=0.15, wspace=0.47)
    labels = list(names)[::-1]
    for ax, metric, title, limit in [
        (a, "mean_s", "平均任务耗时（秒）", 213),
        (b, "accuracy", "整段对话模拟准确率（%）", 107),
    ]:
        ax.set_title(title, loc="left", pad=14, size=12, weight="bold")
        ax.grid(axis="x", color="#e5ebf3")
        ax.set_xlim(0, limit)
        ax.set_yticks(range(len(labels)), [names[k] for k in labels])
        for y, k in enumerate(labels):
            n = value(k, key=metric) * (100 if ax == b else 1)
            ax.barh(y, n, height=0.53, color=palette[k])
            ax.text(
                n + limit * 0.015, y, f"{n:.2f}", va="center", color=ink, fontsize=10.5
            )
    save(
        fig,
        "routers",
        "36 / 10 / 2 卡，预测策略统一按每次 8 ms、首答门槛 94% 回放。固定大模型仅用大模型池。结果来自仿真。",
    )
    fig, (a, b) = canvas(
        "计入历史路由耗时后，四种方案的响应时间如何变化？",
        "每轮首次选模的中位耗时    /    Jev 819 ms     ·     Drex Finance 1,062 ms     ·     Joey 1 934 ms     ·     RouteFM 254 ms",
    )
    fig.subplots_adjust(top=0.65, wspace=0.23)
    for h, ax in enumerate((a, b)):
        ax.set_title(
            ("统一 8 ms" if not h else "各自历史中位数") + "   /   平均任务耗时（秒）",
            loc="left",
            pad=10,
            fontsize=12,
            weight="bold",
        )
        ax.grid(axis="y", color="#dee8ef")
        ax.set_ylim(10, 58)
        ax.set_xlim(425, 935)
        ax.set_xticks(RATES, [f"{r/60:.2f}" for r in RATES])
        ax.set_xlabel("每秒新任务数", labelpad=7)
        for key, mark, line in [
            ("jev", "o", "-"),
            ("routefm", "s", "-"),
            ("drex", "^", "--"),
            ("joey", "x", "--"),
        ]:
            ax.plot(
                RATES,
                [value(key, r, 94, h) for r in RATES],
                marker=mark,
                color=palette[key],
                ls=line,
                label=names[key],
                ms=7,
                lw=2,
            )
    fig.legend(
        *a.get_legend_handles_labels(),
        frameon=False,
        ncol=4,
        loc="upper right",
        bbox_to_anchor=(0.963, 0.79),
    )
    save(
        fig,
        "overhead",
        "历史计时包含不同网络、问题数量及并发条件，只作敏感性分析。未模拟 Router 自身排队。",
    )
    fig, (a, b) = canvas(
        "提高单步门槛，会怎样改变整段对话的结果？",
        "每秒 13.33 项任务     ·     统一路由开销     ·     同一批问题，六档门槛     ·     预测全部未达标时选预计正确率最高的方案",
    )
    fig.subplots_adjust(wspace=0.23, bottom=0.24, top=0.67)
    ts = sorted([94, *SWEEP])
    for ax, metric, title in [
        (a, "mean_s", "平均耗时（秒，对数轴）"),
        (b, "accuracy", "整段对话模拟准确率（%）"),
    ]:
        ax.set_title(title, loc="left", pad=10, weight="bold", fontsize=12)
        ax.grid(axis="y", color="#dee8ef")
        ax.set_xticks(ts, [str(t) + "%" for t in ts])
        ax.set_xlabel("首答正确率门槛", labelpad=7)
        for m, marker in [("jev", "o"), ("routefm", "s"), ("drex", "^"), ("joey", "D")]:
            vals = [value(m, 800, t, 0, metric) * (100 if ax == b else 1) for t in ts]
            ax.plot(
                ts, vals, marker=marker, color=palette[m], lw=2.1, label=names[m], ms=6
            )
    a.set_yscale("log")
    a.set_ylim(10, 530)
    a.set_yticks([10, 20, 40, 80, 160, 320], ["10", "20", "40", "80", "160", "320"])
    a.minorticks_off()
    b.set_ylim(75, 98)
    fig.legend(
        *a.get_legend_handles_labels(),
        frameon=False,
        ncol=4,
        loc="upper right",
        bbox_to_anchor=(0.96, 0.795),
    )
    save(
        fig,
        "thresholds",
        "98% 档下四种方法都出现明显排队，平均耗时接近或超过 5 分钟。门槛约束每步预测值，整段按最后一问计分。",
    )
    from statistics import mean

    with (OUT / "window.csv").open() as f:
        samples = list(csv.DictReader(f))
    fig, (a, b) = canvas(
        "预热后，RouteFM 与 Joey 1 的队列仍在增长",
        "默认高流量回放    /    13.33 项新任务/秒    ·    94% 门槛    ·    每次决策 8 ms    ·    五个种子",
        width=(1.35, 1),
    )
    fig.subplots_adjust(wspace=0.32, bottom=0.23, top=0.68)
    a.set_title("每秒排队调用数  /  条", loc="left", pad=10, weight="bold")
    b.set_title(
        "选中档位的假设答对率低于门槛的比例",
        loc="left",
        pad=10,
        weight="bold",
        fontsize=11,
    )
    a.grid(axis="y", color="#dee8ef")
    a.set_xlim(0, 180)
    a.set_xticks(range(0, 181, 30))
    a.set_xlabel("预热后的回放时间（秒）", labelpad=8)
    for i, key in enumerate(["jev", "drex", "routefm", "joey"]):
        group = [r for r in samples if r["method"] == key]
        curve = [mean(float(r[f"q{n}"]) for r in group) for n in range(180)]
        color = palette[key]
        a.plot(
            curve, color=color, lw=2, label=names[key], ls="--" if key == "jev" else "-"
        )
        v = 100 * mean(float(r["below_target"]) for r in group)
        b.bar(i, v, color=color, width=0.58)
        b.text(i, v + 0.18, f"{v:.2f}%", ha="center", color=ink)
    a.set_ylim(bottom=0)
    a.legend(
        loc="upper center",
        bbox_to_anchor=(0.53, 1.30),
        ncol=4,
        frameon=False,
        fontsize=9,
        columnspacing=0.9,
    )
    b.set_ylim(0, 7.5)
    b.set_yticks([])
    b.set_xticks(range(4), ["Jev", "Drex", "RouteFM", "Joey 1"])
    save(
        fig,
        "window",
        "左图中 Jev 和 Drex 的平均排队均不足 1 条。右图按首答调用统计，使用仿真能力表核对所选档位，不代表真实错误率。",
    )


if __name__ == "__main__":
    draw()

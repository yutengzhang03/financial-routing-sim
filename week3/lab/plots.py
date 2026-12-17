"""Rebuild the presentation figures and the self-contained offline report."""

import csv
from statistics import mean
from week2.switch.plot import plt
from .calibrate import OUT
from .paired import MEASURED, MODES

ink = "#102D44"
green = "#00776d"
copper = "#B4652B"
blue = "#456F9C"
muted = "#536D82"
grid = "#DBE6EC"
names = dict(
    jev="Jev",
    routefm="RouteFM",
    luna="GPT-6 Luna",
    drex="Drex Finance",
    joey="Joey 1",
    flash12="Flash 1.2",
    decider12="Decider 1.2",
    nemotron="Nemotron 8B",
)
variants = ["原始路由", "仅校准", "仅集群调度", "校准＋集群"]
colors = [muted, blue, copper, green]


def read(name):
    with (OUT / name).open() as f:
        return list(csv.DictReader(f))


def avg(rows, k, **kw):
    return mean(
        float(t[k]) for t in rows if all(t[field] == str(x) for field, x in kw.items())
    )


def fig(title, note, custom=(1, 1)):
    f, (a, b) = plt.subplots(
        1, 2, figsize=(13, 6.3), gridspec_kw={"width_ratios": custom}
    )
    f.subplots_adjust(left=0.085, right=0.954, top=0.69, bottom=0.218, wspace=0.26)
    f.text(0.048, 0.886, title, color=ink, size=20, weight="bold")
    f.text(0.048, 0.802, note, color=muted, size=11.4)
    for ax in (a, b):
        ax.spines[:].set_visible(False)
        ax.set_axisbelow(True)
        ax.tick_params(length=0, pad=6, labelsize=10.5)
        ax.grid(axis="y", color=grid)
    return f, a, b


def save(f, key, note):
    f.text(0.048, 0.061, note, color=muted, size=10.6)
    f.savefig(OUT / (key + ".png"), dpi=150, facecolor="white")
    plt.close(f)


def heading(a, s):
    a.set_title(s, loc="left", size=12.5, color=ink, pad=13, weight="bold")


def labels(a, x, y, c, fmt, dy):
    for i, v in zip(x, y):
        a.text(
            i,
            v + dy,
            format(v, fmt),
            color=c,
            size=10.6,
            ha="center",
            va="bottom",
            weight="bold",
        )


def legend(f, ax, n):
    f.legend(
        *ax.get_legend_handles_labels(),
        frameon=False,
        loc="upper right",
        bbox_to_anchor=(0.969, 0.79),
        ncol=n,
        fontsize=10.2,
        handlelength=1.4,
        columnspacing=1.2,
    )


def plot():
    rows = read("summary.csv")
    cal = read("calibration.csv")
    hum = read("people.csv")
    f, a, b = fig(
        "高流量下，校准提高模拟准确率，集群调度缩短耗时",
        "每秒 13.33 项新任务   /   36、10、2 卡   /   8 个路由器等权，5 组相同任务流   /   每组持续 180 秒并跟踪至完成",
    )
    for ax, k, title in [
        (a, "seconds", "整段平均系统耗时（秒）"),
        (b, "accuracy", "整段模拟准确率（%）"),
    ]:
        heading(ax, title)
        v = [
            avg(rows, k, rate=800, mode=m) * (100 if k == "accuracy" else 1)
            for m in MODES
        ]
        ax.set_xticks(range(4), variants)
        if ax == a:
            ax.set_ylim(0, 40)
            ax.bar(range(4), v, color=colors, width=0.53)
            labels(ax, range(4), v, ink, ".2f", 0.9)
        else:
            ax.set_ylim(87.4, 90.8)
            ax.set_yticks([88, 89, 90])
            ax.scatter(range(4), v, color=colors, s=107, zorder=4)
            labels(ax, range(4), v, ink, ".2f", 0.14)
        ax.set_xlim(-0.55, 3.55)
    save(
        f,
        "paired",
        "从仅校准切换到校准＋集群，平均每段少用 0.60 秒。与原始路由相比，组合方案准确率提高 1.87 个百分点，耗时增加 3.54 秒。",
    )

    f, a, b = fig(
        "按财报分组校准后，八个路由器的平均偏差都缩小了",
        "79 份财报   /   427 轮问答   /   10 个候选档位   /   每轮只用其他财报拟合",
    )
    f.subplots_adjust(left=0.145, wspace=0.44, top=0.655, bottom=0.186)
    order = sorted(
        MEASURED,
        key=lambda m: avg(cal, "bias_pp", router=m, variant="original", action="all"),
    )
    for ax, k, title in [
        (a, "bias_pp", "预测偏差（百分点，正值表示高估）"),
        (b, "mae_pp", "平均绝对误差（百分点，越小越好）"),
    ]:
        heading(ax, title)
        ax.grid(False)
        ax.grid(axis="x", color=grid)
        ax.set_yticks(range(len(order)), [names[m] for m in order])
        ax.set_xlim(-4.5, 4.5) if ax == a else ax.set_xlim(0, 10.5)
        if ax == a:
            ax.axvline(0, color=ink, lw=0.9)
        for i, m in enumerate(order):
            v = [
                avg(cal, k, router=m, variant=v, action="all")
                for v in ("original", "crossfit")
            ]
            ax.plot(v, [i, i], lw=2, color="#b4cbd6")
        for v, c, label in [
            ("original", copper, "原始预测"),
            ("crossfit", green, "校准后"),
        ]:
            ax.scatter(
                [avg(cal, k, router=m, variant=v, action="all") for m in order],
                range(len(order)),
                s=56,
                c=c,
                label=label,
                zorder=3,
            )
    legend(f, a, 2)
    save(
        f,
        "calibration",
        "对照目标来自仿真能力表。正负误差可能抵消，平均绝对误差仅有 5 个路由器下降。",
    )

    f, a, b = fig(
        "考虑同批请求后，平均耗时下降，但排队未必缩短",
        "相同校准结果下，比较只考虑本次耗时与兼顾同批请求两种方式   /   正值表示节省时间",
    )
    f.subplots_adjust(left=0.145, wspace=0.49, bottom=0.196)

    def saved(m, k):
        return avg(rows, k, rate=800, router=m, mode="calibrated") - avg(
            rows, k, rate=800, router=m, mode="combined"
        )

    order = sorted(MEASURED, key=lambda m: saved(m, "seconds"))
    for ax, k, title in [
        (a, "seconds", "每段节省的系统时间（秒）"),
        (b, "wait", "其中，排队时间减少量（秒）"),
    ]:
        heading(ax, title)
        ax.grid(False)
        ax.grid(axis="x", color=grid)
        ax.set_yticks(range(8), [names[m] for m in order])
        ax.axvline(0, color=ink, lw=0.9)
        ax.set_xlim((0, 1.08) if ax == a else (-0.204, 0.066))
        for i, m in enumerate(order):
            v = saved(m, k)
            c = green if v > 0 else copper
            ax.barh(i, v, height=0.52, color=c)
            ax.text(
                v + (0.017 if ax == a else (0.004 if v >= 0 else -0.004)),
                i,
                f"{v:+.3f}",
                ha="left" if v >= 0 else "right",
                va="center",
                color=ink,
                size=10,
            )
    save(
        f,
        "impact",
        "每秒 13.33 项任务。40 组配对的总耗时均下降，平均排队却增加约 0.04 秒。总耗时还包括模型推理、路由、跨池传输和重新生成。",
    )

    def hv(k, n, pace="normal"):
        return avg(hum, k, users=n, router="decider12", mode="combined", pace=pace)

    pops = [800, 2400, 4000, 5600]
    f, a, b = fig(
        "人数增加 40%，新对话流量只增加约 7%",
        "Decider 1.2   /   校准＋集群调度   /   常规阅读   /   预热 10 分钟，再观察 15 分钟，取三组均值",
    )
    for ax, k, title in [
        (a, "rate", "每秒发起的新对话（段）"),
        (b, "turn_latency", "单次模型调用的系统响应时间（秒）"),
    ]:
        heading(ax, title)
        v = [hv(k, n) for n in pops]
        c = green if ax == a else blue
        ax.set_ylim(0, max(v) * 1.23)
        ax.set_xticks(pops, [f"{x:,}" for x in pops])
        ax.set_xlabel("同时参与的模拟用户数", labelpad=8)
        ax.set_xlim(400, 6000)
        ax.plot(pops, v, "o-", lw=2.8, color=c)
        labels(ax, pops, v, c, ".2f", max(v) * 0.052)
    save(
        f,
        "people",
        "从 4,000 人增至 5,600 人，单次响应从 8.18 秒增至 34.67 秒。用户等待期间不会再发请求，因此系统变慢时新对话也会减少。",
    )

    f, a, b = fig(
        "同样是 800 人，使用节奏会让请求流量相差一倍以上",
        "Decider 1.2   /   同一用户逐轮等待   /   每次读取可见答案，思考后键入下一问",
    )
    f.subplots_adjust(top=0.64, wspace=0.32)
    heading(a, "每秒发起的新对话（段）")
    heading(b, "每段对话平均用时（秒）")
    ps = ["careful", "normal", "fast"]
    titles = ["仔细核对", "常规阅读", "快速浏览"]
    v = [hv("rate", 800, p) for p in ps]
    a.set_ylim(0, 5.3)
    a.bar(range(3), v, color=[blue, green, copper], width=0.48)
    labels(a, range(3), v, ink, ".2f", 0.14)
    a.set_xticks(range(3), titles)
    base = [0] * 3
    for k, c, label in [
        ("read", green, "阅读"),
        ("think", blue, "思考"),
        ("type", "#7c63a8", "输入"),
        ("machine", copper, "系统"),
    ]:
        v = [hv(k, 800, p) for p in ps]
        b.barh(range(3), v, left=base, color=c, height=0.5, label=label)
        base = [x + y for x, y in zip(base, v)]
    b.set_yticks(range(3), titles)
    b.grid(False)
    b.grid(axis="x", color=grid)
    for i, v in enumerate(base):
        b.text(v + 5, i, f"{v:.0f}", ha="left", va="center", color=ink)
    b.set_xlim(0, max(base) * 1.15)
    legend(f, b, 4)
    save(
        f,
        "rhythm",
        "右图含首问输入与末次阅读，不含对话间休息。三种节奏还分别设定平均 120、60、30 秒的休息时间。均为假设情景。",
    )


if __name__ == "__main__":
    plot()

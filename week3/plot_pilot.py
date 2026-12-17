"""Build a compact evidence panel from the matched 12-turn replay."""

import csv
from .study import OUT
from .pilot import load
from week2.switch.policy import BANK
from week2.switch.plot import plt


def draw():
    with (OUT / "pilot_summary.csv").open() as f:
        rows = list(csv.DictReader(f))
    ink = "#162e49"
    muted = "#556f85"
    green = "#008474"
    orange = "#c46520"
    purple = "#7150be"
    fig, ax = plt.subplots(figsize=(13, max(5.8, len(rows) * 0.84)))
    fig.subplots_adjust(top=1, bottom=0, left=0, right=1)
    ax.axis("off")
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)

    def text(x, y, s, color=ink, size=11, weight="normal", align="left"):
        ax.text(
            x,
            y,
            s,
            ha=align,
            va="center",
            color=color,
            fontsize=size,
            fontweight=weight,
        )

    text(
        4, 92, f"{len(rows)} 种路由预测在同一组财报问题上的表现", size=18, weight="bold"
    )
    text(
        4,
        84,
        "ConvFinQA     /     4 份财报，每份 3 轮     ·     绿色为难度判断命中，橙色为未命中     ·     每格对应一个真实问题",
        muted,
    )
    text(4, 73, "实际路由输出", green, 12, "bold")
    text(66, 73, "集群仿真  /  94% 门槛", purple, 12, "bold")
    ax.plot([4, 63], [70, 70], lw=1.1, color=green)
    ax.plot([66, 96], [70, 70], lw=1.1, color=purple)
    for x, s in [
        (4, "Router"),
        (21, "难度判断"),
        (41, "直接选 L/off"),
        (54, "中位耗时"),
        (66, "整段准确率"),
        (79, "平均任务耗时"),
    ]:
        text(x, 65, s, muted, 10)
    ymax = max(float(r["seconds"]) for r in rows)
    step = 44.4 / len(rows)
    for i, r in enumerate(rows):
        y = 60.7 - (i + 0.5) * step
        ax.plot([4, 96], [y - step / 2] * 2, lw=0.7, color="#e2eaf0")
        text(4, y, r["label"], ink, 11, "bold")
        if r["hits"]:
            decisions = load()["models"][r["model"]]["turns"]
            for j, case in enumerate(load()["cases"]):
                for t, turn in enumerate(decisions[case]):
                    ok = (
                        turn["choice"]
                        == ("lookup", "single", "multi")[BANK[case][t]["difficulty"]]
                    )
                    ax.scatter(
                        21 + j * 3.28 + t * 0.92,
                        y,
                        s=34,
                        marker="s",
                        color=green if ok else orange,
                        edgecolors="none",
                    )
            text(34.3, y, r["hits"] + "/12", green, 10, "bold")
            text(42, y, r["direct_L_off"] + "/12")
        else:
            text(21, y, "逐档预测成功率", muted, 10)
            text(42, y, "—", muted)
        text(54, y, f"{float(r['router_ms']):,.0f} ms", muted, 10)
        text(67, y, f"{100*float(r['accuracy']):.2f}%", purple, 11, "bold")
        ax.barh(
            y, 11 * float(r["seconds"]) / ymax, left=79, height=2.4, color="#b5a2e8"
        )
        text(96, y, f"{float(r['seconds']):.2f} s", ink, 10, align="right")
    text(
        4,
        10,
        "左侧统计直接选择小模型关闭思考的次数。右侧由代码选档，统一为 8 ms，按每秒 13.33 项新任务回放，取五个种子的均值。",
        muted,
        10,
    )
    text(
        4,
        4.9,
        "重复回放只增加系统负载。执行模型的答题结果来自假设，样本量不足以判断真实模型优劣。",
        muted,
        10,
    )
    fig.savefig(OUT / "pilot.png", dpi=160, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    draw()

"""Static defense figures, generated only from the local CSV files."""

import csv
from pathlib import Path
import matplotlib as mpl

mpl.use("Agg")
from matplotlib import pyplot as plt, font_manager
from matplotlib.ticker import FixedLocator, NullLocator
from matplotlib.lines import Line2D

HERE = Path(__file__).resolve().parent
FIG = HERE / "figures"
FIG.mkdir(exist_ok=True)
INK = "#142C43"
NAVY = "#345D91"
GRAY = "#536C81"
EDGE = "#DCE6ED"
TEAL = "#007E72"
AMBER = "#B6531F"
VIOLET = "#6750B5"
LIGHT = "#91A6B8"
fonts = {x.name for x in font_manager.fontManager.ttflist}
font = next(
    (
        x
        for x in [
            "Hiragino Sans GB",
            "Noto Sans CJK SC",
            "Microsoft YaHei",
            "PingFang SC",
            "STHeiti",
        ]
        if x in fonts
    ),
    None,
)
if not font:
    raise RuntimeError("A Chinese system font is required.")
mpl.rcParams.update(
    {
        "font.family": ["DejaVu Sans", font],
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.left": False,
        "axes.edgecolor": EDGE,
        "axes.unicode_minus": False,
        "font.size": 12,
        "axes.labelcolor": GRAY,
        "text.color": INK,
        "xtick.color": GRAY,
        "ytick.color": GRAY,
        "svg.hashsalt": "finroute-defense",
        "axes.axisbelow": True,
    }
)


def rows(name):
    with (HERE / "results" / f"{name}.csv").open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def sheet(code, title, subtitle):
    fig = plt.figure(figsize=(15, 8.45), facecolor="white")
    fig.text(0.052, 0.92, code, color=TEAL, fontsize=13, weight="bold")
    fig.text(0.052, 0.845, title, fontsize=26, weight="bold")
    fig.text(0.052, 0.79, subtitle, fontsize=14, color=GRAY)
    return fig


def finish(fig, key, caption):
    fig.add_artist(
        Line2D(
            [0.05, 0.95], [0.104, 0.104], color=EDGE, lw=1, transform=fig.transFigure
        )
    )
    fig.text(0.051, 0.052, caption, fontsize=11.5, color=GRAY)
    for fmt in ["png", "svg"]:
        fig.savefig(
            FIG / f"{key}.{fmt}",
            dpi=160,
            metadata={"Date": None} if fmt == "svg" else {},
        )
    vector = FIG / f"{key}.svg"
    vector.write_text(
        "\n".join(line.rstrip() for line in vector.read_text().splitlines()) + "\n"
    )
    plt.close(fig)


def axes(fig, pos, grid="y"):
    a = fig.add_axes(pos)
    a.grid(axis=grid, color=EDGE, lw=0.8)
    a.tick_params(length=0, pad=7, labelsize=11)
    return a


def legend(fig, values, x=0.05, y=0.705):
    handles = [
        Line2D(
            [0], [0], marker=m, ms=9, markeredgewidth=0, linestyle="", color=c, label=k
        )
        for k, c, m in values
    ]
    fig.legend(
        handles=handles,
        loc="center left",
        bbox_to_anchor=(x, y),
        ncol=len(handles),
        frameon=False,
        handletextpad=0.25,
        columnspacing=1.7,
        borderaxespad=0,
    )


def e1():
    fig = sheet(
        "E1    /    部署与路由",
        "高峰时联合路由快于固定规则，全中模型 high 仍是强对照",
        "每种部署都用 48 张 H100。横轴为对数刻度，越靠左耗时越短，越靠上模拟准确率越高。",
    )
    data = rows("e1_summary")
    legend(
        fig,
        [
            ("单模型固定档位", LIGHT, "o"),
            ("全中模型 · high", VIOLET, "D"),
            ("混合部署 · 固定规则", AMBER, "s"),
            ("混合部署 · 集群边际延迟", TEAL, "o"),
        ],
        y=0.718,
    )
    for col, rate in enumerate([7.5, 800 / 60, 15]):
        ax = axes(fig, [0.078 + col * 0.306, 0.225, 0.263, 0.393])
        ax.set_xscale("log")
        ax.set_xlim(1.65, 610)
        ax.set_ylim(25, 106)
        ticks = [2, 5, 10, 25, 60, 150, 400]
        ax.xaxis.set_major_locator(FixedLocator(ticks))
        ax.xaxis.set_minor_locator(NullLocator())
        ax.set_xticklabels(ticks)
        ax.set_yticks(
            [30, 50, 70, 90, 100], [str(y) + "%" for y in [30, 50, 70, 90, 100]]
        )
        ax.set_title(
            f"{rate:g} 段 / 秒" if col != 1 else "13.33 段 / 秒",
            loc="left",
            fontsize=15,
            pad=14,
        )
        ax.set_xlabel("每段平均完成时间（秒）", labelpad=9)
        for r in data:
            if abs(float(r["rate"]) - rate) > 1e-5:
                continue
            p = r["policy"]
            if r["cards"] == "36/10/2" and p not in ("rule", "cluster"):
                continue
            x = float(r["seconds"])
            y = float(r["accuracy"]) * 100
            color, shape = {
                "rule": (AMBER, "s"),
                "M/high": (VIOLET, "D"),
                "cluster": (TEAL, "o"),
            }.get(p, (LIGHT, "o"))
            ax.scatter(
                x,
                y,
                s=64 if color == LIGHT else 125,
                marker=shape,
                c=color,
                zorder=4 if color == LIGHT else 6,
                edgecolors="white",
                lw=0.9,
            )
            if p in ("cluster", "rule", "M/high", "H/max", "L/off"):
                off = {
                    "cluster": (19, 28),
                    "rule": (24, -29),
                    "M/high": (-20, 18),
                    "H/max": (-28, -23),
                    "L/off": (24, 13),
                }[p]
                label = {
                    "cluster": f"{x:.2f} s",
                    "rule": f"{x:.2f} s",
                    "M/high": f"{x:.2f} s",
                    "H/max": "H/max",
                    "L/off": "L/off",
                }[p]
                ax.annotate(
                    label,
                    (x, y),
                    xytext=off,
                    textcoords="offset points",
                    fontsize=10.5,
                    ha="center",
                    va="center",
                    color=GRAY if color == LIGHT else color,
                    weight="bold",
                    arrowprops=dict(arrowstyle="-", lw=0.8, color=color, shrinkB=6),
                )
    finish(
        fig,
        "e1",
        "ConvFinQA 多轮仿真   /   10 个单模型档位分别独占 48 卡。混合部署按 36 / 10 / 2 配卡。集群方案对 8 款 Router 等权，各用 5 个种子。",
    )


def e2():
    fig = sheet(
        "E2    /    分解同批延迟",
        "两项都计入时平均收益最高，但单项贡献随负载变化",
        "相对只优化自身完成时间，每段对话节省多少毫秒？正值表示更快。",
    )
    vals = {
        r["rate"]: {
            p["policy"]: float(p["seconds"])
            for p in rows("e2_summary")
            if p["router"] == "both" and p["rate"] == r["rate"]
        }
        for r in rows("e2_summary")
    }
    for i, (key, title) in enumerate(
        [("7.5", "每秒 7.5 段新对话"), ("15.0", "每秒 15 段新对话")]
    ):
        ax = axes(fig, [0.096 + i * 0.452, 0.25, 0.386, 0.403])
        ax.set_title(title, loc="left", fontsize=16, pad=15)
        ax.set_ylim(0, 860)
        ax.set_yticks([0, 200, 400, 600, 800])
        ax.set_ylabel("平均节省（毫秒）")
        d = vals[key]
        gain = [(d["expected"] - d[p]) * 1000 for p in ("prefill", "decode", "cluster")]
        ax.bar(range(3), gain, color=[NAVY, VIOLET, TEAL], width=0.56)
        ax.set_xticks(range(3), ["仅 Prefill", "仅 Decode", "两项同时计入"])
        for j, v in enumerate(gain):
            ax.text(j, v + 21, f"{v:.0f}", ha="center", fontsize=17, weight="bold")
        fig.text(
            0.096 + i * 0.452,
            0.156,
            f"平均完成时间    {d['expected']:.3f} s   →   {d['cluster']:.3f} s",
            fontsize=14,
            color=TEAL,
        )
    finish(
        fig,
        "e2",
        "固定 Decider 1.2 与 RouteFM，2 档流量 × 5 个种子。每根柱子来自独立回放，两项同时计入的收益须单独测量。",
    )


def fork():
    fig = sheet(
        "E2    /    同状态分叉",
        "排队时，同批干扰的估计误差明显增大",
        "每个点对应同一副本的两条分支。横轴为预测干扰，纵轴为插入请求后已有任务合计多等的时间。",
    )
    data = rows("e2_forks")
    for i, k in enumerate(["7.5", "15.0"]):
        x = [float(r["predicted"]) for r in data if r["rate"] == k]
        y = [float(r["actual"]) for r in data if r["rate"] == k]
        detail = next(r for r in rows("e2_check") if r["rate"] == k)
        ax = axes(fig, [0.092 + i * 0.464, 0.255, 0.37, 0.416], "both")
        high = max(x + y) * 1.08
        ax.set_xlim(-0.025 * high, high)
        ax.set_ylim(min(-0.035 * high, min(y) * 1.1), high)
        ax.plot([0, high], [0, high], ls="--", lw=1.4, color=LIGHT)
        for r in data:
            if r["rate"] != k:
                continue
            ax.scatter(
                float(r["predicted"]),
                float(r["actual"]),
                s=48,
                color=TEAL if int(r["waiting"]) == 0 else AMBER,
                alpha=0.77,
                edgecolors="white",
                lw=0.6,
                zorder=4,
            )
        ax.set_title(
            f"{float(k):g} 段 / 秒     ·     50 个状态", loc="left", pad=12, fontsize=15
        )
        ax.set_xlabel("预测干扰（秒）")
        ax.set_ylabel("分叉仿真增时（秒）")
        fig.text(
            0.092 + i * 0.464,
            0.147,
            f"秩相关   {float(detail['spearman']):.2f}      平均绝对误差   {float(detail['mae']):.2f} s",
            color=TEAL if not i else AMBER,
            fontsize=14,
        )
    finish(
        fig,
        "e2_forks",
        "青色为到达时无排队，橙色为有排队。虚线为预测与观测相等，两图坐标范围不同。仅统计原有运行请求。",
    )


def e3():
    fig = sheet(
        "E3    /    路由开销",
        "计入逐题历史耗时后，35 组中有 34 组仍然提速",
        "仅比较同一批七款 API 路由器。每秒 15 段，比较只计自身与加入同批代价两种策略。",
    )
    data = {r["pair"]: r for r in rows("paired")}
    ax = axes(fig, [0.085, 0.25, 0.333, 0.402])
    ax.set_ylim(0, 650)
    ax.set_yticks([0, 150, 300, 450, 600])
    ax.set_title("每段平均节省时间", loc="left", fontsize=16, pad=15)
    ax.set_ylabel("毫秒")
    for j, mode in enumerate(["8ms", "median", "keyed"]):
        d = data["E3/" + mode + "/seven"]
        v = float(d["seconds_saved"]) * 1000
        ax.bar(j, v, color=[LIGHT, NAVY, TEAL][j], width=0.55)
        ax.text(j, v + 19, f"{v:.0f}", fontsize=16, weight="bold", ha="center")
    ax.set_xticks(range(3), ["统一 8 ms", "各自 P50", "逐题历史值"])
    ax = axes(fig, [0.592, 0.25, 0.35, 0.402], "x")
    ax.set_title("逐题计时下的五个种子", loc="left", fontsize=16, pad=15)
    names = {
        "nemotron": "Nemotron",
        "flash12": "Decider Flash",
        "decider12": "Decider",
        "jev": "Jev",
        "luna": "Luna",
        "joey": "Joey",
        "drex": "Drex",
    }
    rr = rows("e3_keyed")
    ax.axvline(0, color=GRAY, lw=1.2)
    for index, (r, name) in enumerate(names.items()):
        h = lambda p: [
            float(x["seconds"]) for x in rr if x["router"] == r and x["policy"] == p
        ]
        gains = [(x - y) * 1000 for x, y in zip(h("expected"), h("cluster"))]
        y = 6 - index
        ax.plot([min(gains), max(gains)], [y, y], color="#ACBBC6", lw=1.5)
        ax.scatter(
            gains,
            [y] * 5,
            s=49,
            c=[TEAL if v >= 0 else AMBER for v in gains],
            edgecolors="white",
            lw=0.8,
            zorder=4,
        )
        ax.text(
            688,
            y,
            f"{sum(gains)/5:.0f}",
            ha="right",
            va="center",
            color=INK,
            fontsize=12,
            weight="bold",
        )
    ax.set_xlim(-275, 705)
    ax.set_ylim(-0.7, 6.7)
    ax.set_xticks([-200, 0, 200, 400, 600])
    ax.set_yticks(range(7), list(names.values())[::-1])
    ax.set_xlabel("每段节省（毫秒）   ·   右列为均值", labelpad=9)
    fig.text(
        0.085, 0.152, "逐题回放比统一 8 ms 的平均收益少约 46%", fontsize=13, color=TEAL
    )
    finish(
        fig,
        "e3",
        "仅使用已有的 7 × 427 条历史 API 计时。右图橙点表示变慢。RouteFM 仅有本机汇总耗时，另纳入八款 P50 对照。",
    )


if __name__ == "__main__":
    e1()
    e2()
    fork()
    e3()

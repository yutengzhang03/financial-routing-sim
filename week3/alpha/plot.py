"""Plot mean paired savings on the same scale for time and waiting."""

from math import asinh
from matplotlib.colors import LinearSegmentedColormap
from week2.switch.plot import plt
from .summarize import load, OUT


ink, muted, teal, rust = "#102D44", "#536D82", "#00776D", "#B5622B"


def main():
    records = load(OUT / "summary.csv")
    lookup = {(r["task"], r["rate"], r["policy"]): r for r in records}
    keys = [("single", q) for q in ("7.5", "15.0", "45.0", "60.0")] + [
        ("multi", q) for q in ("7.5", str(800 / 60), "15.0")
    ]
    labels = ["单轮    7.5", "15", "45", "60", "多轮    7.5", "13.33", "15"]
    cols = ("double", "ramp", "guard", "boost")
    f, axes = plt.subplots(1, 2, figsize=(13.6, 7.2))
    f.subplots_adjust(top=0.705, bottom=0.178, left=0.118, right=0.967, wspace=0.20)
    f.text(
        0.042,
        0.903,
        "动态调节同批延迟权重，哪些负载下更快？",
        size=21,
        weight="bold",
        color=ink,
    )
    f.text(
        0.042,
        0.829,
        "固定 α = 1 为基准    /    毫秒，正值为节省，负值为增加    /    单轮与多轮各档均为 40 组",
        size=12,
        color=muted,
    )
    cm = LinearSegmentedColormap.from_list("gain", [rust, "#F4F7F9", teal])
    for p, (ax, metric, title) in enumerate(
        zip(axes, ("seconds", "wait"), ("平均完成时间节省", "平均排队时间节省"))
    ):
        data = [
            [float(lookup[t, q, k][metric + "_ms_vs1"]) for k in cols] for t, q in keys
        ]
        scale = asinh(250 / 10)
        arr = [[asinh(x / 10) / scale for x in row] for row in data]
        ax.imshow(arr, aspect="auto", cmap=cm, vmin=-1, vmax=1)
        ax.set_title(title, fontsize=14, pad=14, color=ink, weight="bold")
        ax.set_xticks(range(4), ["固定 α = 2", "按批量", "排队保护", "负载自适应权重"])
        ax.xaxis.tick_top()
        ax.set_yticks(range(7), labels if p == 0 else [s.split()[-1] for s in labels])
        ax.tick_params(length=0, labelsize=11, pad=9, colors=ink)
        ax.spines[:].set_visible(False)
        for y, row in enumerate(data):
            for x, v in enumerate(row):
                s = f"{v:+.1f}" if abs(v) >= 0.05 else "0.0"
                ax.text(
                    x,
                    y,
                    s,
                    ha="center",
                    va="center",
                    fontsize=12,
                    color="white" if abs(arr[y][x]) > 0.64 else ink,
                )
            ax.axhline(y + 0.5, color="white", lw=5 if y == 3 else 1.7)
        for x in range(3):
            ax.axvline(x + 0.5, color="white", lw=1.7)
    f.text(
        0.042,
        0.101,
        "单轮按每秒新题数，多轮按每秒新对话数。单轮每秒 60 题时存在积压。色深按非线性刻度表示差值大小。",
        size=10.5,
        color=muted,
    )
    f.text(
        0.042,
        0.049,
        "ConvFinQA 同一批 120 段对话、427 轮问题，共用 8 款 Router 和 5 个种子。耗时来自仿真。",
        size=10.5,
        color=muted,
    )
    f.savefig(OUT / "comparison.png", dpi=160, facecolor="white")
    plt.close(f)


if __name__ == "__main__":
    main()

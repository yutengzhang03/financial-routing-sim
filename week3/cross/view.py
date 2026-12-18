"""Portable visual comparison. No credentials, prompts or network."""

from .common import read, OUT, DATASETS
from .measured import MEASURED, RATES
from pathlib import Path
import json

NAMES = dict(
    jev="Jev 1.14",
    routefm="RouteFM-BGE",
    drex="Drex Max Finance",
    joey="Joey 1",
    decider12="Decider 1.2",
    flash12="Decider Flash 1.2",
    nemotron="Nemotron 8B",
    luna="GPT-6 Luna",
    macro8="八款等权平均",
)


def main():
    rows = read("measured_summary.csv")
    raw = {(x["dataset"], x["router"], float(x["rate"])): x for x in rows}
    payload = dict(
        rows=rows,
        names=NAMES,
        ds=DATASETS,
        rates=RATES,
        types=read("measured_types.csv"),
        scores=read("router_scores.csv"),
    )
    (OUT / "index.html").write_text(
        Path(__file__)
        .with_name("index.html.in")
        .read_text()
        .replace(
            "__DATA__", json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        )
    )
    from .plot import plt, ink, muted, teal
    grid = "#DBE6EC"
    import numpy as np
    from matplotlib.colors import LinearSegmentedColormap

    fig, (a, b) = plt.subplots(
        1, 2, figsize=(14.4, 7), gridspec_kw={"width_ratios": [1, 1.05]}
    )
    fig.subplots_adjust(left=0.135, right=0.967, top=0.712, bottom=0.189, wspace=0.31)
    fig.text(
        0.04,
        0.90,
        "计入同批延迟后，不同路由器能节省多少时间？",
        size=21,
        color=ink,
        weight="bold",
    )
    fig.text(
        0.04,
        0.821,
        "每秒 15 题 · 五次配对回放 · 单题节省毫秒数 = 期望完成时间 − 集群边际延迟策略的完成时间",
        size=12,
        color=muted,
    )
    labels = [
        "routefm",
        "joey",
        "flash12",
        "luna",
        "jev",
        "nemotron",
        "drex",
        "decider12",
        "macro8",
    ]
    vals = np.array(
        [
            [-1000 * float(raw[d, m, 15]["seconds_delta"]) for d in DATASETS]
            for m in labels
        ]
    )
    # Two scales meet at zero. Keep signed numbers in every cell.
    cmap = LinearSegmentedColormap.from_list("delta", ["#f5c7a3", "#f4f7f8", "#086d61"])
    a.imshow(
        np.where(vals > 0, vals / 500, vals / 40),
        cmap=cmap,
        vmin=-1,
        vmax=1,
        aspect="auto",
    )
    a.set_xticks(range(3), DATASETS)
    a.set_yticks(range(len(labels)), [NAMES[x] for x in labels])
    for (i, j), v in np.ndenumerate(vals):
        a.text(
            j,
            i,
            f"{v:+.1f}",
            ha="center",
            va="center",
            color="white" if v > 265 else ink,
            weight="bold" if i in [0, 1, 8] else "normal",
            size=11.2,
        )
    a.axhline(7.5, color="white", lw=3)
    a.set_title(
        "正值代表更快，负值代表更慢（毫秒）",
        size=12.8,
        weight="bold",
        loc="left",
        pad=12,
    )
    b.set_title(
        "每组 40 次对照中，完成更快的次数", size=12.8, weight="bold", loc="left", pad=12
    )
    cols = ["#517C99", teal, "#BE7234"]
    idx = np.arange(3)
    for i, q in enumerate((15, 45, 60)):
        v = [int(raw[d, "macro8", q]["seconds_lower"]) for d in DATASETS]
        bars = b.bar(idx + (i - 1) * 0.26, v, 0.24, color=cols[i], label=f"{q} 题/秒")
        b.bar_label(bars, padding=3, color=ink, fontsize=11)
    b.set_xticks(idx, DATASETS)
    b.set_ylim(0, 44)
    b.set_yticks([0, 10, 20, 30, 40])
    b.legend(frameon=False, ncol=3, loc="upper left", fontsize=10.5)
    b.grid(axis="y", color=grid)
    b.set_axisbelow(True)
    for ax in (a, b):
        ax.tick_params(length=0, pad=7, labelsize=10.4)
        ax.spines[:].set_visible(False)
    fig.text(
        0.04,
        0.055,
        "同一组请求只改变同批权重。左图绿色表示节省，橙色表示增加，深浅分别按两侧范围缩放。路由预测来自实际推理，时延为仿真。",
        size=10.5,
        color=muted,
    )
    fig.savefig(OUT / "measured.png", dpi=155, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    main()

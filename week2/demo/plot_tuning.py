"""Plot the matched runs with python3 -m week2.demo.plot_tuning."""

import csv
from statistics import mean
from .tuning import OUT
from week2.switch.plot import plt, PercentFormatter

with (OUT / "tuning.csv").open() as f:
    rows = list(csv.DictReader(f))
labels = [
    "原假设\n累计 95%",
    "新假设\n累计 94%",
    "原假设\n本步 94%",
    "新假设\n本步 94%",
]
keys = [(0, 0, 95), (1, 0, 94), (0, 1, 94), (1, 1, 94)]


def values(mode, key):
    result = []
    for k in keys:
        group = [
            float(r[key])
            for r in rows
            if r["mode"] == mode
            and tuple(int(r[n]) for n in ("tuned", "local", "threshold")) == k
        ]
        assert len(group) == 5
        result.append(mean(group))
    return result


fig, (a, b) = plt.subplots(1, 2, figsize=(13.2, 5.9))
fig.subplots_adjust(left=0.06, right=0.98, top=0.78, bottom=0.29, wspace=0.22)
for ax, title in [
    (a, "800 项固定并发，三池平均并发槽占用率"),
    (b, "低流量（7.50 项/秒），整题平均耗时与准确率"),
]:
    ax.set_title(title, loc="left", weight="bold", fontsize=13, pad=13)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.spines["bottom"].set_color("#dde6ed")
    ax.axvspan(2.56, 3.44, color="#ebf6f4", zorder=-1)
    ax.set_axisbelow(True)
    ax.grid(axis="y", color="#dae5ec")
    ax.set_xticks(range(4), labels, fontsize=10)
    ax.tick_params(length=0, pad=8)
for j, (m, name, col) in enumerate(
    zip("HML", ("大模型", "中模型", "小模型"), ("#8166c9", "#317abc", "#07836d"))
):
    vals = values("fixed", m)
    bars = a.bar(
        [i + (j - 1) * 0.275 for i in range(4)], vals, 0.25, label=name, color=col
    )
    a.bar_label(
        bars,
        labels=[f"{v:.1%}" if v < 0.9995 else "100%" for v in vals],
        fontsize=8.5,
        padding=3,
    )
a.set_ylim(0, 1.16)
a.set_yticks([0, 0.2, 0.4, 0.6, 0.8, 1])
a.yaxis.set_major_formatter(PercentFormatter(1, 0))
b.set_ylim(0, 160)
b.set_yticks(range(0, 151, 30))
b.set_ylabel("秒", rotation=0, labelpad=9)
bars = b.bar(
    range(4),
    values("paired", "latency"),
    width=0.55,
    color=["#7090a7", "#7090a7", "#417c9d", "#07836d"],
)
b.bar_label(
    bars,
    labels=[
        f"{t:.1f} 秒\n{p:.2%}"
        for t, p in zip(values("paired", "latency"), values("paired", "accuracy"))
    ],
    fontsize=10,
    padding=4,
)
fig.legend(
    *a.get_legend_handles_labels(),
    loc="upper left",
    bbox_to_anchor=(0.05, 0.985),
    frameon=False,
    ncol=3,
    fontsize=12,
)
fig.text(
    0.06,
    0.135,
    "累计口径计入上一轮预计错误风险。本步口径假定上游输入正确，实际作答仍受依赖错误影响。不同解题率假设代表不同模拟情景。",
    fontsize=10.6,
)
fig.text(
    0.06,
    0.071,
    "同一组种子，五次均值。左图压测 15 分钟，前 3 分钟预热。右图持续提交 180 秒，追踪到全部任务完成。",
    fontsize=10,
    color="#45617c",
)
fig.savefig(OUT / "tuning.png", dpi=130, facecolor="white")

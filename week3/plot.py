"""Rebuild all five display panels, using saved offline results only."""

import csv
from week2.switch.plot import plt
from .study import OUT, RATES, SWEEP, MEASURED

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
    "decider12": "#0d6f65",
    "flash12": "#b46826",
    "nemotron": "#627d20",
    "luna": "#017586",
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
    "decider12": "Decider 1.2",
    "flash12": "Flash 1.2",
    "nemotron": "Nemotron 8B",
    "luna": "GPT-6 Luna",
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
        "八种 Router 的速度与准确率对照",
        "ConvFinQA   /   13.33 项新任务/秒     ·     同一批任务，持续提交 180 秒后追踪至完成     ·     五组配对均值",
    )
    fig.subplots_adjust(left=0.15, wspace=0.47)
    labels = list(
        reversed(sorted(MEASURED, key=value) + ["keyword", "simulated", "joint", "H"])
    )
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
    comparison(
        "overhead",
        "计入历史路由耗时，流量升高时各方案需要多久？",
        "按每轮首答计入路由中位数，重新生成沿用原决策。两图单位均为秒，颜色越深表示耗时越长。",
        ["统一 8 ms   /   每秒新任务数", "历史路由耗时   /   每秒新任务数"],
        [f"{r/60:.2f}" for r in RATES],
        [[[value(m, r, 94, h) for r in RATES] for m in MEASURED] for h in (0, 1)],
        "API 时延含网络，RouteFM 使用本地 CPU 计时。并发和输入条件不同，仅用于敏感性分析，不包含 Router 自身排队。",
    )
    thresholds = sorted([94, *SWEEP])
    comparison(
        "thresholds",
        "同一门槛在不同 Router 上会产生不同结果",
        "每秒 13.33 项新任务    ·    每次路由 8 ms    ·    每列为单步首答正确率门槛，颜色越深代表数值越高。",
        ["平均任务耗时（秒）", "整段对话模拟准确率（%）"],
        [f"{t}%" for t in thresholds],
        [
            [
                [
                    value(m, 800, t, 0, metric) * (100 if metric == "accuracy" else 1)
                    for t in thresholds
                ]
                for m in MEASURED
            ]
            for metric in ("mean_s", "accuracy")
        ],
        "预测全部未达标时选预计正确率最高的方案。门槛约束单步预测值，不保证整段最终答对。",
    )
    from statistics import mean

    with (OUT / "window.csv").open() as f:
        samples = list(csv.DictReader(f))

    def avg(m, k):
        return mean(float(r[k]) for r in samples if r["method"] == m)

    order = sorted(MEASURED, key=lambda m: avg(m, "queue"), reverse=True)
    fig, (a, b) = canvas(
        "预热后，哪些路由方案还在积压？",
        "13.33 项新任务/秒    ·    预热 300 秒后观察 180 秒    ·    94% 首答门槛    ·    统一路由耗时 8 ms",
    )
    fig.subplots_adjust(left=0.15, wspace=0.46)
    for ax, k, scale, heading in [
        (a, "queue", 1, "平均排队调用数（条）"),
        (b, "below_target", 100, "选中档位低于门槛的比例（%）"),
    ]:
        ax.set_title(heading, loc="left", size=12, pad=14, weight="bold")
        ax.set_yticks(range(len(order)), [names[m] for m in order])
        vals = [avg(m, k) * scale for m in order]
        ax.grid(axis="x", color="#e5ebf3")
        ax.set_xlim(0, max(vals) * 1.19)
        for y, (m, v) in enumerate(zip(order, vals)):
            ax.barh(y, v, color=palette[m], height=0.53)
            ax.text(v + max(vals) * 0.018, y, f"{v:.2f}", va="center", size=10)
    save(
        fig,
        "window",
        "右图按首答次数统计，用仿真难度和能力表事后核对。低于门槛不等同于实际答错。",
    )
    with (OUT / "classification.csv").open() as f:
        rows = list(csv.DictReader(f))
    detectors = {
        r["model"]: [int(r[k]) for k in ("lookup", "single", "multi", "hits")]
        for r in rows
    }
    totals = [int(rows[0][k]) for k in ("n_lookup", "n_single", "n_multi", "n")]
    with (OUT / "errors.csv").open() as f:
        mae = {
            r["method"]: float(r["mae_pp"])
            for r in csv.DictReader(f)
            if r["action"] == "all"
        }
    detectors_order = sorted(detectors, key=lambda m: detectors[m][-1], reverse=True)
    fig, (a, b) = canvas(
        "判断运算难度与估计答对率，是两个不同的任务",
        "120 段对话    ·    427 轮原题    ·    左图为真实分类结果，右图为相对仿真假设的十档预测误差",
    )
    fig.subplots_adjust(left=0.15, wspace=0.45, top=0.70)
    heat(
        a,
        [[100 * x / n for x, n in zip(detectors[m], totals)] for m in detectors_order],
        ["查值", "单运算", "复合", "总体"],
        "各类命中率（%）",
        detectors_order,
        "#047d77",
        0,
        100,
    )
    b.set_title(
        "平均绝对误差（百分点，越低越好）", loc="left", size=12, pad=12, weight="bold"
    )
    ranking = sorted(MEASURED, key=mae.get, reverse=True)
    b.set_yticks(range(len(ranking)), [names[m] for m in ranking])
    b.set_xlim(0, max(mae.values()) * 1.17)
    b.grid(axis="x", color="#e5ebf3")
    for y, m in enumerate(ranking):
        b.barh(y, mae[m], height=0.54, color=palette[m])
        b.text(mae[m] + 0.2, y, f"{mae[m]:.2f}", va="center", size=10)
    save(
        fig,
        "diagnostics",
        "RouteFM 直接预测十档分数，不参与左图分类。查值、单运算、复合运算各有 147、153、127 轮，分类按原题累计运算数。",
    )


def heat(ax, values, labels, title, models, color, lo, hi, log=False):
    from matplotlib.colors import LinearSegmentedColormap
    import numpy as np

    matrix = np.asarray(values)
    cells = np.log1p(matrix) if log else matrix
    cmap = LinearSegmentedColormap.from_list("steps", ["#f1f6fa", color])
    ax.imshow(cells, cmap=cmap, vmin=lo, vmax=hi, aspect="auto")
    ax.set_title(title, weight="bold", size=12, pad=11, loc="left")
    ax.set_xticks(range(len(labels)), labels)
    ax.xaxis.tick_top()
    ax.set_yticks(range(len(models)), [names[m] for m in models])
    for i, row in enumerate(values):
        for j, n in enumerate(row):
            c = "white" if cells[i, j] > (lo + hi) * 0.5 else ink
            ax.text(j, i, f"{n:.1f}", va="center", ha="center", color=c, size=10.2)
    for y in range(len(models) - 1):
        ax.axhline(y + 0.5, color="white", lw=1.6)
    for x in range(len(labels) - 1):
        ax.axvline(x + 0.5, color="white", lw=1.6)


def comparison(file, title, note, headings, labels, tables, caption):
    import numpy as np

    fig, axes = canvas(title, note)
    fig.subplots_adjust(left=0.145, top=0.63, right=0.97, bottom=0.145, wspace=0.42)
    for idx, ax in enumerate(axes):
        log = file == "thresholds" and idx == 0
        vals = np.asarray(tables[idx] if file == "thresholds" else tables)
        if log:
            vals = np.log1p(vals)
        heat(
            ax,
            tables[idx],
            labels,
            headings[idx],
            MEASURED,
            "#5e4dac" if file == "thresholds" and idx else "#285885",
            vals.min(),
            vals.max(),
            log,
        )
    save(fig, file, caption)


if __name__ == "__main__":
    draw()

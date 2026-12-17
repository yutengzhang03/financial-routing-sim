"""Aggregate independent Poisson runs and plot the 825-user long-run boundary."""

import csv
from collections import defaultdict
from statistics import mean
from pathlib import Path
from .run import ROOT, jobs


def summary():
    groups = defaultdict(list)
    periods = {}
    for name in (
        "grid",
        "ramp",
        "fine",
        "paired",
        "border",
        "validation",
        "hour",
        "hour_edge",
        "hour_zoom",
    ):
        runs = list(csv.DictReader((ROOT / (name + ".csv")).open()))
        specs = list(jobs(name))
        assert len(runs) == len(specs)
        for row, (n, m, s, t, w) in zip(runs, specs):
            assert (n, m, s, t, w) == (
                int(row["users"]),
                tuple(map(int, row["mix"].split("/"))),
                int(row["seed"]),
                int(row["T"]),
                int(row["warmup"]),
            )
            counts = [int(row[k]) for k in ("easy", "middle", "hard")]
            assert sum(counts) == int(row["tasks"]) * 4
            assert all(abs(x - p * sum(counts) / 100) < 26 for x, p in zip(counts, m))
            assert float(row["actual"]) == periods.setdefault(
                (t, w, n, s), float(row["actual"])
            )
            groups[t, n, m].append(row)
    rows = []
    for (t, n, m), b in sorted(groups.items()):

        def avg(k):
            return mean(float(r[k]) for r in b)

        r = dict(duration=t, users=n, mix="/".join(map(str, m)), seeds=len(b))
        for k in (
            "H",
            "M",
            "L",
            "queue",
            "drift",
            "pending",
            "actual",
            "throughput",
            "completion",
            "early",
            "late",
            "qH",
            "qM",
            "qL",
            "latency",
            "accuracy",
            "first_H",
            "first_M",
            "first_L",
        ):
            r[k] = avg(k)
        r["min_util"] = min(r[k] for k in "HML")
        r["slope_min"] = min(float(x["drift"]) for x in b)
        r["slope_max"] = max(float(x["drift"]) for x in b)
        r["near"] = r["min_util"] >= 0.80
        r["steady"] = (
            abs(r["drift"]) <= 1
            and abs(r["completion"] - 1) <= 0.01
            and abs(r["pending"]) <= 1
        )
        rows.append(r)
    with (ROOT / "summary.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print("runs", sum(len(b) for b in groups.values()), "groups", len(groups))
    for r in rows:
        if r["seeds"] >= 3 or (r["near"] and r["steady"]):
            print(
                r["duration"],
                r["users"],
                r["mix"],
                r["seeds"],
                *[round(r[k] * 100, 1) for k in "HML"],
                *[
                    round(r[k], 2)
                    for k in (
                        "queue",
                        "drift",
                        "pending",
                        "completion",
                        "early",
                        "late",
                        "slope_min",
                        "slope_max",
                    )
                ],
                r["steady"],
            )
    return rows, groups


def draw(rows, groups):
    from week2.switch.plot import plt, PercentFormatter

    fig, ax = plt.subplots(
        1, 2, figsize=(13.8, 5.5), gridspec_kw={"width_ratios": [1, 1.1]}
    )
    fig.subplots_adjust(left=0.065, right=0.98, top=0.74, bottom=0.236, wspace=0.22)
    fig.text(
        0.057,
        0.924,
        "固定四步，困难步骤占比从 22% 增至 25%",
        fontsize=19,
        weight="bold",
    )
    fig.text(
        0.057,
        0.86,
        "825 名用户   /   每分钟每人平均一项任务   /   36 : 10 : 2 张卡   /   简单步骤占 45%   /   其余为中等步骤",
        fontsize=11,
        color="#415c71",
    )
    for a, title in zip(ax, ("三池平均并发槽占用率", "每分钟平均等待调用数（条）")):
        a.spines[["top", "left", "right"]].set_visible(False)
        a.spines["bottom"].set_color("#d6dfe6")
        a.set_axisbelow(True)
        a.grid(axis="y", color="#e2e9ef")
        a.tick_params(length=0, pad=6)
        a.set_title(title, loc="left", weight="bold", fontsize=13, pad=12)
    ps = [22, 23, 24, 25]
    picks = [groups[3600, 825, (45, 55 - p, p)] for p in ps]
    for j, (k, c, lab) in enumerate(
        zip("HML", ["#8364bc", "#3677ad", "#07876b"], ["大池", "中池", "小池"])
    ):
        vals = [mean(float(r[k]) for r in b) for b in picks]
        bars = ax[0].bar(
            [i + (j - 1) * 0.27 for i in range(4)], vals, 0.25, color=c, label=lab
        )
        ax[0].bar_label(bars, labels=[f"{y:.0%}" for y in vals], padding=4, fontsize=9)
    ax[0].set_ylim(0, 1.2)
    ax[0].set_yticks([0, 0.2, 0.4, 0.6, 0.8, 1])
    ax[0].set_xticks(range(4), [str(p) + "%" for p in ps])
    ax[0].yaxis.set_major_formatter(PercentFormatter(1, 0))
    ax[0].axhline(0.8, linestyle="--", lw=1, color="#47596b")
    ax[0].legend(
        loc="upper left", ncol=3, frameon=False, fontsize=9, bbox_to_anchor=(0, 1.04)
    )
    for b, p, c in zip(picks, ps, ["#067c74", "#4564b4", "#c28120", "#be4c3f"]):
        x = range(11, 61)
        y = [mean(float(r["min" + str(i)]) for r in b) for i in x]
        ax[1].plot(x, y, color=c, label=str(p) + "%", lw=2)
    ax[1].set_xlim(10, 60)
    ax[1].set_ylim(bottom=0)
    ax[1].legend(loc="upper left", fontsize=9, frameon=False, ncol=2)
    ax[1].set_xlabel("回放时间（分钟）")
    fig.text(
        0.057,
        0.047,
        "每组 3 个新种子，持续 60 分钟，剔除前 10 分钟。虚线表示 80% 占用参考线。数据来自合成步骤仿真。",
        color="#47637b",
        fontsize=10,
    )
    fig.savefig(ROOT / "boundary.png", dpi=140)


if __name__ == "__main__":
    draw(*summary())

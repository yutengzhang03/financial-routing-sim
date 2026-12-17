from summary import *

groups = metrics()
data = summarize(groups)
assert len(data) == 53 and all(r["runs"] == 5 for r in data)
names = {
    "H": "固定大模型 high，36 卡",
    "H48": "固定大模型 high，48 卡",
    "p95H48": "48 卡仅大模型，动态选档 95%",
    "joint": "固定规则路由",
    "model": "只换模型，保持轻档",
    "entry_step": "首问固定模型，只调思考",
    "random": "随机路由",
}


def label(key):
    if key in names:
        return names[key]
    return "期望耗时路由 " + key[1:] + "%"


def table(T, u):
    g = [v for v in data if v["seconds"] == T and v["users"] == u]
    rows = [
        "|策略|准确率|平均耗时（秒）|其中排队（秒）|队列趋势（条/分钟）|",
        "|---|---:|---:|---:|---:|",
    ]
    for r in sorted(g, key=lambda r: r["mean_s"]):
        rows.append(
            f"|{label(r['policy'])}|{r['accuracy']:.2%}|{r['mean_s']:.2f}|{r['wait_s']:.2f}|{r['trend']:+.2f}|"
        )
    return "\n".join(rows)


out = [
    """# 长回答压力场景下，期望耗时路由还有优势吗？

固定 36/9/3 卡、并发上限 24/16/32、每轮 512 个可见输出 token，额外思考另计。所有策略共用 [s132 乐观能力矩阵](../holdout.json)，取相同流量和答题随机数，未使用 W3 的负载权重。另加入把全部 48 张卡用于大模型的容量对照。每组 5 个种子（501–505）。

**415 人、单步 95% 时，主要优势是减少排队，代价是最终准确率略降。** 单步门槛升至 97% 时，短回放中比固定规则快且更准，但持续流量下积压明显。380 人、97% 门槛兼顾准确率、时间和三池占用。370 人时有更多排队余量。

## 一小时连续请求，415 人

前 10 分钟预热。耗时和准确率统计其后 50 分钟内进入的任务，全部追踪至最终回答。队列趋势只统计持续进流时段。过载组的平均任务耗时受窗口长度影响，不能作为稳态延迟。
""",
    table(3600, 415),
    """
## 一小时连续请求，350 人
""",
    table(3600, 350),
    """
## 补充比较，380 人、单步门槛 97%

与上面相同的一小时窗口，改变用户数后的直接对照。全部 48 张卡供固定大模型使用时，仍有持续积压。另用种子 601–605 单独复核 380 人的期望耗时路由，模拟准确率 96.49%，耗时 63.38 秒，平均排队 3.10 条，三池并发占用 90.5% / 84.5% / 85.8%。
""",
    table(3600, 380),
    """
## 补充比较，370 人、单步门槛 97%
""",
    table(3600, 370),
    """
## 180 秒提交窗口，415 人

复用 W2 正式实验的时间口径，不预热。三分钟内模型池尚未完全达到持续运行时的压力。
""",
    table(180, 415),
    """
## 配对比较

下面是期望耗时路由相对各对照的变化。准确率差为百分点，区间按五组配对差的 95% t 区间计算，仅反映种子波动。模拟结果不能用来证明真实能力等价。

|持续时间|人数|单步门槛|对照|准确率差及区间|平均耗时降幅|
|---|---:|---:|---|---:|---:|""",
]
for T, n in [(180, 415), (3600, 415), (3600, 350), (3600, 370), (3600, 380)]:
    for name in ("p95", "p97"):
        for control in ("joint", "H", "H48"):
            if (T, n, name) not in groups or (T, n, control) not in groups:
                continue
            a, b = groups[T, n, name], groups[T, n, control]
            assert [r["stream_id"] for r in a] == [r["stream_id"] for r in b]
            diff = [
                100 * (float(x["accuracy"]) - float(y["accuracy"]))
                for x, y in zip(a, b)
            ]
            m = mean(diff)
            ci = 2.776445 * stdev(diff) / math.sqrt(len(diff))
            saved = 1 - mean(float(x["mean_s"]) for x in a) / mean(
                float(x["mean_s"]) for x in b
            )
            out.append(
                f"|{T//60} 分钟|{n}|{name[1:]}%|{label(control)}|{m:+.2f} [{m-ci:+.2f}, {m+ci:+.2f}]|{saved:.1%}|"
            )
out.append(
    """
## 负载与排队

|人数|单步门槛|大模型并发占用|中模型并发占用|小模型并发占用|平均排队调用数|
|---:|---:|---:|---:|---:|---:|"""
)
rows = read(root / "occupancy.csv") + read(root / "near.csv")
for n, mode in [
    (415, "p95"),
    (415, "p97"),
    (350, "p97"),
    (370, "p97"),
    (380, "p97"),
    (390, "p97"),
]:
    hits = [r for r in rows if int(r["users"]) == n and r["policy"] == mode]
    assert len(hits) == 5
    for r, other in zip(hits, groups[3600, n, mode]):
        assert all(r[k] == other[k] for k in other)
    h, m, l, q = [mean(float(r[k]) for r in hits) for k in ["H", "M", "L", "avgq"]]
    out.append(f"|{n}|{mode[1:]}%|{h:.1%}|{m:.1%}|{l:.1%}|{q:.2f}|")
out.append(
    """
并发槽占用率不代表 GPU 硬件利用率。单步门槛约束预测成功率，整项按最后一问计算。耗时含排队、传递、推理和重试，预测路由还计入每次 8 毫秒的决策开销。改变能力假设会影响所有策略的结论。

[汇总 CSV](summary.csv) · [逐次回放](full.csv) · [门槛扫描](sweep.csv) · [额外对照](extra.csv) · [350 人](lower.csv) · [短窗口](demo.csv) · [并发占用](occupancy.csv) · [临界点](near.csv) · [对应基线](matched.csv) · [独立种子](repeat.csv)

复现时在本目录执行以下命令，仅依赖 Python 标准库和本地 W2 工程。

```sh
for group in demo full sweep extra lower
do
  python3 compare.py "$group" 4
done
python3 occupancy.py
python3 near.py
python3 matched.py
python3 repeat.py
python3 summary.py
python3 brief.py
```
"""
)
(root / "README.md").write_text("\n".join(out))

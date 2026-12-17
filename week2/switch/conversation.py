"""Generate financial dialogue workloads without drawing benchmark questions."""

from dataclasses import dataclass
from random import Random
import re

from week2.baseline.replay import Task
from .policy import BANK, stream
from .mix import CLASS, DEFAULT_MIX, workload, validate

MIX = (55, 35, 10)
RELIABILITY = 0.90
STOP = (0.18, 0.25, 0.33, 0.40, 0.50, 0.60, 0.70, 1.0)
TEMPLATES = {n: tuple(k for k, v in BANK.items() if len(v) >= n) for n in range(1, 9)}
NAMES = ("简单", "中等", "困难")
TOPICS = {
    "基金季报": ("基金规模", "股票市值", "债券市值", "现金余额", "前十大持仓市值"),
    "公司财报": ("营业收入", "营业成本", "研发费用", "销售费用", "净利润"),
    "现金流量": ("销售收款", "采购付款", "经营现金流净额", "资本开支", "现金余额"),
    "信用研究": ("短期借款", "长期借款", "货币资金", "应付债券", "利息费用"),
    "行业配置": (
        "科技持仓市值",
        "消费持仓市值",
        "医药持仓市值",
        "制造业持仓市值",
        "金融持仓市值",
    ),
    "银行经营": ("贷款余额", "存款余额", "不良贷款余额", "利息收入", "拨备余额"),
}
FORMS = (
    (
        "{x}的最新披露值是多少？",
        "原表里{x}的单位是什么？",
        "{x}上期是多少？",
        "帮我找一下{x}的统计口径。",
        "哪一页列出了{x}？",
    ),
    (
        "{x}比上期多了多少？",
        "比较一下{x}和{y}，差额是多少？",
        "算一下{x}最近四期的平均值。",
        "{x}最近两期的变化方向是什么？",
        "把最近三期的{x}从高到低排一下。",
    ),
    (
        "比较{x}和{y}的同比增幅，哪个变化更大？",
        "剔除最大的一期后，{x}的平均值比原来低多少？",
        "如果{x}下降 5%，它与{y}的比值会如何变化？",
        "{x}最近三期的增速是在加快还是放缓？给出依据。",
        "按过去四期的平均增速推算，{x}下期和本期相差多少？",
    ),
)
FOLLOW = (
    (
        "刚才关于{x}的结果，单位是什么？",
        "上面的{x}对应哪个报告期？",
        "刚才用到的{x}在原表哪一行？",
        "能把{x}的结论压缩成一句话吗？",
    ),
    (
        "把刚才的{x}与上年同期对照，差额是多少？",
        "沿用刚才的口径，算一下{x}近两期的均值。",
        "按刚才的口径，{x}跟{y}相比哪个更高？",
        "上面的{x}结论，换成环比怎么看？",
    ),
    (
        "沿用刚才的口径，把{x}的同比增速与{y}对比。",
        "如果调整{x}的基期，刚才的结论还成立吗？分两种情况说明。",
        "假设{x}和{y}分别减少 5% 和 3%，刚才的比较会怎样变化？",
        "用最近三期数据拆解一下{x}的变化，解释主要影响因素。",
    ),
)


@dataclass(frozen=True)
class Dialogue(Task):
    topic: str
    turns: tuple


def signal(question):
    if re.search("增速|增幅|比值|环比|%", question):
        return "ratio"
    if re.search("多了多少|差额|均值|平均|相差|排序|从高到低|哪个更高|变化", question):
        return "math"
    return "lookup"


def generate(task, seed, mix):
    """Independent seeded streams keep arrivals, topics and lengths paired across policies."""
    key = (seed << 32) + task.id
    rng = Random(key + 2**65)
    draws = Random(key + 2**66)
    words = Random(key + 2**67)
    n = 1
    while n < 8 and rng.random() >= STOP[n - 1]:
        n += 1
    template = rng.choice(TEMPLATES[n])
    topic = rng.choice(tuple(TOPICS))
    metrics = TOPICS[topic]
    result = []
    used = set()
    for i in range(n):
        anchor = None
        if not i:
            kind = "首问"
            x = rng.choice(metrics)
        else:
            u = rng.random()
            if u < 0.55:
                kind, anchor = "追问", i - 1
            elif u < 0.85 or i < 2:
                kind = "换角度"
            else:
                kind, anchor = "回看", rng.randrange(i - 1)
            x = (
                result[anchor]["metric"]
                if anchor is not None
                else rng.choice([v for v in metrics if v != result[-1]["metric"]])
            )
        # Draw difficulty separately from intent, length and execution. A linked
        # follow-up can stay at its anchor's difficulty or move in either direction.
        same = draws.random() < 0.20
        sampled = draws.choices(range(3), weights=mix)[0]
        d = result[anchor]["difficulty"] if anchor is not None and same else sampled
        y = words.choice([v for v in metrics if v != x])
        forms = FOLLOW[d] if kind == "追问" else FORMS[d]
        prefix = {
            "首问": "",
            "追问": "",
            "换角度": "换个角度，",
            "回看": f"回到第 {(anchor or 0)+1} 轮，",
        }[kind]
        choices = [prefix + f.format(x=x, y=y) for f in forms]
        question = words.choice([q for q in choices if q not in used] or choices)
        used.add(question)
        result.append(
            dict(
                kind=kind,
                metric=x,
                question=question,
                signal=signal(question),
                difficulty=d,
                parents=[] if anchor is None else [anchor],
            )
        )
    return Dialogue(task.id, template, task.model, task.arrival, topic, tuple(result))


def incoming(users, seed, horizon, mix, synthetic):
    if not synthetic:
        return workload(users, seed, horizon, mix)
    mix = validate(mix)
    return [generate(t, seed, mix) for t in stream(users, seed, horizon)]


def parameters(params):
    mode = params.get("synthetic", False)
    seed = params.get("seed", 101)
    if type(mode) is not bool or type(seed) is not int or not 1 <= seed <= 999999:
        raise ValueError("请指定对话模式和 1–999999 的整数种子")
    return mode, seed, validate(params.get("mix", MIX if mode else DEFAULT_MIX))


def metadata(tasks, synthetic):
    if not synthetic:
        return dict(
            cases=[t.case for t in tasks],
            task_counts=[sum(CLASS[t.case] == i for t in tasks) for i in range(3)],
        )
    return dict(
        cases=[t.topic for t in tasks],
        task_counts=None,
        dialogues=[
            [[s["kind"], s["question"], s["difficulty"], s["parents"]] for s in t.turns]
            for t in tasks
        ],
    )

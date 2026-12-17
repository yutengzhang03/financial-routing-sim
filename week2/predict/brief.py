from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from pathlib import Path
import csv
import json
from pypdf import PdfReader, PdfWriter

fontroot = Path("/System/Library/Fonts")
for key, file in [("CN", "STHeiti Light.ttc"), ("CB", "STHeiti Medium.ttc")]:
    pdfmetrics.registerFont(TTFont(key, str(fontroot / file), subfontIndex=1))
root = Path(__file__).parent / "results"
pdf = Canvas(str(root / "brief.pdf"), pagesize=A4, invariant=1)
pdf.setTitle("质量约束下的期望耗时路由")
w, h = A4
ink = "#172e40"
teal = "#07665f"
muted = "#475f6c"
line = "#c6d8dc"


def txt(x, y, s, size=10, font="CN", color=ink):
    pdf.setFont(font, size)
    pdf.setFillColor(HexColor(color))
    pdf.drawString(x, h - y, s)
    assert x + pdfmetrics.stringWidth(s, font, size) < w - 24, (x, s)


def rule(y):
    pdf.setStrokeColor(HexColor(line))
    pdf.line(34, h - y, w - 34, h - y)


def fill(x, y, b, d, c):
    pdf.setFillColor(HexColor(c))
    pdf.rect(x, h - y - d, b, d, fill=1, stroke=0)


with (root / "summary.csv").open() as f:
    data = {
        (r["mode"], int(r["users"]), float(r["target"])): r for r in csv.DictReader(f)
    }
with (root.parent.parent / "switch/results/summary.csv").open() as f:
    rules = {(r["policy"], int(r["users"])): r for r in csv.DictReader(f)}
    baseline = {k: r for (k, n), r in rules.items() if n == 900}


def entry(y, label, r, comment, accent=False):
    for x, value in zip(
        [39, 203, 288, 372],
        [label, f"{float(r['mean_s']):.2f} 秒", f"{float(r['accuracy']):.2%}", comment],
    ):
        txt(x, y, value, 9.7, "CB" if accent else "CN", teal if accent else ink)
    rule(y + 7)


def chart(name, top):
    pdf.drawImage(
        str(root / name),
        32,
        h - top - 225,
        width=w - 64,
        height=225,
        preserveAspectRatio=True,
        mask="auto",
    )


txt(34, 32, "第二周    /    期望耗时路由    ·    1 / 3", 10, "CB", teal)
txt(34, 66, "同样的三组 GPU，怎样选择下一步？", 22, "CB")
txt(
    34,
    88,
    "10 个模型与思考档位组合。每步比较 10 种单次执行与 90 种带备选的方案，优先选择达标且预期耗时最短的方案。",
    8.9,
)
fill(34, 102, w - 68, 54, "#e9f4f1")
smart = data["predict", 900, 0.95]
joint = baseline["joint"]
delta = float(smart["mean_s"]) - float(joint["mean_s"])
gain = 100 * (float(smart["accuracy"]) - float(joint["accuracy"]))
txt(
    45,
    124,
    f"900 人时，期望耗时路由比固定规则路由{'少用' if delta<0 else '多用'} {abs(delta):.2f} 秒，准确率{'高' if gain>=0 else '低'} {abs(gain):.2f} 个百分点",
    13,
    "CB",
    teal,
)
txt(
    45,
    144,
    f"450 人时两者分别用时 {float(data['predict',450,.95]['mean_s']):.2f} 秒与 {float(rules['joint',450]['mean_s']):.2f} 秒。单步门槛为 95%，两组均使用相同的任务流。",
    9.1,
)
chart("prediction.png", 162)
txt(34, 415, "相同 900 人流量下的四组结果", 13, "CB")
fill(34, 429, w - 68, 23, "#edf2f5")
for x, label in zip(
    [39, 203, 288, 372], ["执行策略", "平均耗时", "任务准确率", "可用信息"]
):
    txt(x, 445, label, 9.5, "CB", muted)
entry(469, "固定强模型", baseline["H"], "仅用大池 9 个四卡副本")
entry(492, "固定规则路由", baseline["joint"], "当轮问句关键词")
entry(515, "期望耗时路由", data["predict", 900, 0.95], "模拟分类信号及当前负载", True)
entry(538, "已知难度对照", data["ideal", 900, 0.95], "当前真实难度及上游错误状态")
txt(34, 571, "哪些因素影响耗时？", 13, "CB")
txt(34, 592, "在模拟概率组中保持同一流量和 95% 单步门槛，每次只改一项。", 9.5)
for i, (k, label) in enumerate(
    [
        ("six", "只给六档"),
        ("no_queue_prediction", "忽略队列与并发"),
        ("no_cache_prediction", "忽略前缀复用"),
    ]
):
    r = data[k, 900, 0.95]
    y = 617 + i * 25
    txt(40, y, label, 10)
    fill(167, y - 9, 264, 10, "#e7eef2")
    fill(
        167,
        y - 9,
        264
        * float(r["mean_s"])
        / max(
            float(data[v, 900, 0.95]["mean_s"])
            for v in ("six", "no_queue_prediction", "no_cache_prediction")
        ),
        10,
        "#527d91",
    )
    txt(442, y, f"{float(r['mean_s']):.2f} 秒    /    {float(r['accuracy']):.2%}", 9.5)
rule(687)
txt(34, 711, "实验边界", 11, "CB", teal)
txt(
    34,
    731,
    "沿用前页 120 段财报问答、相同任务流及五个种子，按整项任务统计。能力矩阵和 80% 难度识别率是情景假设。",
    9,
)
txt(
    34,
    749,
    "理想组也要估算未来的排队和缓存。每步单独最优时，整条任务可能选择不同路径，平均耗时仍可能更高。",
    9,
)
txt(
    34,
    770,
    "成本计入每次决策 8 ms、等待、传递、预填充、生成和可能的重试。所有数据来自本地 CPU 仿真。",
    9,
)
txt(
    34,
    806,
    "复核    week2/predict/results    /    summary.csv    ·    paired.csv    ·    config.json",
    8.5,
    "CN",
    muted,
)
pdf.showPage()
txt(34, 32, "第二周    /    期望耗时路由    ·    2 / 3", 10, "CB", teal)
txt(34, 66, "单步成功率与整项任务准确率相差多少？", 21, "CB")
txt(
    34,
    88,
    "以整项模拟准确率至少 95% 为查询条件，在每组测试过的 14 个单步门槛中，选择平均时间最短的达标点。",
    9.3,
)
chart("frontier.png", 100)
fill(34, 341, w - 68, 23, "#edf2f5")
for x, label in zip(
    [39, 130, 256, 343, 446],
    ["用户数", "预测方式", "单步门槛", "平均耗时", "任务准确率"],
):
    txt(x, 357, label, 9.6, "CB", muted)
with (root / "envelope.csv").open() as f:
    best = [r for r in csv.DictReader(f) if float(r["task_floor"]) == 0.95]
for i, r in enumerate(best):
    y = 382 + i * 21
    for x, v in zip(
        [39, 130, 256, 343, 446],
        [
            f"{int(r['users']):,}",
            "理想概率" if r["mode"] == "ideal" else "模拟概率",
            f"{float(r['step_target']):.1%}",
            f"{float(r['mean_s']):.2f} 秒",
            f"{float(r['accuracy']):.2%}",
        ],
    ):
        txt(
            x,
            y,
            v,
            9.8,
            "CB" if r["users"] == "900" else "CN",
            teal if r["users"] == "900" else ink,
        )
    rule(y + 6)
txt(34, 520, "如何估计回答长度", 12, "CB")
txt(
    34,
    541,
    "按 9 条手写示例的分词数模拟回答。查值 31–46、单运算 62–76、复合运算 74–120 token。",
    9.3,
)
txt(
    34,
    558,
    "额外思考按档位、难度和抽样变化。后续上下文保留采纳的回答，不追加内部思考。",
    9.3,
)
fill(34, 581, w - 68, 141, "#e9f4f1")
txt(46, 605, "决策实例    /    Interpublic 股票回购均价，第二轮", 12, "CB", teal)
cs = json.loads((root / "examples.json").read_text())["t00478"]["predict"]["calls"]
c = next(c for c in cs if c["turn"] == 2)
d = c["decision"]
txt(
    46,
    628,
    f"首答 {d['action']}，预估回答 {d['predicted_visible']}、思考 {d['predicted_thinking']} token。此次实际抽样为回答 {c['visible']}、思考 {c['thinking']} token。",
    9.1,
)
txt(
    46,
    646,
    f"触发重答时用 {d['backup']}。原模型最快达标方案需 {d['stay_s']:.3f} 秒，换模型需重新预填充 {d['input']-d['cache']} token。",
    9.1,
)
txt(
    46,
    674,
    f"{d['first_s']:.3f} + {d['trigger']:.2%} × {d['backup_s']:.3f} ≈ {d['expected_s']:.3f} 秒",
    13.4,
    "CB",
    teal,
)
txt(
    46,
    699,
    f"本步预计答对率 {d['p_final']:.2%}。本次未触发重答，实际耗时不包含备选调用。",
    9.1,
)
txt(34, 750, "下一步    /    W3 接入真实路由器，计入新增等待成本，评估池间自动扩缩容。", 10, "CB")
txt(
    34,
    779,
    "单步决策比较当前可用动作，无法预知后续流量或本次回答的成败。表中是有限候选集上的事后最优参考。",
    8.8,
    "CN",
    muted,
)
txt(
    34,
    804,
    "复核    week2/predict/results    /    envelope.csv    ·    validation.csv    ·    examples.json",
    8.5,
    "CN",
    muted,
)
pdf.showPage()
from statistics import mean
with (root / "distribution.csv").open() as f:
    shares = list(csv.DictReader(f))
with (root / "sustained.csv").open() as f:
    sustained = list(csv.DictReader(f))

txt(34, 32, "第二周    /    期望耗时路由    ·    3 / 3", 10, "CB", teal)
txt(34, 66, "不同难度的步骤，分给了哪些模型？", 21, "CB")
txt(34, 88, "450 人，单步门槛 95%。五组回放合并计数，按真实运算数分组，分别统计首答和异常重试。", 9.5)
fill(34, 104, w - 68, 55, "#e9f4f1")
def value(phase, d, m, level=None):
    return sum(float(r['share']) for r in shares if r['phase']==phase and r['model']==m
               and int(r['difficulty'])==d and (level is None or level==r['level']))
txt(45, 126, f"中模型承担了 {value('first',1,'M'):.1%} 的单运算首答，大模型承担了 {value('retry',1,'H'):.1%} 的单运算重试。", 13, "CB", teal)
txt(45, 146, "每项任务包含多轮，单轮最多重试一次。下表各列独立计算，横线表示该档位没有调用。", 9.5)
xs = [40, 146, 211, 276, 352, 417, 482]
def distrow(y, label, values, accent=False):
    if accent:
        fill(34, y-14, w-68, 21, "#edf2f5")
    for x,v in zip(xs,[label]+values):
        txt(x,y,v,9.4,"CB" if accent else "CN",teal if accent else ink)
distrow(191,"模型与档位", [phase+" · "+d for phase in ("首答","重试") for d in ("简单","中等","困难")],True)
cols=[(phase,d) for phase in ("first","retry") for d in range(3)]
distrow(212, "调用次数", [f"{sum(int(r['calls']) for r in shares if r['phase']==p and int(r['difficulty'])==d):,}" for p,d in cols])
y=235
for m,name in (("L","Qwen3.5-4B"),("M","Qwen4-35B"),("H","DeepSeek-V4-Flash")):
    for level in [None]+list(dict.fromkeys(r['level'] for r in shares if r['model']==m)):
        vals=[value(p,d,m,level) for p,d in cols]
        distrow(y,("    "+level) if level else name,["—" if not v else "<0.1%" if v<.0005 else f"{v:.1%}" for v in vals],level is None)
        y+=21
rule(501)
txt(34, 524, "持续请求下，队列能否保持稳定？", 13, "CB")
txt(34, 544, "独立回放 15 分钟，前 3 分钟预热，取五个种子均值。占用率按运行序列秒数除以总并发槽秒数。", 9.4)
cols=[39,100,195,265,334,405,480]
def loadrow(y,values,header=False):
    if header:fill(34,y-15,w-68,22,"#edf2f5")
    for x,v in zip(cols,values):
        txt(x,y,v,9.2,"CB" if header else "CN",muted if header else ink)
loadrow(572,["人数","策略","大池占用","中池占用","小池占用","平均排队","排队增速¹"],True)
y=596
for n in ("450","900"):
    for method,name in (("joint","固定规则"),("predict","期望耗时")):
        group=[r for r in sustained if r['users']==n and r['policy']==method]
        def avg(k):
            return mean(float(r[k]) for r in group)
        loadrow(y,[n,name]+[f"{avg(k):.1%}" for k in "HML"]+[f"{avg('queue'):,.2f}",f"{avg('drift'):+.3f}"])
        rule(y+6)
        y+=24
txt(34, 703, "¹ 排队增速以条 / 分钟计，按每秒等待调用数做线性拟合。占用率只反映并发槽使用情况。", 9.2, "CN",muted)
txt(34, 737, "450 人时两种策略均未出现持续积压。900 人时期望路由减慢了队列增长，仍未达到稳态。", 10, "CB",teal)
txt(34, 761, "下一步比较按当前任务耗时选模和计入其他任务新增等待的差异。", 9.5)
txt(34, 805, "复核    week2/predict/results    /    distribution.csv    ·    sustained.csv", 8.6,"CN",muted)
pdf.showPage()
pdf.save()

writer = PdfWriter()
for source in [root.parent.parent / "switch/results/brief.pdf", root / "brief.pdf"]:
    writer.append(PdfReader(source))
writer.add_metadata({"/Title": "金融多步骤路由 · 规则基线与质量约束期望耗时路由"})
writer.write(root / "week2.pdf")

from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from pathlib import Path
import csv

fontroot = Path("/System/Library/Fonts")
for key, file in [("CN", "STHeiti Light.ttc"), ("CB", "STHeiti Medium.ttc")]:
    pdfmetrics.registerFont(TTFont(key, str(fontroot / file), subfontIndex=1))
root = Path(__file__).parent / "results"
pdf = Canvas(str(root / "brief.pdf"), pagesize=A4, invariant=1)
pdf.setTitle("固定强模型与金融路由的耗时和准确率")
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
    rows = {(r["policy"], int(r["users"])): r for r in csv.DictReader(f)}
strong, joint, light = [rows[p, 900] for p in ("H", "joint", "model")]
saved = 100 * float(joint["time_saved_fraction"])
loss = 100 * (float(strong["accuracy"]) - float(joint["accuracy"]))
txt(34, 33, "金融多步骤推理    /    第二周实验简报", 10, "CB", teal)
txt(34, 66, "固定强模型与路由策略，平均耗时和准确率如何变化？", 19, "CB")
txt(34, 86, "GPU 固定 36 / 9 / 3 张 H100，每副本并发上限 24 / 32 / 48。固定强模型只用大池 9 个四卡副本。", 9.5)
fill(34, 99, w - 68, 50, "#e9f4f1")
txt(
    45,
    120,
    f"900 人时，固定规则路由平均耗时缩短 {saved:.1f}%，模拟准确率降低 {loss:.2f} 个百分点",
    13,
    "CB",
    teal,
)
txt(
    45,
    138,
    f"固定强模型   {float(strong['mean_s']):.2f} 秒   /   {float(strong['accuracy']):.2%}             固定规则路由   {float(joint['mean_s']):.2f} 秒   /   {float(joint['accuracy']):.2%}",
    10,
)
txt(34, 173, "用户规模对平均耗时与准确率的影响", 13, "CB")
pdf.drawImage(
    str(root / "users.png"), 32, h - 406, width=w - 64, height=226, preserveAspectRatio=True, mask="auto"
)
rule(413)
txt(34, 437, "相同 900 名用户下，七种方案的表现", 13, "CB")
pdf.drawImage(
    str(root / "tradeoff.png"), 32, h - 673, width=w - 64, height=230, preserveAspectRatio=True, mask="auto"
)
rule(680)
txt(34, 702, "怎样读这两张图", 11, "CB", teal)
txt(34, 721, "全程强模型的模拟准确率最高。用户增多后，全部请求集中到大池，排队拉长了耗时。路由可以分担", 9.3)
txt(
    34,
    737,
    f"拥塞。只换模型且保持轻档在 900 人时平均仅耗时 {float(light['mean_s']):.2f} 秒，模拟准确率为 {float(light['accuracy']):.2%}。",
    9.3,
)
txt(
    34,
    762,
    "ConvFinQA 120 段、427 轮。180 秒内提交的每项任务均跟踪至结束，包含排队、切换、推理和重试。",
    8.9,
    "CN",
    muted,
)
txt(
    34,
    778,
    "用户数通过每人平均每分钟一项任务折算。耗时反映有限时段的排队积压，准确率由假设能力矩阵生成。",
    8.9,
    "CN",
    muted,
)
txt(
    34,
    801,
    "数据复核    week2/switch/results    /    runs.csv    ·    summary.csv    ·    paired.csv",
    8.7,
    "CN",
    muted,
)
pdf.showPage()
pdf.save()

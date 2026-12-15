from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from pathlib import Path
import csv
from pypdf import PdfReader, PdfWriter

fontroot = Path("/System/Library/Fonts")
for key, file in [("CN", "STHeiti Light.ttc"), ("CB", "STHeiti Medium.ttc")]:
    pdfmetrics.registerFont(TTFont(key, str(fontroot / file), subfontIndex=1))
root = Path(__file__).parent / "results"
pdf = Canvas(str(root / "brief.pdf"), pagesize=A4, invariant=1)
pdf.setTitle("质量约束下的预测路由")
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
    data = {(r["mode"], int(r["users"]), float(r["target"])): r for r in csv.DictReader(f)}
with (root.parent.parent / "switch/results/summary.csv").open() as f:
    baseline = {r["policy"]: r for r in csv.DictReader(f) if r["users"] == "900"}


def entry(y, label, r, comment, accent=False):
    for x, value in zip(
        [39, 203, 288, 372], [label, f"{float(r['mean_s']):.2f} 秒", f"{float(r['accuracy']):.2%}", comment]
    ):
        txt(x, y, value, 9.7, "CB" if accent else "CN", teal if accent else ink)
    rule(y + 7)


def chart(name, top):
    pdf.drawImage(
        str(root / name), 32, h - top - 225, width=w - 64, height=225, preserveAspectRatio=True, mask="auto"
    )


txt(34, 32, "第二周    /    预测路由    ·    1 / 2", 10, "CB", teal)
txt(34, 66, "同样的三组 GPU，怎样选择下一步？", 22, "CB")
txt(
    34,
    88,
    "10 个模型与思考档位组合。每步比较 10 种单次执行与 90 种带备选的方案，优先选择达标且预期耗时最短的方案。",
    8.9,
)
fill(34, 102, w - 68, 54, "#e9f4f1")
txt(45, 124, "900 人时，模拟概率路由比规则联合切换平均快 8.69 秒", 14, "CB", teal)
txt(
    45,
    144,
    "单步门槛设为 95% 时，整项模拟准确率由 93.07% 升至 94.17%。约 2.29% 的步骤没有达到门槛的候选方案。",
    9.1,
)
chart("prediction.png", 162)
txt(34, 415, "相同 900 人流量下的四组结果", 13, "CB")
fill(34, 429, w - 68, 23, "#edf2f5")
for x, label in zip([39, 203, 288, 372], ["执行策略", "平均耗时", "任务准确率", "可用信息"]):
    txt(x, 445, label, 9.5, "CB", muted)
entry(469, "固定强模型", baseline["H"], "仅用大池 7 个四卡副本")
entry(492, "规则联合切换", baseline["joint"], "当轮问句关键词")
entry(515, "模拟概率路由", data["predict", 900, 0.95], "模拟分类信号及当前负载", True)
entry(538, "理想概率路由", data["ideal", 900, 0.95], "当前真实难度及上游错误状态")
txt(34, 571, "哪些因素影响耗时？", 13, "CB")
txt(34, 592, "在模拟概率组中保持同一流量和 95% 单步门槛，每次只改一项。", 9.5)
for i, (k, label) in enumerate(
    [("six", "只给六档"), ("no_queue_prediction", "忽略队列与并发"), ("no_cache_prediction", "忽略前缀复用")]
):
    r = data[k, 900, 0.95]
    y = 617 + i * 25
    txt(40, y, label, 10)
    fill(167, y - 9, 264, 10, "#e7eef2")
    fill(167, y - 9, 264 * float(r["mean_s"]) / 20, 10, "#527d91")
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
txt(34, 770, "成本计入每次决策 8 ms、等待、传递、预填充、生成和可能的重试。所有数据来自本地 CPU 仿真。", 9)
txt(
    34,
    806,
    "复核    week2/predict/results    /    summary.csv    ·    paired.csv    ·    config.json",
    8.5,
    "CN",
    muted,
)
pdf.showPage()
txt(34, 32, "第二周    /    预测路由    ·    2 / 2", 10, "CB", teal)
txt(34, 66, "单步成功率与整项任务准确率相差多少？", 21, "CB")
txt(
    34,
    88,
    "以整项模拟准确率至少 95% 为查询条件，在每组测试过的 14 个单步门槛中，选择平均时间最短的达标点。",
    9.3,
)
chart("frontier.png", 100)
fill(34, 341, w - 68, 23, "#edf2f5")
for x, label in zip([39, 130, 256, 343, 446], ["用户数", "预测方式", "单步门槛", "平均耗时", "任务准确率"]):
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
        txt(x, y, v, 9.8, "CB" if r["users"] == "900" else "CN", teal if r["users"] == "900" else ink)
    rule(y + 6)
txt(34, 520, "理论参考的适用范围", 12, "CB")
txt(
    34,
    541,
    "900 人时两组都选中 96% 的单步门槛。理想组 18.04 秒，模拟组 25.11 秒，相差 7.07 秒。该结果仅适用于",
    9.3,
)
txt(
    34,
    558,
    "本次扫描和给定样本。换五个随机种子复核，理想组得到 94.85%，模拟组为 95.34%，门槛仍需独立校准。",
    9.3,
)
fill(34, 581, w - 68, 141, "#e9f4f1")
txt(46, 605, "决策实例    /    Interpublic 股票回购均价，第二轮", 12, "CB", teal)
txt(
    46,
    628,
    "前一轮使用大模型 off。同池可行方案预计需 4.13 秒。切到中模型 high 后，完整重建 472 个输入 token，",
    9.1,
)
txt(46, 646, "预计首次耗时 1.93 秒。若检出异常，以大模型 max 重试。预计触发率 18.92%，重试需 8.22 秒。", 9.1)
txt(46, 674, "1.93 + 18.92% × 8.22 ≈ 3.48 秒", 13.4, "CB", teal)
txt(46, 699, "综合成功率估计为 95.17%，预计节省 0.65 秒。该次抽样触发了重试，单次实际时间会偏离期望。", 9.1)
txt(34, 750, "下一步    /    W3 用真实开源与闭源路由服务检验预测误差、概率校准与跨任务表现。", 10, "CB")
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
pdf.save()

writer = PdfWriter()
for source in [root.parent.parent / "switch/results/brief.pdf", root / "brief.pdf"]:
    writer.append(PdfReader(source))
writer.add_metadata({"/Title": "金融多步骤路由 · 规则基线与质量约束预测路由"})
writer.write(root / "week2.pdf")

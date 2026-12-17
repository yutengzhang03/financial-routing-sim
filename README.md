# Finroute · 金融多步骤联合路由

**W2 当前 Demo** · [高档分流与一小时对照](week2/demo/EFFORT.md) · [仿真界面](week2/demo/preview/main.png) · [改动前备份](archive/W2-before-cluster-only.zip)

**此前假设与对照** · [800 人长度与负载](week2/demo/TOKEN_LOAD.md) · [模拟用户对话与难度识别](week2/demo/DIALOGUES.md) · [切换前备份](archive/W2-before-user-dialogues.zip) · [解题率微调](week2/demo/REFINEMENT.md) · [微调前备份](archive/W2-before-step-adjustment.zip) · [解题率与门槛联合调整](week2/demo/TUNING.md) · [用户重新生成与演示说明](week2/demo/README.md) · [改动前备份](archive/W2-before-user-regen.zip)

**历史实验** · [高负载数据与能力矩阵](week2/answer_mix/README.md) · [对比图](week2/answer_mix/results/comparison.png) · [变更前备份](archive/W2-before-rebalance.zip)

**前版短回答实验** · [新版持续流量复核](week2/predict/results/sustained.csv) · [各池组批与 TP2 对照](week2/batching/README.md) · [回答和思考长度](week2/lengths/README.md) · [第二周合并汇报](week2/predict/results/week2.pdf) · [规则路由基线](week2/switch/README.md) · [质量约束下的预测路由](week2/predict/README.md) · [四周计划](PLAN.md)

在仓库根目录运行 `python3 -m week2.demo`，打开 [本机演示](http://127.0.0.1:8954)。运行只需 Python 3.10+ 标准库。右上角“分流与实验”可查看当前首答 / 重新生成分布和一小时高档分流对照。[新版预览](回流预览.mp4) · [旧版备份](archive/W2-before-quality-v2.zip)。[演示说明](week2/demo/README.md)

**第二周第一阶段**保留同模型多轮基线。[一页简报](week2/d5/week2-brief.pdf) · [三模型服务参数](week2/README.md) · [分池基线](week2/d3/README.md) · [原混跑与速度敏感性](week2/d4/README.md)

| 文件 | 用途 |
|---|---|
| [week1_batch/README.md](week1_batch/README.md) | 连续batch版运行入口与结果 |
| [week1/README.md](week1/README.md) | 上一版基线 |
| [PLAN.md](PLAN.md) | 当前决定与下一步工作 |
| [SOURCES.md](SOURCES.md) | 已知证据、来源和缺口 |
| [ASSUMPTION_REGISTER.md](ASSUMPTION_REGISTER.md) | 待逐项加入的假设角度 |
| [backgroud-prompt.txt](backgroud-prompt.txt) | 用户背景原稿 |

本地打开 `week1_batch/results/report.html` 查看连续batch、吞吐、排队与新旧对照；[简要结果](week1_batch/results/REPORT.md)。

`gf2`独立管理仿真；旧`gf`及真实API实验保持独立。原详细笔记保留在Git历史中。密钥、模型权重、环境和真实API运行数据不提交；公开题目衍生特征与理论仿真结果随实验分支保存。

## 交互展示 · Finroute Studio

`python3 -m demo.server` 启动后打开终端打印的地址。当前只显示动态路由页面，支持难度优先与随机路由；[运行与数值口径](demo/README.md)。

第一周调研汇报：[精简主稿](docs/WEEK1_RESEARCH_BRIEF.md) · [来源与口径附录](docs/WEEK1_RESEARCH_EVIDENCE.md)。按业务问题、调研证据、选型取舍和验证结果讲述，Demo放最后。

当前三档配置、Qwen3.5-4B的H100吞吐依据和配对实验见[三模型报告](docs/THREE_TIER.md)。启动 `python3 -m demo.server` 可回放相同服务模型的三池请求流。

# Financial Routing Simulation

**启动第二周动态演示**：在仓库根目录运行 `python3 -m week2.demo`，打开 [本机演示](http://127.0.0.1:8950)。[回放操作与数据口径](week2/demo/README.md)

金融模型路由与共享GPU排队的理论仿真。参数优先采用公开证据，缺口明确假设，逐步增加复杂度。

**第二周** · 48 张 H100，三模型多轮财报问答。任务入口锁定模型，每步调整思考量。查看[一页简报](week2/d5/week2-brief.pdf)、[三模型服务参数](week2/README.md)、[分池基线](week2/d3/README.md)与[混跑和速度敏感性](week2/d4/README.md)。原单轮演示沿用第一周参数。

| 文件 | 用途 |
|---|---|
| [week1_batch/README.md](week1_batch/README.md) | 连续batch版运行入口与结果 |
| [week1/README.md](week1/README.md) | 上一版基线 |
| [PLAN.md](PLAN.md) | 当前决定与下一步工作 |
| [SOURCES.md](SOURCES.md) | 已知证据、来源和缺口 |
| [ASSUMPTION_REGISTER.md](ASSUMPTION_REGISTER.md) | 待逐项加入的假设角度 |
| [backgroud-prompt.txt](backgroud-prompt.txt) | 用户背景原稿 |

本地打开 `week1_batch/results/report.html` 查看连续batch、吞吐、排队与新旧对照；[简要结果](week1_batch/results/REPORT.md)。模型质量约束仍留后续。

`gf2`独立管理仿真；旧`gf`及真实API实验保持独立。原详细笔记保留在Git历史中。密钥、模型权重、环境和真实API运行数据不提交；本轮纯合成仿真配置与结果随实验分支保存。

## 交互展示 · Finroute Studio

`python3 -m demo.server` 启动后打开终端打印的地址。当前只显示动态路由页面，支持难度优先与随机路由；[运行与数值口径](demo/README.md)。

第一周调研汇报：[精简主稿](docs/WEEK1_RESEARCH_BRIEF.md) · [来源与口径附录](docs/WEEK1_RESEARCH_EVIDENCE.md)。按业务问题、调研证据、选型取舍和验证结果讲述，Demo放最后。

当前三档配置、Qwen3.5-4B的H100吞吐依据和配对实验见[三模型报告](docs/THREE_TIER.md)。启动 `python3 -m demo.server` 可回放相同服务模型的三池请求流。

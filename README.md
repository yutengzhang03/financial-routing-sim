# Financial Routing Simulation

金融模型路由与共享GPU排队的理论仿真。参数优先采用公开证据，缺口明确假设，逐步增加复杂度。

**状态：第一周仿真已实现，位于 `w1-sim` 分支。** 48×H100 SXM80GB，单轮；目标部署为DeepSeek-V4-Flash与Qwen4-35B-A3B-FP8，质量强弱尚未验证。

| 文件 | 用途 |
|---|---|
| [week1/README.md](week1/README.md) | 运行入口、实验与结果报告 |
| [PLAN.md](PLAN.md) | 当前决定与下一步工作 |
| [SOURCES.md](SOURCES.md) | 已知证据、来源和缺口 |
| [ASSUMPTION_REGISTER.md](ASSUMPTION_REGISTER.md) | 待逐项加入的假设角度 |
| [backgroud-prompt.txt](backgroud-prompt.txt) | 用户背景原稿 |

本地打开 `week1/results/report.html` 查看完整图表和实验筛选；先看 [简要结果](week1/results/REPORT.md)。下一步根据敏感性结果补证据，再加入质量约束。

`gf2`独立管理仿真；旧`gf`及真实API实验保持独立。原详细笔记保留在Git历史中。密钥、模型权重、环境和真实API运行数据不提交；本轮纯合成仿真配置与结果随实验分支保存。

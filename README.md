# Financial Routing Simulation

金融模型路由与共享GPU排队的理论仿真。参数优先采用公开证据，缺口明确假设，逐步增加复杂度。

**状态：资料调研；新版仿真尚未实现。** 首轮GPU用H100；模型候选为DeepSeek-V4-Flash和Qwen4-35B-A3B，强弱角色待验证。

| 文件 | 用途 |
|---|---|
| [PLAN.md](PLAN.md) | 当前决定与下一步工作 |
| [SOURCES.md](SOURCES.md) | 已知证据、来源和缺口 |
| [ASSUMPTION_REGISTER.md](ASSUMPTION_REGISTER.md) | 待逐项加入的假设角度 |
| [backgroud-prompt.txt](backgroud-prompt.txt) | 用户背景原稿 |

下一步：完成金融请求长度表和两模型的H100部署/服务性能表，再推导容量。

`gf2`独立管理仿真；旧`gf`及真实API实验保持独立。原详细笔记保留在Git历史中。密钥、模型权重、环境和运行数据默认不提交。

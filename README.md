# Finroute · 金融多轮问答的模型路由与集群调度

Finroute 在相同的金融问答流量下比较模型选择、思考强度和集群调度方式。路由模型判断任务需求，调度器结合排队、组批和前缀缓存决定由哪个模型执行。你可以在控制台追踪一轮请求，也可以用配对回放比较整段对话的质量、等待和完成时间。

[启动控制台](#快速开始) · [第四周使用指南](week4/docs/GUIDE.md) · [决策模型对照](defense/decision/README.md) · [服务容量](defense/decision/comparison/README.md) · [复现实验](defense/decision/REPRODUCE.md)

## 快速开始

在仓库根目录使用 Python 3.10 或更高版本启动控制台。

```bash
python3 -m finroute
```

在 macOS 或 Linux 上也可以直接运行 `./finroute.py`。打开 [Finroute 控制台](http://127.0.0.1:8956)。端口被占用时可通过 `--port` 指定其他端口。按 `Ctrl+C` 停止服务。

第一次使用，建议从一次配卡对照开始。

1. 在[方案对比](http://127.0.0.1:8956/#compare)中切换到「配卡与性能」，点击「运行配卡对照」，对同一批请求比较两种 GPU 分配方案。
2. 在[性能监控](http://127.0.0.1:8956/#monitor)中点击排队曲线的峰值，选择「定位请求」。
3. 打开一段对话，逐轮查看候选模型的预测答对率、预计耗时和实际仿真结果，了解调度器为什么选择该档位。

![Finroute 集群概览，展示完成时间、模拟准确率、排队时间、吞吐和模型池负载](week4/docs/preview/overview.png)

## 控制台导航

| 任务 | 控制台入口 | 说明与示例 |
|---|---|---|
| 查看集群状态与动态分流 | [集群概览](http://127.0.0.1:8956/#home) · [调度实况](http://127.0.0.1:8956/#play) | [使用说明](week4/docs/GUIDE.md) · [实况预览](week4/docs/preview/flow.png) |
| 调整 Router、质量门槛、思考档位与 GPU 配额 | [路由策略](http://127.0.0.1:8956/#policy) | [示例方案](week4/examples/) · [动态权重公式](week3/alpha/README.md) |
| 设置设备、吞吐、任务长度与峰谷流量 | [任务与流量](http://127.0.0.1:8956/#sim) · [硬件与性能](http://127.0.0.1:8956/#hardware) | [流量设计](docs/W4_TRAFFIC.md) · [性能曲线示例](week4/examples/h100-curve-example.json) |
| 从延迟峰值追查单轮决策 | [性能监控](http://127.0.0.1:8956/#monitor) · [请求追踪](http://127.0.0.1:8956/#trace) | [候选评分与耗时分解](week4/docs/preview/details.png) |
| 保存配置、回看历史与比较方案 | [方案与记录](http://127.0.0.1:8956/#history) · [方案对比](http://127.0.0.1:8956/#compare) | [A/B 对照预览](week4/docs/preview/ab.png) · [90 次实验明细](week4/results/grid.csv) |
| 测试 GPU、训练与评测 Router | [测试与评测](http://127.0.0.1:8956/#lab) | [数据格式与命令行](week4/lab/README.md) · [自有任务模板](week4/lab/examples/unanswered.json) · [GPU 测试样例](week4/lab/examples/gpu.json) |

## 从哪里开始读实验

| 想了解的问题 | 入口 | 数据范围 |
|---|---|---|
| 同一个问题换路由器会怎样？ | [七款决策模型](defense/decision/README.md) · [配对结果](defense/decision/comparison/router_pairs.csv) | 固定部署、问题和请求流，分别比较仅路由和集群优化 |
| 排队和完成时间能降低多少？ | [服务与容量对照](defense/decision/comparison/README.md) · [指标](defense/decision/comparison/metrics.csv) | 固定 Decider 1.2，比较策略与三档流量 |
| 如何用自己的题目和硬件？ | [测试与评测](week4/lab/README.md) · [GPU 预设](week4/docs/GPU_PRESETS.md) | 任务判分、分组、GPU 分阶段计时与吞吐曲线导入 |
| 较早的对照与报告在哪里？ | [实验索引](defense/EXPERIMENTS.md) · [研究记录](docs/README.md) | 保留各次研究的模型池、计时方法和原始结果 |

主回放基于 ConvFinQA 的 120 段对话、427 轮问题。路由判断来自本机推理或历史 API 请求。执行模型的正误、排队和完成时间来自仿真。控制台沿用第三周的预测集，决策模型复评采用独立的七款候选。复现结果时请先核对路由器、负载与计时方法。

## 项目导航

| 阶段 | 研究与实现 | 实验与汇报 |
|---|---|---|
| [W1 · 单轮推理与集群容量](week1/README.md) | [单轮基线](week1/BASELINE.md) · [模型选型与部署](docs/THREE_TIER.md) · [连续组批](week1/batch/README.md) | [调研简报](docs/WEEK1_RESEARCH_BRIEF.md) · [实验结果](week1/batch/results/REPORT.md) · [汇报 PPT](week1/Week1-金融大模型路由-白底版.pptx) |
| [W2 · 多轮模型与思考强度路由](week2/README.md) | [多轮基线](week2/BASELINE.md) · [题库与 Token 统计](week2/benchmark/README.md) · [固定规则](week2/switch/README.md) · [期望耗时路由](week2/predict/README.md) | [对照实验](week2/studies/README.md) · [演示视频](week2/demo/preview/回流预览.mp4) · [汇报 PPT](week2/Week2-金融多步骤任务的模型与思考强度路由.pptx) |
| [W3 · Router 评测与集群调度](week3/README.md) | [模型评测](week3/ROUTERS.md) · [八款 Router 对照](week3/results/routers.png) · [集群边际延迟](week3/lab/README.md) · [负载自适应权重](week3/alpha/README.md) | [交互报告](week3/lab/results/index.html) · [技术报告 PDF](week3/report/week3-report.pdf) · [汇报 PPT](week3/Week3-多轮财报问答中的八种路由器对比.pptx) |
| [W4 · 路由控制台与可观测性](week4/README.md) | [使用指南](week4/docs/GUIDE.md) · [路由引擎](week4/simulation/engine.py) · [配置与容量校验](week4/simulation/config.py) · [测试与评测工具](week4/lab/README.md) | [配对实验脚本](week4/benchmark.py) · [实验数据](week4/results/grid.csv) · [控制台预览](week4/docs/preview/) |

[答辩工作](defense/README.md) · [实验档案](defense/EXPERIMENTS.md) · [项目计划](PLAN.md) · [调研文档](docs/README.md) · [仿真假设](docs/ASSUMPTION_REGISTER.md) · [资料来源](docs/SOURCES.md)

### 独立演示

| 演示 | 启动命令 | 本机地址 |
|---|---|---|
| [W2 多步路由](week2/demo/README.md) | `python3 -m week2.demo` | [打开 W2](http://127.0.0.1:8954) |
| [W3 路由模型对照](week3/demo/README.md) | `python3 -m week3.demo` | [打开 W3](http://127.0.0.1:8955) |

## 回归检查

```bash
python3 -m unittest discover
node --test week2/demo/tests/*.mjs week4/tests/*.mjs
```

Python 测试覆盖四周仿真。前端测试需要 Node.js。

# Finroute · 金融多轮问答的模型路由与集群调度

Finroute 在相同的金融问答流量下比较模型选择、思考强度和集群调度方式。路由模型判断任务需求，调度器结合排队、组批和前缀缓存决定由哪个模型执行。你可以在控制台追踪一轮请求，也可以用配对回放比较整段对话的质量、等待和完成时间。

[启动控制台](#启动控制台) · [控制台使用指南](week4/docs/GUIDE.md) · [路由与调度架构](#路由与调度架构) · [实验代码](#项目导航)

## 路由与调度架构

每轮提问时，[路由模型](week3/router.py)为 10 种「模型 × 思考强度」组合评分。[调度器](week4/simulation/engine.py)结合排队、组批和缓存状态，在质量达标的组合中选出本轮方案。图中橙色路径表示本轮选用了 Qwen4-35B-A3B 的高思考档。

![Finroute 多模型路由与集群调度架构。用户问题和对话历史用于预测答对率，集群状态用于估算当前请求的耗时和同批请求的额外等待，执行后更新状态。](assets/routing-architecture.svg)

## 启动控制台

在仓库根目录使用 Python 3.10 或更高版本启动控制台。

```bash
python3 -m finroute
```

第一次使用，建议从一次配卡对照开始。

1. 在[方案对比](http://127.0.0.1:8956/#compare)中切换到「配卡与性能」，点击「运行配卡对照」，对同一批请求比较两种 GPU 分配方案。
2. 在[性能监控](http://127.0.0.1:8956/#monitor)中点击排队曲线的峰值，选择「定位请求」。
3. 打开一段对话，逐轮查看候选模型的预测答对率、预计耗时和实际仿真结果，了解调度器为什么选择该档位。

![Finroute 控制台演示，依次展示集群概览、调度实况、性能监控和请求追踪](assets/finroute-console.gif)

主回放基于120 段对话、427 轮问题。执行模型的正误、排队和完成时间来自仿真。

实验生成的预测、校准文件、报表与演示材料保存在本地。仓库保留仿真代码、配置及运行所需的输入。

没有本地路由记录时，演示默认使用模拟预测。真实路由回放需要先通过 [数据准备](week3/prepare.py) 和 [预测导入](week3/import_full.py) 生成本地输入。历史对照测试需要相应的本地实验档案。

## 项目导航

| 模块 | 实验代码 |
|---|---|
| [W1 · 单轮路由](week1/) | [请求流](week1/workload.py) · [排队仿真](week1/engine.py) |
| [W2 · 多步路由](week2/) | [模型切换](week2/switch/policy.py) · [动作选择](week2/predict/solver.py) |
| [W3 · 集群调度](week3/) | [路由接口](week3/router.py) · [调度策略](week3/lab/ideal.py) · [动态权重](week3/alpha/policy.py) |
| [W4 · 路由控制台](week4/) | [仿真引擎](week4/simulation/engine.py) · [硬件与评测](week4/lab/README.md) |
| [答辩实验](defense/) | [路由复评](defense/decision/replay.py) · [调度与容量](defense/decision/comparison/bench.py) |

### 独立演示

| 演示 | 启动命令 | 本机地址 |
|---|---|---|
| [W1 单轮路由](week1/demo/README.md) | `python3 -m week1.demo.server` | [打开 W1](http://127.0.0.1:8949) |
| [W2 多步路由](week2/demo/README.md) | `python3 -m week2.demo` | [打开 W2](http://127.0.0.1:8954) |
| [W3 集群调度](week3/demo/README.md) | `python3 -m week3.demo` | [打开 W3](http://127.0.0.1:8955) |
| [W4 路由控制台](week4/docs/GUIDE.md) | `python3 -m finroute` | [打开 W4](http://127.0.0.1:8956) |

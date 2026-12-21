# Finroute · 金融任务路由仿真

以 48 张 H100 为默认仿真环境，对比大、中、小模型的路由、思考强度、平均耗时和任务准确率。演示运行在本机 CPU 上，不调用外部模型。结果只描述当前仿真假设。

## 本机演示

在仓库根目录使用 Python 3.10 或以上版本运行。各周可以在不同终端同时启动，按 Ctrl+C 停止对应服务。

|演示|启动命令|本机地址|
|---|---|---|
|[W4 路由控制台](week4/README.md)|`python3 -m week4`|[打开 W4](http://127.0.0.1:8956)|
|[W2 多步路由](week2/demo/README.md)|`python3 -m week2.demo`|[打开 W2](http://127.0.0.1:8954)|
|[W3 路由模型对照](week3/demo/README.md)|`python3 -m week3.demo`|[打开 W3](http://127.0.0.1:8955)|

**W4 数据工具**　[测试与评测中心](http://127.0.0.1:8956/#lab) · [GPU 测试与性能导入、Router 训练和自有任务评测](week4/lab/README.md)

**W4 快速演示**　进入「方案对比」选择「运行配卡对照」，再从「性能监控」点击负载峰值并选择「定位请求」。[图文说明](week4/README.md) · [90 次配对仿真](week4/results/grid.csv)

W3 也支持原命令 `python3 -m week3`。默认使用 GPT-6 Luna、动态 α（负载自适应权重）、高流量和 36 / 10 / 2 卡。可切换至用户交互模式，按人数和节奏模拟请求。按 Ctrl+C 停止服务。

[第三周汇报 PPT](week3/Week3-多轮财报问答中的八种路由器对比.pptx) · [交互实验汇报](week3/lab/results/index.html) · [实验方法](week3/lab/README.md) · [W3 初版评测](week3/README.md) · [Router 对比图](week3/results/routers.png) · [W2 历史预览](week2/demo/preview/回流预览.mp4)

## 项目导航

| 目录 | 内容 |
|---|---|
| [week1](week1/README.md) | 单轮基线、[连续组批](week1/batch/README.md)和[第一周演示](week1/demo/README.md) |
| [week2](week2/README.md) | 多轮金融问答、[固定规则](week2/switch/README.md)、[期望耗时路由](week2/predict/README.md)和[对照实验](week2/studies/README.md) |
| [week3](week3/README.md) | 八个 Router 的 427 轮离线预测、阈值扫描、路由开销与队列对照 |
| [week4](week4/README.md) | 路由策略、仿真控制、可观测性、请求追踪、性能参数与 A/B 对照 |
| [docs](docs/README.md) | 调研、假设、资料来源和后续仿真设计 |
| [PLAN.md](PLAN.md) | 四周工作安排与进展 |

第一周演示单独运行 `python3 -m week1.demo.server`，打开 [单轮路由](http://127.0.0.1:8949)。

## 回归检查

```bash
python3 -m unittest discover
node --test week2/demo/tests/*.mjs
```

Python 测试覆盖四周仿真，前端测试需要 Node.js。图表重建依赖见各实验说明。

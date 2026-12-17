# Finroute · 金融任务路由仿真

在 48 张 H100 的假设环境中，对比大、中、小模型的路由、思考强度、平均耗时和任务准确率。演示运行在本机 CPU 上，不调用外部模型。结果只描述当前仿真假设。

## 运行当前 Demo

在仓库根目录使用 Python 3.10 或以上版本运行以下命令。

```bash
python3 -m week2.demo
```

打开 [集群调度](http://127.0.0.1:8954)。默认使用高流量、36 / 10 / 2 卡和 94% 首答门槛。按 Ctrl+C 停止服务。

[运行说明](week2/demo/README.md) · [视频预览](week2/demo/preview/回流预览.mp4) · [高档思考分流实验](week2/demo/EFFORT.md)

## 项目导航

| 目录 | 内容 |
|---|---|
| [week1](week1/README.md) | 单轮基线、[连续组批](week1/batch/README.md)和[第一周演示](week1/demo/README.md) |
| [week2](week2/README.md) | 多轮金融问答、[固定规则](week2/switch/README.md)、[期望耗时路由](week2/predict/README.md)和[对照实验](week2/studies/README.md) |
| [docs](docs/README.md) | 调研、假设、资料来源和后续仿真设计 |
| [PLAN.md](PLAN.md) | 四周工作安排与进展 |

第一周演示单独运行 `python3 -m week1.demo.server`，打开 [单轮路由](http://127.0.0.1:8949)。

## 回归检查

```bash
python3 -m unittest discover
node --test week2/demo/tests/*.mjs
```

Python 测试覆盖两周仿真，前端测试需要 Node.js。图表重建依赖见各实验说明。

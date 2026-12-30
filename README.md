# Finroute · 金融问答的模型路由与集群调度

在仓库根目录使用 Python 3.10 或更高版本启动演示。

实验生成的预测、校准文件、报表与演示材料保存在本地。仓库保留仿真代码、配置及运行所需的输入。

## 项目导航

| 模块 | 实验代码 |
|---|---|
| [W1 · 单轮路由](week1/) | [请求流](week1/workload.py) · [排队仿真](week1/engine.py) |
| [W2 · 多步路由](week2/) | [模型切换](week2/switch/policy.py) · [动作选择](week2/predict/solver.py) |

### 独立演示

| 演示 | 启动命令 | 本机地址 |
|---|---|---|
| [W1 单轮路由](week1/demo/README.md) | `python3 -m week1.demo.server` | [打开 W1](http://127.0.0.1:8949) |
| [W2 多步路由](week2/demo/README.md) | `python3 -m week2.demo` | [打开 W2](http://127.0.0.1:8954) |

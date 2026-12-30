# Finroute · 金融问答的模型路由与集群调度

在仓库根目录使用 Python 3.10 或更高版本启动演示。

实验生成的预测、校准文件、报表与演示材料保存在本地。仓库保留仿真代码、配置及运行所需的输入。

没有本地路由记录时，演示默认使用模拟预测。真实路由回放需要先通过 [数据准备](week3/prepare.py) 和 [预测导入](week3/import_full.py) 生成本地输入。历史对照测试需要相应的本地实验档案。

## 项目导航

| 模块 | 实验代码 |
|---|---|
| [W1 · 单轮路由](week1/) | [请求流](week1/workload.py) · [排队仿真](week1/engine.py) |
| [W2 · 多步路由](week2/) | [模型切换](week2/switch/policy.py) · [动作选择](week2/predict/solver.py) |
| [W3 · 集群调度](week3/) | [路由接口](week3/router.py) · [调度策略](week3/lab/ideal.py) · [动态权重](week3/alpha/policy.py) |
| [W4 · 路由控制台](week4/) | [仿真引擎](week4/engine.py) · [硬件与评测](week4/lab/README.md) |
| [答辩实验](defense/) | 路由复评 · 调度与容量 |

### 独立演示

| 演示 | 启动命令 | 本机地址 |
|---|---|---|
| [W1 单轮路由](week1/demo/README.md) | `python3 -m week1.demo.server` | [打开 W1](http://127.0.0.1:8949) |
| [W2 多步路由](week2/demo/README.md) | `python3 -m week2.demo` | [打开 W2](http://127.0.0.1:8954) |
| [W3 集群调度](week3/demo/README.md) | `python3 -m week3.demo` | [打开 W3](http://127.0.0.1:8955) |
| [W4 路由控制台](week4/README.md) | `python3 -m week4` | [打开 W4](http://127.0.0.1:8956) |

# W3 · 路由模型对照

在仓库根目录运行 `python3 -m week3.demo`，打开 [W3 集群调度](http://127.0.0.1:8955)。原命令 `python3 -m week3` 仍可用。可用 `--port` 指定其他端口，按 Ctrl+C 停止服务。

默认回放 ConvFinQA、GPT-6 Luna 和校准＋集群调度。Router 预测和图表来自 [W3 离线实验](../README.md)，无需 API 密钥。

本目录的 `static/`、`server.py` 和 `web.py` 分别负责页面、HTTP 服务和预测回放。两周共用仿真引擎和模型参数。[第二周演示](../../week2/demo/README.md) 使用独立页面与端口 8954。

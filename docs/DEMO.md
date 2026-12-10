# 双模式展示 Demo

纯标准库 Python 后端 + 原生 HTML/CSS/Canvas 前端，无需 npm、模型权重或 GPU。

## 启动

```bash
python3 scripts/serve_demo.py
# 默认 http://127.0.0.1:8877
# 端口占用时：
python3 scripts/serve_demo.py --port 9000
```

浏览器打开终端输出的地址。服务只监听本机；不要直接暴露到公网。页面固定为视口大小，不产生整页上下滚动；控制区和结果区在空间不足时内部滚动。

![静态实验室](images/static-lab.png)

![动态请求流](images/dynamic-flow.png)

## 静态实验室

- **GPU 配比**：0–12 个强模型副本，每副本 4 张 H100；其余 GPU 给 Qwen。
- **负载**：相对“48 卡全 Qwen”容量的倍率，修改配比不会偷偷改变到达率。
- **任务分布**：三个滑块自动归一化；可在金融 Benchmark 与生产代码 Agent 间切换。
- **输入/输出 token**：0.25×–4× 缩放任务长度。
- **KV / Prefix 策略**：结束释放、保留 30 秒、保留 5 分钟，分别映射为 0%/15%/35% 的等效 prefill 命中率。
- **质量情景**：能力互补、强模型优势更大、两模型同质量。
- 实时展示最佳联合指标、P95、按时率、超时率、五策略对比、任务环图与自动解读。

静态结果使用 3 个种子、120s 预热、300s 测量，优先保证交互速度；正式实验请运行 `scripts/run_experiments.py`。

## 动态流量

- 展示请求入口 → 路由 → Qwen/DeepSeek FIFO 队列 → 执行槽 → 完成。
- 常规任务优先 Qwen，但 Qwen 拥堵时允许溢出到空闲 DeepSeek；不会出现强模型空闲而弱模型无限积压。
- 支持暂停、重播、1×/2×/4× 速度与鼠标悬停查看请求 token。
- 实时显示到达、排队、执行、完成与两池分流比例。
- 动画限制显示请求速率以保证可读性；页面会明确提示是否触发限制。
- 画布中的执行槽是代表性可视化，不代表一张卡片对应一张 GPU。

## 实现结构

```text
web/index.html          双模式页面结构
web/styles.css         深色响应式视觉系统
web/app.js              静态图表与 Canvas 请求动画
scripts/serve_demo.py  本地 HTTP 服务与 /api/static、/api/dynamic
src/financial_routing/demo.py  滑块参数校验、配置构建、短窗口实验
```

后端复用正式仿真器，不另写一套前端假数据。KV 策略目前是等效 prefill 折扣，不是逐 token KV 模拟；质量与生产 token 仍是显式假设。

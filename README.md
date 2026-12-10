# Financial Routing Simulation

金融场景下的多模型路由与共享 GPU 排队仿真。当前版本：**第一周，单轮请求，已可复现运行**。

## 先看什么

- [第一周方法与证据](docs/WEEK1_METHODOLOGY.md)：参数来源、公式、排队近似与缺口
- [第一周核心结论](docs/WEEK1_FINDINGS.md)：精炼解读与下一步
- [生产代码 Token 调研](docs/PRODUCTION_TOKEN_RESEARCH.md)：Qoder 官方证据、敏感数据边界与测量方案
- [第一周实验结果](outputs/week1/report.md)：benchmark 场景
- [生产代码 Agent 结果](outputs/week1_production_code/report.md)：长上下文、多调用压力情景
- [双模式展示 Demo](docs/DEMO.md)：静态实验室与动态请求动画
- [项目计划](PLAN.md) / [证据与缺口](SOURCES.md) / [假设登记](ASSUMPTION_REGISTER.md)

## 运行

需要 Python 3.11+，无第三方运行时依赖。

```bash
python3 -m pip install -e '.[dev]'
python3 -m pytest -q
python3 scripts/run_experiments.py
python3 scripts/check_results.py
python3 scripts/run_experiments.py --config configs/week1_production_code.json --output outputs/week1_production_code
python3 scripts/check_results.py outputs/week1_production_code
python3 scripts/serve_demo.py
# 打开 http://127.0.0.1:8877
```

快速检查可运行 `python3 scripts/run_experiments.py --repetitions 3 --output outputs/smoke`。

## 实验设计

- 固定 **48×H100 SXM 80GB**：全 Qwen、全 DeepSeek、32 Qwen+4 DeepSeek 混合池。
- 单轮 Poisson 到达；benchmark 场景参考 BizFinBench.v2 的 FQC/ELR/CI 题量。
- 比较全 Qwen、全 DeepSeek、静态规则、容量平衡随机、队列感知五种策略。
- 0.3/0.8/1.2 倍理想混合池参考容量；benchmark SLA=10s，生产场景按任务设 15/60/300s；10 个种子。
- 输出正确且按时完成率、尾延迟、超时与分流；Qwen decode 内存效率 0.25/0.5/0.75 敏感性。
- 新增生产代码 Agent 情景：8K/32K/128K 输入、每任务 1/1/8 次调用；token 数均为显式假设。

DeepSeek 使用公开 4×H100 测点校准；Qwen 只有官方单 H100 部署配方，服务速度采用理论上界并扫描效率。**结果不是公司实测，也不是两模型金融准确率评测。**

## 代码结构

```text
configs/week1.json           # benchmark 场景数值入口
configs/week1_production_code.json # 生产代码 Agent 假设场景
src/financial_routing/       # 请求采样、有效服务时间、FCFS 池、指标
scripts/run_experiments.py   # 实验矩阵、CSV/Markdown/JSON 输出
tests/                       # 预算、排队、复现性、守恒、无未来信息测试
docs/evidence/               # 取证时的来源快照
```

`outputs/week1/results.json` 包含全部原始运行，默认不提交；`report.md`、`summary.csv` 与 `manifest.json` 提交以便审阅。模型权重、密钥、运行数据库默认不提交。

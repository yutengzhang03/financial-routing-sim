# 第一周：48×H100 单轮金融请求仿真

[动态演示](demo/README.md) · [连续组批](batch/README.md) · [三模型调研](../docs/THREE_TIER.md)

## 单轮基线

**先看 [结果报告](results/REPORT.md) 或本地打开 [交互报告](results/report.html)。** 所有系统指标均为仿真；没有执行模型、租GPU或生成正确率标签。

## 复现

Python 3.10+，仿真与测试只用标准库：

```bash
python3 -m unittest discover -s week1/tests -v
python3 -m week1.experiments --workers 2
uv run --no-project --with matplotlib==3.10.8 python -m week1.report
python3 -m week1.audit
open week1/results/report.html
```

`--quick`只作机制检查，报告生成器拒绝将其当正式结果。结果写入`week1/results/`；用`--output /tmp/my-w1-run`可单独复跑。

## 本轮固定条件

| 条件 | 取值与含义 |
|---|---|
| 总资源 | 48张H100 SXM80GB，代表“40余张”；6个8卡NVLink节点，TP组不跨节点 |
| H | DeepSeek-V4-Flash，4卡/副本；混合FP4/FP8，服务速度有第三方测点约束 |
| L | Qwen4-35B-A3B-FP8，1卡/副本＋20.5GB主机PLE；H100速度为估算 |
| 主布局 | H8/L16＝32卡H＋16卡L；全H12副本，全L48副本，各方案同48卡 |
| 流量 | 6类BizFinBench.v2任务，短任务/生产混合/长文档3种比例；外生泊松到达 |
| 调度 | 每副本FIFO、完整可见输出预算预留状态、最多16活跃请求、prefill/decode共用时间轴 |
| 策略 | 全H、全L、随机、输入长度规则、预计存量工作量均衡；后三者默认约50% H份额 |
| 指标 | P95响应/首token、期限未达标、吞吐、积压、排空时间、KV峰值、忙碌GPU秒 |
| 排除 | 质量分类器、正确率、付费调用、多轮、模型迁移、prefix复用、MTP、故障重试 |

H/L是部署角色，并未验证目标金融任务上的能力差。输出长度对两模型相同，先隔离系统服务效果。长度规则不等于难度预测。

## 实验矩阵：1,326次策略运行

- 主矩阵375次：3种流量×5档到达率×5种策略×5 seeds，每次800请求。
- 敏感性951次：布局、最大活跃请求、输出长度、H/L服务速度、状态容量、H份额、输入长尾、prefill块、decode量子；3 seeds，多数400请求。
- 敏感性内包含60次持续流量对照：800/3,200请求×2档到达率×5种策略×3 seeds。
- 所有策略按“场景×seed”共享请求轨迹；`C_ref`固定，不能把1.0倍当所有场景的容量界线。

配额约束将H累计调用控制在目标±2个已接收请求附近，内存不可容纳时的例外单列；这方便同份额对照，但不保证同质量。高H份额实验可能主要由配额接管策略，应查看`quota_forced_decisions`。

## 阅读路径

- [模型与显存/服务证据](evidence/models.md)、[任务与长度证据](evidence/workloads.md)：来源、代理及缺口。
- [本轮假设清单](ASSUMPTIONS.md)：冻结设定和简化边界。
- `profiles.py` → `workload.py` → `engine.py` → `experiments.py`：服务画像、请求、事件引擎、矩阵。
- `results/config_snapshot.json`、`runs.json`、`summary.csv`：完整配置、逐次运行、汇总；`manifest.json`保存代码/结果SHA256。
- `results/figures/`：PNG与SVG，可放入PPT；`traces/`：代表场景逐请求记录。

**主要限制：**缺少匹配H100的Qwen性能曲线、目标模型实际输出长度、公司生产任务比例。速度与内存扫描给出条件性结果，不能把它们当生产性能置信区间。

# 生产代码 Agent 单轮调用仿真：初步结果

> 自动生成文件。所有数字都是指定假设下的仿真结果，不是公司实测，也不是代码能力测评。

## 实验口径

- 请求长度：均值 39200 input / 1567 output token；输出为假设的对数正态分布。
- 固定预算：48 张 H100 SXM 80GB；全 Qwen=48 副本，全 DeepSeek=12 副本，混合=32 Qwen+4 DeepSeek。
- 理想混合池总容量 3.80 模型调用/s；到达率取其 0.3/0.8/1.2 倍。FCFS，10 个随机种子；预热 300s 真实进入队列。
- 平均每个用户任务触发 2.40 次模型调用；各任务 SLA：completion=15s, code_ask=60s, agent_step=300s。
- DeepSeek 使用公开 4×H100 测点；Qwen 使用 FP8 理论估算，计算效率固定 0.2，decode 内存效率扫描 0.25/0.5/0.75。
- 质量情景：equal（两模型同正确率）、complementary（Qwen 擅长常规、DeepSeek 擅长难题）、deepseek_advantage（DeepSeek 难题优势更大）。

## 核心结果：正确且按时完成率

| 负载 | 策略 | equal | complementary | deepseek_advantage |
|---|---|---:|---:|---:|
| 0.3× | all_qwen | 79.2% | 72.9% | 76.6% |
| 0.3× | all_deepseek | 72.5% | 77.6% | 79.6% |
| 0.3× | mixed_rule | 36.5% | 40.5% | 41.5% |
| 0.3× | random_mixed | 79.5% | 74.5% | 78.0% |
| 0.3× | queue_aware | 79.2% | 78.4% | 81.6% |
| 0.8× | all_qwen | 79.1% | 73.3% | 76.6% |
| 0.8× | all_deepseek | 0.0% | 0.0% | 0.0% |
| 0.8× | mixed_rule | 36.4% | 40.7% | 41.5% |
| 0.8× | random_mixed | 78.3% | 73.7% | 76.8% |
| 0.8× | queue_aware | 79.0% | 75.4% | 78.6% |
| 1.2× | all_qwen | 78.7% | 72.9% | 76.2% |
| 1.2× | all_deepseek | 0.0% | 0.0% | 0.0% |
| 1.2× | mixed_rule | 36.5% | 40.8% | 41.7% |
| 1.2× | random_mixed | 12.8% | 10.4% | 11.1% |
| 1.2× | queue_aware | 19.8% | 17.8% | 18.7% |

## 各策略的理论可达容量（模型调用/s，η_mem=0.5）

| 策略 | 容量 | 说明 |
|---|---:|---|
| all_qwen | 5.07 | 48 个 Qwen 副本 |
| all_deepseek | 1.26 | 12 个 DeepSeek 副本 |
| mixed_rule | 0.50 | 受 DeepSeek 难题腿限制，不是两池容量直接相加 |
| random_mixed | 3.80 | 按理想容量比例分流 |
| queue_aware | 3.80 | 理想总容量；实际受在线估计误差影响 |

## 基准情景的时延与稳定性（complementary）

| 负载 | 策略 | 按时率 | P95 等待(s) | P95 端到端(s) | DeepSeek 分流 |
|---:|---|---:|---:|---:|---:|
| 0.3× | all_qwen | 92.6% | 0.00 | 110.17 | 0.0% |
| 0.3× | all_deepseek | 84.8% | 10.76 | 115.01 | 100.0% |
| 0.3× | mixed_rule | 42.8% | 1708.52 | 1773.42 | 50.1% |
| 0.3× | random_mixed | 92.9% | 0.00 | 110.40 | 10.7% |
| 0.3× | queue_aware | 92.7% | 0.00 | 111.03 | 21.6% |
| 0.8× | all_qwen | 92.9% | 0.00 | 111.19 | 0.0% |
| 0.8× | all_deepseek | 0.0% | 1967.12 | 2004.77 | 100.0% |
| 0.8× | mixed_rule | 42.8% | 6889.56 | 6947.53 | 50.2% |
| 0.8× | random_mixed | 91.9% | 0.54 | 111.80 | 11.1% |
| 0.8× | queue_aware | 92.8% | 0.00 | 111.54 | 8.5% |
| 1.2× | all_qwen | 92.4% | 0.82 | 111.40 | 0.0% |
| 1.2× | all_deepseek | 0.0% | 3669.76 | 3709.35 | 100.0% |
| 1.2× | mixed_rule | 43.0% | 11022.71 | 11083.74 | 50.2% |
| 1.2× | random_mixed | 15.0% | 254.08 | 314.48 | 11.1% |
| 1.2× | queue_aware | 23.3% | 541.11 | 594.77 | 12.9% |

## Qwen decode 内存效率敏感性（complementary，正确且按时完成率）

到达率随参考容量重新归一化，因此这是“效率＋相对压力”的联合情景，不是固定 QPS 实验。

| 负载 | 策略 | η_mem=0.25 | η_mem=0.5 | η_mem=0.75 |
|---:|---|---:|---:|---:|
| 0.3× | all_qwen | 16.5% | 72.9% | 79.9% |
| 0.3× | all_deepseek | 86.8% | 77.6% | 7.0% |
| 0.3× | mixed_rule | 8.5% | 40.5% | 47.3% |
| 0.3× | queue_aware | 36.7% | 78.4% | 83.7% |
| 0.8× | all_qwen | 16.9% | 73.3% | 80.1% |
| 0.8× | all_deepseek | 5.2% | 0.0% | 0.0% |
| 0.8× | mixed_rule | 0.4% | 40.7% | 47.4% |
| 0.8× | queue_aware | 25.1% | 75.4% | 81.5% |
| 1.2× | all_qwen | 15.0% | 72.9% | 80.1% |
| 1.2× | all_deepseek | 0.0% | 0.0% | 0.0% |
| 1.2× | mixed_rule | 0.4% | 40.8% | 47.3% |
| 1.2× | queue_aware | 11.8% | 17.8% | 15.4% |

## 配对比较（complementary，η_mem=0.5）

相同请求流与种子，差值以百分点计；95% CI 仅表示随机种子波动，不覆盖参数不确定性。

| 负载 | 对比 | 平均差 | 95% CI |
|---:|---|---:|---:|
| 0.3× | queue_aware − all_qwen | +5.53 | [+5.19, +5.87] |
| 0.3× | queue_aware − random_mixed | +3.92 | [+3.64, +4.19] |
| 0.8× | queue_aware − all_qwen | +2.10 | [+1.90, +2.30] |
| 0.8× | queue_aware − random_mixed | +1.69 | [+1.42, +1.96] |
| 1.2× | queue_aware − all_qwen | -55.06 | [-59.56, -50.56] |
| 1.2× | queue_aware − random_mixed | +7.48 | [+2.87, +12.09] |

## 解读边界

- Effective M/G/(cB) queues, not token-level continuous batching or KV simulation.
- Qwen service speed is a compute-and-memory roofline estimate; decode memory efficiency is swept at fixed compute efficiency.
- DeepSeek calibration is one third-party 4xH100 point with 2000-character prompts and max_output=300.
- Quality probabilities and error complementarity are hypothetical, not measured target-task accuracy.
- Load is relative to ideal aggregate mixed-pool capacity, not the static rule's achievable capacity or observed company traffic.
- Production token counts, task weights, calls per task and deadlines are assumptions; Qoder publishes context windows and Credits, not these token measurements.
- DeepSeek B=30 service measurements are reused at B=4; Qwen KV feasibility at 128K context is unverified.
- Quality scenarios are not coding-task evaluations.
- 每个策略使用相同请求流、随机种子、任务混合与硬件预算；到达、完成、超时全部保留。
- η_mem 变化时到达率按新的理想混合池容量重新归一化，因此比较的是相对压力，不是固定 QPS。

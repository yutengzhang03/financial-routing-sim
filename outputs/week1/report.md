# 第一周单轮仿真：初步结果

> 自动生成文件。所有数字都是指定假设下的仿真结果，不是公司实测，也不是两模型金融准确率测评。

## 实验口径

- 请求长度：均值 1077 input / 193 output token；输出为假设的对数正态分布。
- 固定预算：48 张 H100 SXM 80GB；全 Qwen=48 副本，全 DeepSeek=12 副本，混合=32 Qwen+4 DeepSeek。
- 理想混合池总容量 231.91 模型调用/s；到达率取其 0.3/0.8/1.2 倍。FCFS，10 个随机种子；预热 300s 真实进入队列。
- 平均每个用户任务触发 1.00 次模型调用；各任务 SLA：FQC=10s, ELR=10s, CI=10s。
- DeepSeek 使用公开 4×H100 测点；Qwen 使用 FP8 理论估算，计算效率固定 0.2，decode 内存效率扫描 0.25/0.5/0.75。
- 质量情景：equal（两模型同正确率）、complementary（Qwen 擅长常规、DeepSeek 擅长难题）、deepseek_advantage（DeepSeek 难题优势更大）。

## 核心结果：正确且按时完成率

| 负载 | 策略 | equal | complementary | deepseek_advantage |
|---|---|---:|---:|---:|
| 0.3× | all_qwen | 82.3% | 72.1% | 76.0% |
| 0.3× | all_deepseek | 83.1% | 88.8% | 91.5% |
| 0.3× | mixed_rule | 26.0% | 29.1% | 29.7% |
| 0.3× | random_mixed | 82.4% | 74.1% | 77.8% |
| 0.3× | queue_aware | 82.7% | 82.1% | 85.3% |
| 0.8× | all_qwen | 82.3% | 72.1% | 76.1% |
| 0.8× | all_deepseek | 0.0% | 0.0% | 0.0% |
| 0.8× | mixed_rule | 26.0% | 29.0% | 29.6% |
| 0.8× | random_mixed | 82.4% | 74.1% | 77.9% |
| 0.8× | queue_aware | 82.5% | 75.9% | 79.6% |
| 1.2× | all_qwen | 82.3% | 72.1% | 76.0% |
| 1.2× | all_deepseek | 0.0% | 0.0% | 0.0% |
| 1.2× | mixed_rule | 26.0% | 29.0% | 29.6% |
| 1.2× | random_mixed | 0.0% | 0.0% | 0.0% |
| 1.2× | queue_aware | 69.2% | 60.7% | 64.0% |

## 各策略的理论可达容量（模型调用/s，η_mem=0.5）

| 策略 | 容量 | 说明 |
|---|---:|---|
| all_qwen | 306.99 | 48 个 Qwen 副本 |
| all_deepseek | 81.75 | 12 个 DeepSeek 副本 |
| mixed_rule | 35.03 | 受 DeepSeek 难题腿限制，不是两池容量直接相加 |
| random_mixed | 231.91 | 按理想容量比例分流 |
| queue_aware | 231.91 | 理想总容量；实际受在线估计误差影响 |

## 基准情景的时延与稳定性（complementary）

| 负载 | 策略 | 按时率 | P95 等待(s) | P95 端到端(s) | DeepSeek 分流 |
|---:|---|---:|---:|---:|---:|
| 0.3× | all_qwen | 96.8% | 0.00 | 8.82 | 0.0% |
| 0.3× | all_deepseek | 97.7% | 0.00 | 8.12 | 100.0% |
| 0.3× | mixed_rule | 30.6% | 998.54 | 1002.71 | 69.3% |
| 0.3× | random_mixed | 96.9% | 0.00 | 8.75 | 11.8% |
| 0.3× | queue_aware | 97.3% | 0.00 | 8.44 | 40.1% |
| 0.8× | all_qwen | 96.8% | 0.00 | 8.83 | 0.0% |
| 0.8× | all_deepseek | 0.0% | 1415.44 | 1419.25 | 100.0% |
| 0.8× | mixed_rule | 30.6% | 5026.92 | 5031.10 | 69.4% |
| 0.8× | random_mixed | 96.9% | 0.00 | 8.74 | 11.7% |
| 0.8× | queue_aware | 97.0% | 0.00 | 8.68 | 15.2% |
| 1.2× | all_qwen | 96.8% | 0.00 | 8.84 | 0.0% |
| 1.2× | all_deepseek | 0.0% | 2842.82 | 2846.66 | 100.0% |
| 1.2× | mixed_rule | 30.6% | 8250.01 | 8254.18 | 69.4% |
| 1.2× | random_mixed | 0.0% | 62.16 | 66.53 | 11.7% |
| 1.2× | queue_aware | 81.4% | 460.79 | 464.56 | 15.9% |

## Qwen decode 内存效率敏感性（complementary，正确且按时完成率）

到达率随参考容量重新归一化，因此这是“效率＋相对压力”的联合情景，不是固定 QPS 实验。

| 负载 | 策略 | η_mem=0.25 | η_mem=0.5 | η_mem=0.75 |
|---:|---|---:|---:|---:|
| 0.3× | all_qwen | 57.8% | 72.1% | 73.8% |
| 0.3× | all_deepseek | 88.9% | 88.8% | 0.0% |
| 0.3× | mixed_rule | 87.0% | 29.1% | 29.1% |
| 0.3× | queue_aware | 85.9% | 82.1% | 80.2% |
| 0.8× | all_qwen | 57.7% | 72.1% | 73.8% |
| 0.8× | all_deepseek | 0.0% | 0.0% | 0.0% |
| 0.8× | mixed_rule | 27.0% | 29.0% | 29.1% |
| 0.8× | queue_aware | 69.2% | 75.9% | 76.2% |
| 1.2× | all_qwen | 57.7% | 72.1% | 73.8% |
| 1.2× | all_deepseek | 0.0% | 0.0% | 0.0% |
| 1.2× | mixed_rule | 26.9% | 29.0% | 29.1% |
| 1.2× | queue_aware | 43.7% | 60.7% | 7.0% |

## 配对比较（complementary，η_mem=0.5）

相同请求流与种子，差值以百分点计；95% CI 仅表示随机种子波动，不覆盖参数不确定性。

| 负载 | 对比 | 平均差 | 95% CI |
|---:|---|---:|---:|
| 0.3× | queue_aware − all_qwen | +10.01 | [+9.94, +10.08] |
| 0.3× | queue_aware − random_mixed | +8.07 | [+8.01, +8.13] |
| 0.8× | queue_aware − all_qwen | +3.79 | [+3.75, +3.82] |
| 0.8× | queue_aware − random_mixed | +1.83 | [+1.80, +1.87] |
| 1.2× | queue_aware − all_qwen | -11.45 | [-11.53, -11.37] |
| 1.2× | queue_aware − random_mixed | +60.67 | [+60.57, +60.76] |

## 解读边界

- Effective M/G/(cB) queues, not token-level continuous batching or KV simulation.
- Qwen service speed is a compute-and-memory roofline estimate; decode memory efficiency is swept at fixed compute efficiency.
- DeepSeek calibration is one third-party 4xH100 point with 2000-character prompts and max_output=300.
- Quality probabilities and error complementarity are hypothetical, not measured target-task accuracy.
- Load is relative to ideal aggregate mixed-pool capacity, not the static rule's achievable capacity or observed company traffic.
- 每个策略使用相同请求流、随机种子、任务混合与硬件预算；到达、完成、超时全部保留。
- η_mem 变化时到达率按新的理想混合池容量重新归一化，因此比较的是相对压力，不是固定 QPS。

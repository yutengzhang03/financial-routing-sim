# 第一周单轮仿真：初步结果

> 自动生成文件。所有数字都是指定假设下的仿真结果，不是公司实测，也不是两模型金融准确率测评。

## 实验口径

- 请求长度：均值 1077 input / 193 output token；输出为假设的对数正态分布。
- 固定预算：12 张 H100 SXM 80GB；全 Qwen=12 副本，全 DeepSeek=3 副本，混合=8 Qwen+1 DeepSeek。
- 理想混合池总容量 57.98 req/s；到达率取其 0.3/0.8/1.2 倍。SLA=10s，FCFS，20 个随机种子；预热 300s 真实进入队列。
- DeepSeek 使用公开 4×H100 测点；Qwen 使用 FP8 理论估算，计算效率固定 0.2，decode 内存效率扫描 0.25/0.5/0.75。
- 质量情景：equal（两模型同正确率）、complementary（Qwen 擅长常规、DeepSeek 擅长难题）、deepseek_advantage（DeepSeek 难题优势更大）。

## 核心结果：正确且按时完成率

| 负载 | 策略 | equal | complementary | deepseek_advantage |
|---|---|---:|---:|---:|
| 0.3× | all_qwen | 82.3% | 72.1% | 76.0% |
| 0.3× | all_deepseek | 83.1% | 88.9% | 91.5% |
| 0.3× | mixed_rule | 25.9% | 29.0% | 29.6% |
| 0.3× | random_mixed | 82.4% | 74.1% | 77.8% |
| 0.3× | queue_aware | 82.7% | 81.9% | 85.0% |
| 0.8× | all_qwen | 82.3% | 72.1% | 76.0% |
| 0.8× | all_deepseek | 0.0% | 0.0% | 0.0% |
| 0.8× | mixed_rule | 26.0% | 29.1% | 29.7% |
| 0.8× | random_mixed | 82.4% | 74.0% | 77.8% |
| 0.8× | queue_aware | 82.4% | 75.8% | 79.5% |
| 1.2× | all_qwen | 82.3% | 72.1% | 76.0% |
| 1.2× | all_deepseek | 0.0% | 0.0% | 0.0% |
| 1.2× | mixed_rule | 26.0% | 29.1% | 29.7% |
| 1.2× | random_mixed | 0.0% | 0.0% | 0.0% |
| 1.2× | queue_aware | 8.3% | 8.8% | 9.1% |

## 各策略的理论可达容量（req/s，η_mem=0.5）

| 策略 | 容量 | 说明 |
|---|---:|---|
| all_qwen | 76.75 | 12 个 Qwen 副本 |
| all_deepseek | 20.44 | 3 个 DeepSeek 副本 |
| mixed_rule | 8.76 | 受 DeepSeek 难题腿限制，不是两池容量直接相加 |
| random_mixed | 57.98 | 按理想容量比例分流 |
| queue_aware | 57.98 | 理想总容量；实际受在线估计误差影响 |

## 基准情景的时延与稳定性（complementary）

| 负载 | 策略 | 按时率 | P95 等待(s) | P95 端到端(s) | DeepSeek 分流 |
|---:|---|---:|---:|---:|---:|
| 0.3× | all_qwen | 96.8% | 0.00 | 8.83 | 0.0% |
| 0.3× | all_deepseek | 97.7% | 0.00 | 8.13 | 100.0% |
| 0.3× | mixed_rule | 30.5% | 1001.67 | 1005.90 | 69.5% |
| 0.3× | random_mixed | 96.9% | 0.00 | 8.75 | 11.7% |
| 0.3× | queue_aware | 97.3% | 0.00 | 8.45 | 39.0% |
| 0.8× | all_qwen | 96.8% | 0.00 | 8.83 | 0.0% |
| 0.8× | all_deepseek | 0.0% | 1413.25 | 1417.05 | 100.0% |
| 0.8× | mixed_rule | 30.6% | 5025.00 | 5029.16 | 69.4% |
| 0.8× | random_mixed | 96.9% | 0.00 | 8.75 | 11.7% |
| 0.8× | queue_aware | 97.0% | 0.00 | 8.69 | 15.1% |
| 1.2× | all_qwen | 96.8% | 0.00 | 8.83 | 0.0% |
| 1.2× | all_deepseek | 0.0% | 2840.66 | 2844.54 | 100.0% |
| 1.2× | mixed_rule | 30.6% | 8243.15 | 8247.39 | 69.3% |
| 1.2× | random_mixed | 0.0% | 62.25 | 66.60 | 11.7% |
| 1.2× | queue_aware | 9.7% | 67.84 | 72.09 | 10.1% |

## Qwen decode 内存效率敏感性（complementary，正确且按时完成率）

到达率随参考容量重新归一化，因此这是“效率＋相对压力”的联合情景，不是固定 QPS 实验。

| 负载 | 策略 | η_mem=0.25 | η_mem=0.5 | η_mem=0.75 |
|---:|---|---:|---:|---:|
| 0.3× | all_qwen | 57.6% | 72.1% | 73.8% |
| 0.3× | all_deepseek | 88.9% | 88.9% | 0.0% |
| 0.3× | mixed_rule | 80.5% | 29.0% | 29.1% |
| 0.3× | queue_aware | 84.1% | 81.9% | 80.1% |
| 0.8× | all_qwen | 57.7% | 72.1% | 73.8% |
| 0.8× | all_deepseek | 0.0% | 0.0% | 0.0% |
| 0.8× | mixed_rule | 27.0% | 29.1% | 29.1% |
| 0.8× | queue_aware | 69.0% | 75.8% | 76.3% |
| 1.2× | all_qwen | 57.8% | 72.1% | 73.8% |
| 1.2× | all_deepseek | 0.0% | 0.0% | 0.0% |
| 1.2× | mixed_rule | 27.0% | 29.1% | 29.1% |
| 1.2× | queue_aware | 47.9% | 8.8% | 6.2% |

## 配对比较（complementary，η_mem=0.5）

相同请求流与种子，差值以百分点计；95% CI 仅表示随机种子波动，不覆盖参数不确定性。

| 负载 | 对比 | 平均差 | 95% CI |
|---:|---|---:|---:|
| 0.3× | queue_aware − all_qwen | +9.79 | [+9.72, +9.86] |
| 0.3× | queue_aware − random_mixed | +7.80 | [+7.72, +7.88] |
| 0.8× | queue_aware − all_qwen | +3.75 | [+3.73, +3.77] |
| 0.8× | queue_aware − random_mixed | +1.81 | [+1.78, +1.83] |
| 1.2× | queue_aware − all_qwen | -63.33 | [-63.41, -63.25] |
| 1.2× | queue_aware − random_mixed | +8.74 | [+8.66, +8.82] |

## 解读边界

- Effective M/G/(cB) queues with B=30, not token-level continuous batching or KV simulation.
- Qwen service speed is a compute-and-memory roofline estimate; decode memory efficiency is swept 0.25/0.5/0.75 at fixed compute efficiency.
- DeepSeek calibration is one third-party 4xH100 point with 2000-character prompts and max_output=300.
- Quality probabilities and error complementarity are hypothetical, not measured financial accuracy.
- Load is relative to ideal aggregate mixed-pool capacity, not the static rule's achievable capacity or observed company traffic.
- 每个策略使用相同请求流、随机种子、任务混合与硬件预算；到达、完成、超时全部保留。
- η_mem 变化时到达率按新的理想混合池容量重新归一化，因此比较的是相对压力，不是固定 QPS。

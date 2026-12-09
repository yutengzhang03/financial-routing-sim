# 第一周单轮仿真：初步结果

> 自动生成文件。所有数字都是指定假设下的仿真结果，不是公司实测，也不是两模型金融准确率测评。

## 实验口径

- 请求长度：均值 1077 input / 193 output token；输出为假设的对数正态分布。
- 固定预算：12 张 H100 SXM 80GB；全 Qwen=12 副本，全 DeepSeek=3 副本，混合=8 Qwen+1 DeepSeek。
- 混合池基准容量 57.98 req/s；到达率取其 0.3/0.8/1.2 倍。SLA=10s，FIFO，20 个随机种子。
- DeepSeek 使用公开 4×H100 测点；Qwen 使用 FP8 理论估算，计算效率 0.2，并扫描 0.1/0.3。
- 质量情景：equal（两模型同正确率）、complementary（Qwen 擅长常规、DeepSeek 擅长难题）、deepseek_advantage（DeepSeek 难题优势更大）。

## 核心结果：正确且按时完成率

| 负载 | 策略 | equal | complementary | deepseek_advantage |
|---|---|---:|---:|---:|
| 0.3× | all_qwen | 82.3% | 72.1% | 76.0% |
| 0.3× | all_deepseek | 83.1% | 88.9% | 91.5% |
| 0.3× | mixed_rule | 26.4% | 29.5% | 30.1% |
| 0.3× | random_mixed | 82.4% | 74.1% | 77.8% |
| 0.3× | queue_aware | 82.7% | 81.9% | 85.0% |
| 0.8× | all_qwen | 82.3% | 72.1% | 76.0% |
| 0.8× | all_deepseek | 0.6% | 0.6% | 0.6% |
| 0.8× | mixed_rule | 26.1% | 29.2% | 29.8% |
| 0.8× | random_mixed | 82.4% | 74.0% | 77.8% |
| 0.8× | queue_aware | 82.4% | 75.9% | 79.5% |
| 1.2× | all_qwen | 82.3% | 72.1% | 76.0% |
| 1.2× | all_deepseek | 0.3% | 0.3% | 0.3% |
| 1.2× | mixed_rule | 26.1% | 29.2% | 29.8% |
| 1.2× | random_mixed | 10.3% | 9.4% | 9.8% |
| 1.2× | queue_aware | 10.8% | 9.9% | 10.3% |

## 基准情景的时延与稳定性（complementary）

| 负载 | 策略 | 按时率 | P95 等待(s) | P95 端到端(s) | DeepSeek 分流 |
|---:|---|---:|---:|---:|---:|
| 0.3× | all_qwen | 96.8% | 0.00 | 8.83 | 0.0% |
| 0.3× | all_deepseek | 97.7% | 0.00 | 8.13 | 100.0% |
| 0.3× | mixed_rule | 31.1% | 787.28 | 791.51 | 69.5% |
| 0.3× | random_mixed | 96.9% | 0.00 | 8.75 | 11.7% |
| 0.3× | queue_aware | 97.3% | 0.00 | 8.46 | 39.1% |
| 0.8× | all_qwen | 96.8% | 0.00 | 8.83 | 0.0% |
| 0.8× | all_deepseek | 0.7% | 1119.73 | 1123.53 | 100.0% |
| 0.8× | mixed_rule | 30.7% | 3959.77 | 3963.92 | 69.4% |
| 0.8× | random_mixed | 96.9% | 0.00 | 8.75 | 11.7% |
| 0.8× | queue_aware | 97.0% | 0.00 | 8.69 | 15.1% |
| 1.2× | all_qwen | 96.8% | 0.00 | 8.83 | 0.0% |
| 1.2× | all_deepseek | 0.3% | 2248.53 | 2252.41 | 100.0% |
| 1.2× | mixed_rule | 30.7% | 6490.68 | 6494.91 | 69.3% |
| 1.2× | random_mixed | 12.1% | 49.42 | 53.76 | 11.7% |
| 1.2× | queue_aware | 12.7% | 47.38 | 51.70 | 10.7% |

## Qwen 效率敏感性（complementary，正确且按时完成率）

| 负载 | 策略 | η=0.1 | η=0.2 | η=0.3 |
|---:|---|---:|---:|---:|
| 0.3× | all_qwen | 57.6% | 72.1% | 73.8% |
| 0.3× | all_deepseek | 88.9% | 88.9% | 8.7% |
| 0.3× | mixed_rule | 81.4% | 29.5% | 29.4% |
| 0.3× | queue_aware | 84.1% | 81.9% | 80.1% |
| 0.8× | all_qwen | 57.7% | 72.1% | 73.8% |
| 0.8× | all_deepseek | 4.2% | 0.6% | 0.3% |
| 0.8× | mixed_rule | 27.2% | 29.2% | 29.2% |
| 0.8× | queue_aware | 69.0% | 75.9% | 76.3% |
| 1.2× | all_qwen | 57.8% | 72.1% | 73.8% |
| 1.2× | all_deepseek | 0.9% | 0.3% | 0.2% |
| 1.2× | mixed_rule | 27.2% | 29.2% | 29.2% |
| 1.2× | queue_aware | 10.0% | 9.9% | 10.8% |

## 解读边界

- Effective M/G/(cB) queues with B=30, not token-level continuous batching or KV simulation.
- Qwen service speed is a compute-and-memory roofline estimate; efficiency is swept 0.1/0.2/0.3.
- DeepSeek calibration is one third-party 4xH100 point with 2000-character prompts and max_output=300.
- Quality probabilities and error complementarity are hypothetical, not measured financial accuracy.
- Load is relative to modeled mixed-pool capacity, not observed company traffic.
- 每个策略使用相同请求流、随机种子、任务混合与硬件预算；到达、完成、超时全部保留。
- η 变化时到达率按该η下的混合池容量重新归一化，因此比较的是相对压力，不是固定 QPS。

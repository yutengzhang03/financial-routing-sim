# 证据与缺口

基础调研记录：2026-12-09。**第一周新增的精确revision、权重/状态预算、服务曲线和长度代理见 [模型证据](../week1/evidence/models.md) 与 [工作负载证据](../week1/evidence/workloads.md)**；下表保留起点问题，当前冻结估计见`week1/results/config_snapshot.json`。

## 金融请求

[BizFinBench.v2论文v2，§3.4/Table 5](https://arxiv.org/html/2601.06401v2#S3.SS4)及[作者仓库](https://github.com/HiThink-Research/BizFinBench.v2)：平均输入FQC **1,984**、ELR **437**、CI **2,267** token；FMP多轮历史理解为 **10,361**。

限制：这是双语整体均值，统计处未注明tokenizer；不是中文子集分布。未找到目标模型实际输出长度分布，max_tokens不能代替实际长度。下一步离线统计目标tokenizer下的输入分位数；已有API记录仅作为注明模型来源的代理输出。

## 模型与部署

| 对象 | 已知证据 | 还缺什么 |
|---|---|---|
| [DeepSeek-V4-Flash模型卡](https://huggingface.co/deepseek-ai/DeepSeek-V4-Flash/raw/main/README.md) | 284B总参数/13B激活，FP4+FP8混合；采用压缩注意力 | 锁定revision、实际加载精度、每卡KV与安全并发 |
| [DeepSeek第三方一手测评](https://raw.githubusercontent.com/kaitakuai/experiments/main/2026-07/deepseek-v4-flash-4xh100/README.md) | 4×H10080GB、TP4、定制vLLM0.25.1，有[性能测点](https://raw.githubusercontent.com/kaitakuai/experiments/main/2026-07/deepseek-v4-flash-4xh100/compressa-perf-comparison.md) | 输入按字符、输出给上限；需实际token及一致测量口径，不能直接采用其RPS为金融容量 |
| [Qwen4模型卡](https://huggingface.co/Qwen/Qwen4-35B-A3B/raw/main/README.md) | 35B主模型，另有20B n-gram与2B MTP；混合注意力，MTP于12/07更新 | 版本、offload、KV/循环状态及目标并发 |
| [Qwen4部署文章](https://huggingface.co/blog/qwen4#cloud-deployments)与[vLLM配方](https://recipes.vllm.ai/Qwen/Qwen4-35B-A3B) | 有FP8单H10080GB与BF16双H100配方；PLE可放主机内存 | 尚缺匹配工况的H100服务曲线；同文H200速度不能移植给H100 |
| [NVIDIA H100规格](https://www.nvidia.com/en-eu/data-center/h100/) | SXM80GB与NVL94GB是不同配置 | 首轮具体版本仍需明确；硬件峰值不等于模型吞吐 |
| [vLLM评测口径](https://docs.vllm.ai/en/latest/benchmarking/cli/) | 区分TTFT、TPOT、吞吐、请求率和并发 | 每条测量绑定引擎版本、长度、batch/cache/MTP设置 |

## 证据表必填字段

**来源/日期/版本 → 模型与精度 → GPU/卡数/并行 → 引擎 → 输入输出长度 → 并发与调度 → 缓存/MTP → 指标与单位 → 实测/推导/假设及适用范围。**

当前缺口：目标输入分布、目标实际输出分布、两模型可比H100服务曲线。完整早期调研记录保留在Git历史中。

连续batch升级的调度/混合步骤/状态证据见 [week1/batch/evidence/service.md](../week1/batch/evidence/service.md)。这部分增强调度机制，不新增目标模型实测性能来源。

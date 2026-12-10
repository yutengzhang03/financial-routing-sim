# 证据与缺口

核查日期：2026-12-09。当前没有冻结模型服务速度或容量。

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

## 第一周冻结的服务证据（2026-12-09）

快照见 [`docs/evidence/`](docs/evidence/)，完整方法见 [`docs/WEEK1_METHODOLOGY.md`](docs/WEEK1_METHODOLOGY.md)。

| 对象 | 第一轮采用 | 来源类别 | 仍未解决 |
|---|---|---|---|
| H100 SXM 80GB | FP8 dense 1979 TFLOPS，带宽 3.35TB/s | NVIDIA 官方规格 | 稀疏峰值 3958 不用于 dense 理论估算 |
| Qwen4-35B-A3B-FP8 | revision `96ea0a85…`；1×H100；GPU 权重约39.7GB | 官方模型卡/配方 | 无匹配 B=30 的 H100 服务曲线；KV 安全并发未实测 |
| DeepSeek-V4-Flash | revision `60d8d707…`；第三方 4×H100 TP4 | 第三方一手测量 | 字符/token 转换、平均输出为推导；与官方混合精度表述需区分 |
| DeepSeek 性能点 | TTFT 0.2648s、TPOT 0.0214s、1293.77 output tok/s、8.5876 req/s | 第三方 compiled/CUDA graph 工况 | 2000字符、30 runners、max output 300，不是金融容量 |
| Qwen 服务速度 | prefill/decode 受算力与显存带宽共同约束 | **理论推导＋效率假设** | decode 内存效率 0.25/0.5/0.75 敏感性不能替代实测 |

DeepSeek 性能快照固定为 `kaitakuai/experiments@64255bf6384ee3880f51a15a191fb819cbdc195c`。

**第一轮明确未冻结**：两模型逐题金融正确率、真实输出长度、公司 QPS/SLA、Qwen KV 容量。它们在实验中均为显式情景或待验证条件，不能从公开总体 benchmark 分数反推。

## Qoder 与生产 Token（2026-12-10）

官方快照见 [`docs/evidence/qoder/`](docs/evidence/qoder/)，解读见 [`docs/PRODUCTION_TOKEN_RESEARCH.md`](docs/PRODUCTION_TOKEN_RESEARCH.md)。

- [Credits](https://docs.qoder.com/Credits)：Agent 会触发多次模型调用；50K/200K 窗口下 Ask 约3/4 Credits、Editor Agent 约7/12、200K Agent 约50。**这些不是 token 数，也不能线性换算。**
- [上下文管理](https://docs.qoder.com/qoder/context-compaction)：上下文包含系统提示、工具、Skills、消息等；压缩有成本且可能损失细节。
- [SDK Cost and usage](https://docs.qoder.com/cli/sdk/cost-usage)：可读取逐请求 input/output token 和会话统计，适合公司内聚合测量。
- [自定义模型](https://docs.qoder.com/qoder/custom-models)：支持 OpenAI/Anthropic Compatible Endpoint；Repo Wiki 使用固定模型并单独扣 Credits，不能默认所有生产数据都留在本地。

当前没有 Qoder 或公司的实际 token 分布。生产场景的 8K/32K/128K 输入、1/1/8 调用次数和15/60/300s SLA 全是显式假设。

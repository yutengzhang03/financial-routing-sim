# 第一周调研证据附录

核查日期：2026-12-10。供[精简汇报](WEEK1_RESEARCH_BRIEF.md)追问时查阅。仅查询公开资料、读取既有记录和核对算术；本次没有执行模型API、租GPU或测试外部路由产品。官网描述不等于本项目复现。

## 模型选型与显存估算

| 来源 | 本次核实的信息 | 能支持什么 / 不能支持什么 |
|---|---|---|
| [S1 NVIDIA H100规格](https://www.nvidia.com/en-us/data-center/h100/#specifications) | SXM：80GB、3.35TB/s、BF16/FP16 Tensor Core 1,979TFLOPS、FP8 3,958TFLOPS，计算峰值标有稀疏条件；NVLink 900GB/s | 支持硬件包络；不支持把峰值直接换成金融请求吞吐 |
| [S2 DeepSeek-V4-Flash固定revision模型卡](https://huggingface.co/deepseek-ai/DeepSeek-V4-Flash/raw/60d8d70770c6776ff598c94bb586a859a38244f1/README.md) | Flash 284B总参数/13B激活；指令版FP4＋FP8混合 | 支持架构/精度；不能用激活参数×字节估常驻权重 |
| [S3 Qwen4官方模型卡](https://huggingface.co/Qwen/Qwen4-35B-A3B/raw/main/README.md) | 35B主模型、3B激活，另20B n-gram与2B MTP；混合线性/稀疏注意力 | 支持模型卡口径。HF发布文章另有约3.8B激活等近似统计，不能将不同口径悄悄混用 |
| [S4 HF与Qwen合作发布的部署文章](https://huggingface.co/blog/qwen4#cloud-deployments) | FP8在ml.p5.4xlarge（1×H10080GB）有部署配方；混合注意力的LMCache支持有限制 | 支持单卡候选路径；该配方启用MTP，本项目关闭MTP，不能直接照搬其速度或缓存能力 |
| [S5 vLLM Qwen4配方](https://recipes.vllm.ai/Qwen/Qwen4-35B-A3B) | 多硬件可配置，页面默认B300；给出模型/精度/并行和状态设置 | 必须核对页面Configuration。默认页面不是H100测量；本次H100专用URL未成功读取，不将其称为新增H100性能验证 |
| [S6 Kimi-K3官方模型卡](https://huggingface.co/moonshotai/Kimi-K3/raw/main/README.md) | 2.8T总参数、104B激活 | 明确以K3作为大规模候选例，不代表整个Kimi家族；页面提示还有更新版本，不称K3是当前最新 |
| [S7 MiniMax-M4官方README](https://github.com/MiniMax-AI/MiniMax-M4/blob/main/README.md) | 2.74T总参数、66B激活；Release Status写明权重将发布 | 尚不具备本项目可复核的权重部署前提。其Ascend 950DT效率主张不能当H100结果，也不能据此判定它慢 |

**自己的显存算术，仅用于候选筛查：**设参数数目P、每参数平均b bit，理想权重大小约`P×b/8`字节。十进制GB/TB如下；不计量化元数据、运行时、KV/循环状态、冗余或并行分片约束，也不假定这些理想精度实际可用。

| 候选版本 | 理想FP8权重 | 理想4-bit权重 | 仅权重 / 80GB向上取整：FP8、4-bit |
|---|---:|---:|---:|
| Kimi-K3 | 2,800GB | 1,400GB | 35、18张 |
| MiniMax-M4 | 2,740GB | 1,370GB | 35、18张 |

若沿用本项目“90%可用显存”的额外假设，每卡包络72GB，上述下限分别变为39/20张、39/20张。**这些不是部署建议或实测最少卡数。** 单副本占卡较多会减少可复制实例的配置空间，但每实例可能更强/更高效，最终吞吐仍受精度、架构、batch、上下文和互连影响；CPU/SSD offload又会引入另一种时间/容量权衡。

已选两模型的权重索引与按rank预算记录在[已有模型证据](../week1/evidence/models.md)：DS索引约159.6GB、4卡画像；Qwen FP8索引约60.2GB，GPU resident约39.7GB、主机PLE约20.5GB。它们是特定加载路径，不与上表理想同精度算术混成实测排名。

## 吞吐、prefill与decode

[S8 第三方4×H100测评](https://raw.githubusercontent.com/kaitakuai/experiments/main/2026-07/deepseek-v4-flash-4xh100/compressa-perf-comparison.md)：2026-07-24，TP4、定制vLLM0.25.1与插件，CUDA graphs开启列。

| 条件 | 输入长度口径 | 客户端并发 | 聚合输出token/s | TPOT / 秒 |
|---|---:|---:|---:|---:|
| 短输入 | 2,000字符 | 30 | 1,293.77 | 0.0214 |
| 很长输入 | 45,000字符 | 20 | 156.17 | 0.1090 |

**调查所得判断：**上表并非控制了其他因素的并发消融；输入是字符、输出设置是上限，客户端并发也不保证等于实际batch。测量中有重复prompt且缓存命中未充分说明，不能把input/TTFT直接称为冷prefill实测。H decode代理还可能重复计入prefill干扰。

现有仿真的H/L prefill为30,000/6,500 token/s，是估算参数；L decode是带宽/活动权重/状态读取代理。服务曲线与两阶段分别放缩的敏感性见[连续batch方法](../week1/batch/evidence/service.md)，并非本轮新做H100实测。

## 金融工作负载

[S9 BizFinBench.v2作者统计](https://github.com/HiThink-Research/BizFinBench.v2#-data-distrubution)给出六类输入均值：FQC1,984、ELR437、CI2,267、FDD3,577、AIT8,679、FRA19,681 token。FMP多轮任务均值10,361，本轮未纳入。统计处没有给出目标tokenizer下的分位数，任务范围与中美数据分布见论文；不能据此宣称公司内部日志的长度已被测量。

已有pilot输出均值记录在[工作负载证据](../week1/evidence/workloads.md)：DS-V4.1-Flash与Qwen3.8-Flash的58题记录，FQC/ELR/CI等权模型平均约1,246/2,291/1,660。其他任务输出512/1,024/2,048是旧仿真的情景假设。**本次读取已有汇总，没有重跑或重新审计真实API账本；报告应称代理资料。**

隐私要求决定允许的处理边界；输入长度由问题、检索证据、文档和工具结果组成，二者不是等价关系。用户提供“开发使用Qoder”作为场景线索；“敏感材料留在本地”是研究前提，不是已证实的公司流量分工。不能把benchmark材料说成公司敏感生产数据。

## 路由产品

| 来源 | 核实到的机制 | 本项目可借鉴的点 |
|---|---|---|
| [S10 OpenRouter官方介绍](https://openrouter.ai/blog/announcements/auto-and-auto-code-routers/) | 模型路由与供应商路由分层；模型/思考强度选择会考虑任务与成本等，供应商层考虑偏好、健康、延迟、价格、缓存 | 本地可对应模型选择＋副本选择；供应商宣传的收益数字不作为本项目结果 |
| [S11 Jev Router官方文档](https://openrouter.ai/docs/guides/routing/routers/jev-router) | `typesafe/jev-router`评估任务需求、难度和更强模型收益，选择模型与effort；支持一定的跨轮适配 | 区分路由决策模型与生成模型；路由有自身成本，外部决策服务的数据边界也要符合场景 |
| [S12 Bedrock Intelligent Prompt Routing](https://docs.aws.amazon.com/bedrock/latest/userguide/prompt-routing.html) | 在同一模型家族内预测请求响应质量，兼顾质量与成本 | 同族路线是一个合理对照，不意味着跨族路由自动更优；具体支持列表随文档变化 |

以上是文档调研，没有调用这些路由产品。当前Demo的难度标签是合成假设，H空闲补位是手写策略；尚未训练能预测真实可解性的分类器，也未验证它优于这些商业路由产品。

## 缓存与步骤间切换

| 来源 | 截至核查日的规则 | 表述限制 |
|---|---|---|
| [S13 Claude prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) | 默认最低TTL为5分钟，命中刷新；可选1小时；文档按读/写请求开始计时，长生成本身会占用该时间 | 不能简单说“回答完5分钟内一定命中”；前缀、平台、设置变化也会影响命中 |
| [S14 OpenAI prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching) | 当前文档分模型代际：较早模型有in_memory/24h；GPT-5.6及之后有30m/12h显式缓存寿命等机制 | 旧in_memory通常5–10分钟不活跃，不代表所有OpenAI模型；计费寿命/资格不保证每次都实际复用KV并降低时延 |
| [S15 vLLM前缀缓存设计](https://docs.vllm.ai/en/latest/design/prefix_caching/#eviction-lru) | 前缀块匹配与LRU驱逐 | 本地不能机械套用厂商5分钟TTL；活动状态释放与前缀块能否复用也需区分 |

通常不能直接把模型A的KV交给不同权重/架构的模型B。调用B时仍可传递文本历史，但需要按B的已有缓存、前缀与部署判断是否重新prefill；B已持有匹配缓存时，额外成本可能较低。换供应商或实例也可能失去缓存命中。思考强度调整是否改变缓存前缀同样依模型/API而定。

**提出的时延决策条件（尚未实现的后续方向）：**

`保持A的预计时间 = 等待_A + 缓存感知prefill_A + decode_A`

`切换B的预计时间 = 路由/状态传递 + 等待_B + 缓存感知prefill_B + decode_B`

满足质量/任务约束，且前者减后者超过预测不确定性余量，再考虑切换。API费用另用各类token计价计算，本地资源另统计GPU占用，不能把三种单位直接相加。“切换收益覆盖重建成本”是待验证的决策假说，不是本周已证明的性能结论。

## 已做工作与还没做的工作

- 已完成：公开资料调研、部署与长度代理整理、CPU事件仿真、单元/一致性测试、交互Demo。
- [连续batch批次结果](../week1/batch/results/REPORT.md)：501次运行，135主矩阵＋246敏感性＋120新旧对照；主矩阵3 seeds、120秒请求窗口，包含后续排空。全H2/6/10req/s的batch/积压结论来自这个版本，不是最新版Demo实测。
- [当前Demo说明](../week1/demo/README.md)：后续已调整为持续观察、结束不排空。它与上述批次结果的截止口径不同，不能混为同一组实验；Demo代码已通过12项测试。
- 未完成：公司GPU/流量实测、目标两模型可比H100服务校准、目标逐题质量证据、训练路由器、缓存命中或跨模型切换实测。
- 大模型未入首轮的准确说法：**部署与副本预算风险较高、对应工况证据不足，因此暂不作为基线**。不能说已验证“大模型不行”。

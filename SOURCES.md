# 资料入口与证据状态

初步核查：2026-12-09。本文件只登记已找到的线索及适用边界；**不是完整性能标定表**。本轮没有提取任何值作为生效的模型token/s或质量配置。

## 已核对的入口

| ID | 来源 | 当前支持的事实/用途 | 不能据此声称 |
|---|---|---|---|
| S1 | [DeepSeek官方模型仓库：DeepSeek-V4-Flash](https://huggingface.co/deepseek-ai/DeepSeek-V4-Flash) | 候选checkpoint身份入口；后续核对模型卡、权重格式和revision | 本轮未核实其H100副本卡数或速度；不能等同于V4.1/API滚动别名 |
| S2 | [Qwen官方模型仓库：Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) | 候选模型身份入口；需进一步锁定BF16/FP8等版本 | 不能只按名字35B或A3B估计总权重显存；不能推断金融能力一定弱 |
| S3 | [Hugging Face发布与部署文章：Welcome Qwen 4](https://huggingface.co/blog/qwen4) | 2026-12-04发布；提供1×H200 141GB的部署配方，并说明主参数、激活参数与PLE结构需要区分 | 单卡部署配方不是任意上下文/并发均可运行的承诺；不是已获得同条件prefill/decode测点 |
| S4 | [NVIDIA HGX H100/H200/B200参考架构](https://docs.nvidia.com/reference-architectures/hgx-ai-factory-h100-h200-b200/components) | 表1列出H100 SXM80GB、H200 SXM141GB、B200 SXM180GB及带宽、节点互连等硬件规格，可作为硬件身份依据 | 硬件峰值/带宽不是LLM吞吐，不能直接换算真实延迟；不可混同SXM、NVL等版本 |
| S5 | [BizFinBench.v2会议论文入口](https://proceedings.mlr.press/v306/guo26ah.html) | 金融工作负载论文及附录入口 | 已另核对arXiv v2/作者README中的任务输入均值；未核对PMLR PDF版表格，实际输出分布仍缺失 |
| S6 | [BizFinBench.v2作者仓库](https://github.com/HiThink-Research/BizFinBench.v2) | 数据/评分/生成设置的原始入口，可与论文版本互证 | 数据集版本、题量和模板可能变化；先锁定commit再做统计 |
| S7 | [vLLM Benchmark CLI](https://docs.vllm.ai/en/latest/benchmarking/cli/) | 性能记录口径入口：区分吞吐、TTFT、TPOT、并发和请求率 | 不把其他模型/卡型的测量直接转成候选模型参数 |

## 只作为旁证、尚未纳入的线索

- [vLLM DeepSeek-V4.1-Flash部署配方](https://github.com/vllm-project/recipes/blob/main/models/deepseek-ai/DeepSeek-V4.1-Flash.yaml)：搜索发现H200部署线索，**版本不同于用户举例的V4-Flash**，尚未逐项审阅和提取，不能直接移植卡数/吞吐。
- [Qwen4第三方测评汇总](https://github.com/lifeidle/Qwen4-35B-A3B-Benchmarks/blob/main/BENCHMARKS.en.md)：搜索线索，仅用于回溯原始测量；本轮未验证其所有测点、原作者脚本或复现条件，不采用其中具体数值。
- [BizFinBench v1主页](https://hithink-research.github.io/BizFinBench/)有长度统计线索，但必须区分v1/v2；不能把v1统计写成v2数据。

## 当前证据缺口

1. DeepSeek-V4-Flash在拟选GPU上的可比较服务曲线、精度/并行方式、显存与offload条件。
2. Qwen4在相同GPU与类似引擎条件下的TTFT/TPOT/吞吐/并发测量，而不只是“能部署”。
3. 目标金融任务的输入长度分布，以及目标模型的完整生成长度（含/不含思考）分布。
4. 两候选模型在同金融任务、同评分协议下的质量证据及逐题互补性。缺少时只能设计标明假设的质量情景。
5. 公司流量曲线和SLA当前不可得，后续仍需要情景假设；mentor接受理论仿真不等于这些业务值已经确定。

用户已选H100；当前先做金融请求长度画像，并行完成两模型的权重、KV与服务性能取证，再确定部署容量。H200配方保留为旁证，不作为H100数值输入。下方记录本次实际进展。

## H100首轮补充来源（2026-12-09）

- [NVIDIA H100规格](https://www.nvidia.com/en-eu/data-center/h100/)：H100 SXM80GB与H100 NVL94GB是不同配置；首轮建议选SXM80GB，具体性能仍要匹配模型与部署条件。
- [vLLM serve参数](https://docs.vllm.ai/en/latest/cli/serve/)：max_num_seqs、max_num_active_seqs和max_num_batched_tokens属于不同的序列/活跃请求/token预算约束。仅引用概念，不采用未锁定版本的默认数值。
- [vLLM调度配置](https://docs.vllm.ai/en/stable/api/vllm/config/scheduler/)：chunked prefill及混合模型cache管理的配置入口；首轮用来说明需要绑定引擎版本，尚未引入逐token调度模拟。

## 基础量初步调研（2026-12-09，尚未冻结服务参数）

### A. BizFinBench.v2输入长度

核对版本：[arXiv2601.06401v2（2026-07-13），§3.4与Table5](https://arxiv.org/html/2601.06401v2#S3.SS4)，并与[作者README的Detailed Statistics](https://github.com/HiThink-Research/BizFinBench.v2#-data-distrubution)交叉核对。此次未核对PMLR PDF版表格。

| 任务 | 平均输入token（作者口径） | 论文该任务题量 |
|---|---:|---:|
| 金融定量计算FQC | 1,984 | 2,000 |
| 事件逻辑ELR | 437 | 3,944 |
| 反事实CI | 2,267 | 604 |
| 多轮历史理解FMP（扩展参考） | 10,361 | 4,497 |

这些是双语、两个市场的整体任务统计，不是中文子集专属统计。上述统计处未注明tokenizer，且没有P50/P95分布；不能用一个均值代表所有请求。FMP把已有多轮历史作为模型输入，不等于真实多轮服务trace。

本轮未找到按目标模型和任务给出的实际生成输出token分布。官方中文配置中的max_new_tokens示例/上限不能代替实际输出长度。[官方配置](https://raw.githubusercontent.com/HiThink-Research/BizFinBench.v2/main/config/offical/BizFinBench_v2_cn.yaml)

### B. 现有58题结果可提供代理输出分布

本轮只读原工程SQLite中同一批58道有效中文题的完整结果，未修改记录。输出用供应商返回的output/completion计数，reasoning不重复相加；P95为nearest-rank。

| 代理模型/来源 | 输入均值 | 输出均值 | 输出P50 | 输出P95 |
|---|---:|---:|---:|---:|
| DeepSeek-V4.1-Flash-1017 / SAIL | 945.6 | 1,518.8 | 999.5 | 6,296 |
| Qwen3.8 Flash / Go | 1,373.2 | 1,965.3 | 1,661.5 | 5,547 |
| GPT-6 Luna / OpenAI | 1,085.7 | 364.4 | 298.5 | 992 |

这不是目标DeepSeek-V4-Flash/Qwen4-35B-A3B的输出分布，也不是完整benchmark统计。差异包含tokenizer、任务样本、思考配置和供应商的影响。只可作清楚标注的代理或初始区间线索，不能改名后冒充目标模型。

只读来源：`gf/data/pilot-clean58/cases.jsonl`，以及`gf/runs/sail-recovery-v3/ledger.sqlite3`、`gf/runs/opencode-go-pilot-v1/go-ledger.sqlite3`、`gf/runs/openai-luna-terra-v1/ledger.sqlite3`。下一步用目标tokenizer离线统计输入，目标输出证据缺失时仍保留不确定性。

### C. 权重、KV/状态与H100部署

| 模型 | 已核对的依据 | 尚不能确定 |
|---|---|---|
| DeepSeek-V4-Flash | 官方模型卡284B总参数/13B激活；Instruct为FP4+FP8混合，专家FP4、其他多数FP8；CSA/HCA/SWA及indexer/压缩尾部状态需要按架构核算 | 不能用13B估显存；目标H100部署的准确每卡KV容量、最大活跃并发和性能曲线未冻结 |
| Qwen4-35B-A3B | 官方模型卡35B主模型，另有20B n-gram与2B MTP；混合Gated DeltaNet/QSA；vLLM配方区分GPU常驻权重与默认放主机RAM的PLE | 激活参数不是全部常驻内存；需要固定MTP revision、量化、offload、上下文和并发 |

来源：[DeepSeek官方README](https://huggingface.co/deepseek-ai/DeepSeek-V4-Flash/raw/main/README.md)、[DeepSeek config](https://huggingface.co/deepseek-ai/DeepSeek-V4-Flash/raw/main/config.json)、[DeepSeek技术报告](https://arxiv.org/html/2606.19348v1)、[Qwen官方README](https://huggingface.co/Qwen/Qwen4-35B-A3B/raw/main/README.md)。

Qwen侧已有明确H100部署路线：HF发布文章的AWS配方采用FP8＋1×H10080GB；GCP配方采用BF16＋2×H10080GB、TP2。vLLM配方注明FP8的GPU常驻权重约39.7GB，默认offload到主机的n-gram表约20.5GB，仍需运行时余量。以上为来源口径，不是我们测得的峰值显存。[HF部署配方](https://huggingface.co/blog/qwen4#cloud-deployments)、[vLLM配方](https://recipes.vllm.ai/Qwen/Qwen4-35B-A3B)

**容易误引：**HF同文中约330 token/s、90ms TTFT、并发64时约2660 output token/s，属于单H200 BF16＋MTP的工况，不属于H100；本轮不将其迁移给H100。[对应性能段](https://huggingface.co/blog/qwen4#sglang-and-vllm)

DeepSeek侧找到第三方一手测评：4×H10080GB SXM5、TP4、vLLM0.25.1、定制镜像及gonka插件，记录权重/可用KV信息与不同并发测点。它是候选参考，不是官方认证配置，也没有证明4卡最少。作者README简称FP8，与官方混合精度表述不同，需核对实际checkpoint和加载精度。[实验README](https://raw.githubusercontent.com/kaitakuai/experiments/main/2026-07/deepseek-v4-flash-4xh100/README.md)

其中一个观测工况：2000字符输入、30个客户端runners、max output300，TTFT0.2648秒、TPOT0.0214秒/token、聚合输出1293.77 token/s、完成吞吐8.5876 req/s。[测评表](https://raw.githubusercontent.com/kaitakuai/experiments/main/2026-07/deepseek-v4-flash-4xh100/compressa-perf-comparison.md)

输入是字符而非token，输出是上限而非均值；TTFT可能含调度等待，聚合吞吐不是单序列速度。**该8.5876 req/s不能直接当作金融工作负载的通用C_ref**。当前也未找到Qwen4在H100上条件完整、可比的prefill/decode性能表，所以两模型服务容量仍待定。

### D. 当前下一步

1. 固定中文金融子集与目标tokenizer，得到输入长度分布，保留论文整体均值作为交叉参考。
2. 整理两个候选H100部署的checkpoint、精度、GPU/主机权重放置、KV状态、MTP与并发约束。
3. 回溯性能测点评测脚本及实际token数据；没有可比数据时明确给理论区间或更换有依据的部署，不填一个确定TPS。
4. 输出长度缺口可用已标注代理分布做敏感性分析，但必须与目标模型的实际证据分开。
5. 在上述条件下建立服务画像并确定C_ref，之后才设置lambda的低/中/高压力档。当前没有开始新版仿真或新增付费推理。

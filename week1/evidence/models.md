# H100模型部署与服务画像（2026-12-10）

本表区分公开来源、推导和情景假设。没有租卡、执行模型或下载权重；配置/索引来自公开只读元数据。模型名代表目标部署画像，服务曲线并非公司实测。

## 1. 冻结身份与可容纳配置

| 项目 | H：DeepSeek-V4-Flash | L：Qwen4-35B-A3B-FP8 |
|---|---|---|
| 官方repo | deepseek-ai/DeepSeek-V4-Flash | Qwen/Qwen4-35B-A3B-FP8 |
| 元数据revision | `60d8d70770c6776ff598c94bb586a859a38244f1` | `96ea0a8503cae69ab63ba4710bce595e50d2998e` |
| 索引权重存储 | 159,609,485,896 bytes，46shards | 60,156,564,986 bytes，33shards |
| 活跃实验配置 | 4×H100 SXM80GB，节点内TP4 | 1×H10080GB，TP1，PLE主机offload |
| 依据等级 | 第三方一手部署；不等于官方认证或最少卡数 | 官方/平台部署配方；不是H100速度测量 |
| 精度 | 官方描述专家FP4、其余多数FP8；测评简称FP8，加载细节仍有差异风险 | FP8 checkpoint，部分BF16模块；MTP本轮关闭 |

索引存储量不是GPU峰值显存。DS为284B总参数/13B激活，不能用13B估常驻权重；Qwen模型卡为35B主模型＋20B n-gram＋2B MTP。GPU与主机放置分别核算。

## 2. 每卡内存预算

统一以80×10^9 bytes作为保守物理包络，取90%可用，即72.0GB；不是宣称nvidia-smi一定显示这一数值。

| 每rank预算 | H | L | 来源类别 |
|---|---:|---:|---|
| 权重 | 索引总量/4×1.10 =43.893GB | GPU resident39.7GB | H分片与10%不均匀为推导/假设；L来自vLLM配方 |
| 运行时/图/工作区 | 8GiB | 10GiB | 显式预留假设，不是实测峰值 |
| KV/状态池 | 16GiB | 18GiB | 保守情景预算；H低于来源日志18.61GiB |
| 合计 | **69.662GB** | **69.765GB** | 均低于72.0GB包络 |
| 额外主机PLE | 不假设权重offload | **20.5GB/副本** | L来自配方，另需主机运行时余量 |

DS仅做内存算术时，2卡预算超限，4卡与8卡可容纳；Qwen1卡与2卡算术可容纳。但只有4卡H、1卡L作为本轮活动画像。其他卡数不继承此服务性能，不由内存算术证明kernel支持。总48卡可使用H6/L24、H8/L16、H10/L8的混合布局；强池TP4应留在单8卡NVLink节点内。

## 3. KV/模型状态代理

- H官方config：43主层、SWA128，CSA/HCA压缩比例4/128、indexer及未满压缩块状态。不能套全注意力MHA公式。
- H第三方日志报告每GPU18.61GiB KV池、574,611逻辑context-token容量。本轮以比值 **34,775 bytes/context-token/GPU** 作容量等效系数，另加**64MiB/请求/GPU**保守固定状态。固定项为假设，系数也不是精确架构公式，来源的长context容量不能保证任意短请求布局等效。
- L官方FP8 config：40层中30个Gated DeltaNet、10个QSA，2KV heads、head_dim256；indexer压缩4，head_dim128。默认FP32 GDN状态约 `30×32×128×128×4=60MiB/请求`，引擎可能覆盖dtype。
- L的QSA BF16 K/V理论约20KiB/context-token；按配方约3.6倍压缩，并计压缩indexer后约6KiB/token。取 **8KiB/context-token＋128MiB/请求** 作为含尺度、布局和固定状态余量的代理。不是引擎实测分配；MTP关闭。
- `reserve_bytes(profile,input_tokens,output_budget)` 使用请求可见的输出许可，返回**每rank**动态状态预留，不读隐藏的实际输出。
- 32,768输入＋8,192输出许可时：H约1,422.4MiB/rank/请求；L448MiB/请求。内存限制会约束可同时运行请求，不能只看max_active。
- `kv_scale`扫描代理系数不确定性；固定与变动项一起放缩。内存约束须始终实际执行，超大单请求不能无限排队等待不存在的空间。

## 4. 服务时间：来源锚点与估算

### H：TPOT形状拟合

第三方4H100、vLLM0.25.1定制镜像＋gonka插件、CUDA graphs启用。原表输入是字符、输出是上限；原JSON还提供input/output token吞吐和RPS。本表均值按二者相除推导，前提是使用同一计时窗口和样本集合。

| 测点 | 客户端runners（非已证实engine batch） | 推导输入均值 | 推导输出均值 | 实测TPOT秒 | 本代理TPOT秒 |
|---|---:|---:|---:|---:|---:|
| s1顺序长输入 | 1 | 10,340.5 | 109.8 | .0097345 | .0097648 |
| s2短输入并发 | 30 | 1,041.0 | 150.7 | .0214 | .0214042 |
| s3很长输入顺序 | 1 | 23,287.9 | 166.8 | .0109 | .0109067 |
| s4很长输入并发 | 20 | 23,321.9 | 144.2 | .109 | .1096924 |

代理公式，B为模拟中活跃decode batch，C为当前平均上下文：

`t_step=(.00885+8.8e-8*C)×[1+.048(B−1)+.32(B−1)max(0,(C−10000)/10000)]`

`aggregate_decode_tps=B/t_step`。锚点回代误差约0.02%–0.64%，**这是对用于选系数的数据的拟合误差，不是独立验证**。把来源client concurrency当effective batch只是近似；本曲线不自动复现TTFT、RPS或完整服务时延。来源TPOT可能已包含其他请求prefill的干扰；本引擎再次显式串联prefill可能重复计入部分开销，所以该拟合只是现象学代理，不能称精确阶段校准。

H冷prefill取**30,000 token/s**，为明确假设，不称实测。顺序测点的input/TTFT约35k/s只能提示量级：TTFT含调度与首token，且来源未报告prefix-cache命中；s2有200tasks/50prompts，s4有40tasks/20prompts，可能重复。因此不把来源数据当成冷prefill基准。应使用速度倍率0.5/1/2等敏感性，而不保证30k是现实值。

### L：带宽代理，缺少匹配H100实测

H100 HBM带宽规格3.35TB/s，模型中的有效比例**25%为假设**。每步权重读取：

`weight_union=min(39.7e9,3.8e9×[1+.18(B−1)])`

`state_read=B×[2×60MiB + min(C,2048)×5689bytes + C×320bytes]`

`aggregate_decode_tps=B×(.25×3.35e12)/(weight_union+state_read)`。

3.8GB活动权重及batch并集斜率.18均是推导代理，不是官方测得的读取量。状态读取按架构拆分：FP32 GDN的60MiB状态每步假定完整读写一次；QSA最多读取2048个选中位置的K/V（约5689bytes/位置，10层合计）；FP8压缩indexer按320bytes/context-token（10层×128/4）扫描。此处刻意区分“8KiB/token的保守存储预留”与“每decode步读多少字节”，不假定稀疏注意力每步读取全部K/V。它没有测量kernel、L2命中、页访问局部性、PLE主机传输或compute瓶颈；不属于已校准的严格roofline。2×状态读写、活动权重并集、有效带宽25%仍需敏感性分析。

L prefill取**6,500 token/s**，是粗粒度有效compute-efficiency假设，不是H100测量；不从H200的330token/s直接冒充转换。profile speed_scale同时缩放prefill/decode速度，必须扫描以暴露结论依赖性。

两个模型服务栈版本、精度与来源并不完全一致；结果应称“指定部署画像下的推演”，不能归因为纯模型大小。

## 5. 可核查来源

- [DS官方模型卡](https://huggingface.co/deepseek-ai/DeepSeek-V4-Flash/raw/main/README.md)、[配置](https://huggingface.co/deepseek-ai/DeepSeek-V4-Flash/raw/main/config.json)、[权重索引](https://huggingface.co/deepseek-ai/DeepSeek-V4-Flash/resolve/60d8d70770c6776ff598c94bb586a859a38244f1/model.safetensors.index.json)。
- [Qwen官方模型卡](https://huggingface.co/Qwen/Qwen4-35B-A3B/raw/main/README.md)、[FP8配置](https://huggingface.co/Qwen/Qwen4-35B-A3B-FP8/resolve/96ea0a8503cae69ab63ba4710bce595e50d2998e/config.json)、[权重索引](https://huggingface.co/Qwen/Qwen4-35B-A3B-FP8/resolve/96ea0a8503cae69ab63ba4710bce595e50d2998e/model.safetensors.index.json)。
- [DS4H100实验](https://raw.githubusercontent.com/kaitakuai/experiments/main/2026-07/deepseek-v4-flash-4xh100/README.md)、[原始指标](https://raw.githubusercontent.com/kaitakuai/experiments/main/2026-07/deepseek-v4-flash-4xh100/artifacts/compressa_parsed.json)、[测量任务配置](https://raw.githubusercontent.com/kaitakuai/experiments/main/2026-07/deepseek-v4-flash-4xh100/artifacts/compressa_config.yml)。
- [Qwen vLLM配方](https://recipes.vllm.ai/Qwen/Qwen4-35B-A3B)、[HF H100部署配方](https://huggingface.co/blog/qwen4#cloud-deployments)、[H100规格](https://www.nvidia.com/en-us/data-center/h100/)。

完整权重/配置的精确revision如上；第三方测量未明确对应checkpoint SHA。vLLM页面默认渲染其他硬件，不应将默认命令误称H100测试。最终生产可行性仍需部署验证；本项目只提供有来源约束且公开不确定性的仿真。

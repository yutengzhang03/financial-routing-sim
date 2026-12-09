# 第一周：证据、模型与实验方法

日期：2026-12-09。范围：**独立单轮金融请求**，不做多轮、工具调用、中途迁移或分类器。

## 1. 这轮回答什么问题

在固定 12 张 H100 的预算下，比较全 Qwen、全 DeepSeek、静态任务规则、按容量平衡的随机分流、队列感知分流，观察“正确且按时完成率”及其失效条件。

12 卡是 40 余卡业务背景下的**代表性切片**，不是公司实际拓扑。所有策略使用相同请求流、相同 SLA、相同随机种子。

## 2. 证据冻结

来源快照在 [`evidence/`](evidence/)，配置在 [`configs/week1.json`](../configs/week1.json)。

| 项目 | 采用值 | 类别与边界 |
|---|---|---|
| GPU | H100 SXM 80GB | NVIDIA 官方规格；FP8 Tensor Core **1979 TFLOPS dense**（3958 为稀疏峰值） |
| Qwen checkpoint | `Qwen/Qwen4-35B-A3B-FP8` | HF revision `96ea0a8503cae69ab63ba4710bce595e50d2998e`；3B 激活，GPU 权重约 39.7GB，PLE 默认主机 offload |
| Qwen 部署 | 1×H100/副本，vLLM nightly | 官方 H100 配方；配方存在不等于目标并发已实测可行 |
| DeepSeek checkpoint | `deepseek-ai/DeepSeek-V4-Flash` | HF revision `60d8d70770c6776ff598c94bb586a859a38244f1`；第三方测评称 FP8，官方为 FP4+FP8 混合，实际加载口径仍有差异 |
| DeepSeek 部署 | 4×H100 SXM 80GB，TP4 | 第三方可复现实测，不是官方认证或最少卡数证明 |
| DeepSeek 性能点 | 2000 字符 prompt、30 runners、max output 300 | compiled/CUDA graph；TTFT 0.2648s、TPOT 0.0214s、输出吞吐 1293.7693 tok/s、8.5876 req/s |
| 任务混合 | FQC 30.6%、ELR 60.3%、CI 9.1% | BizFinBench.v2 三类题量 2000/3944/604 归一化 |
| 任务输入均值 | 1984/437/2267 token | 论文双语整体均值，tokenizer 未注明；不是中文子集分布 |
| 输出长度 | 任务相关对数正态，median 120/180/240 | **假设**；没有目标模型实际输出证据，max_tokens 不是实际输出 |
| 流量、SLA | Poisson；10s | **实验情景**，不是公司生产数据 |

第三方实验固定为 commit `64255bf6384ee3880f51a15a191fb819cbdc195c`。模型卡按取证日的主分支快照保存，运行时以配置中的 revision 标识为准。

## 3. 从证据到服务时间

### DeepSeek：单点校准，不虚构通用容量

第三方测点没有直接给实际输入 token 或平均实际输出。采用两个显式转换：

1. 将 2000 字符近似为 1000 input token（中英混合代理假设）；
2. 由 `1293.7693 / 8.5876 = 150.66` 推导平均输出 token。

令 prefill 速率为 `8940.023 tok/s`，由同表长 prompt 点的输入吞吐得到。扣除 1000-token prefill 后，固定开销为：

```text
overhead = 0.2648 - 1000 / 8940.023 = 0.15294 s
S_ds(I,O) = I / 8940.023 + O × 0.0214 + 0.15294
```

这只是把参考 batch=30 的观测延迟映射为**有效服务时间**。TPOT 不是单序列速度，0.0214 不能直接当作 batch=1 的常数。

### Qwen：理论上界，不做假实测

采用 dense FP8 峰值与 3B 激活参数，忽略通信、attention、kernel launch、内存带宽、专家不均衡和 MTP：

```text
prefill_rate = η × 1979e12 / (2 × 3e9)
tpot_compute = B × 2 × 3e9 / (η × 1979e12)
tpot_memory = 39.7GB / (3.35TB/s × η_mem)
tpot_at_B = max(tpot_compute, tpot_memory)
S_qwen(I,O) = I / prefill_rate + O × tpot_at_B + 0.1
```

基准 `η=0.2, B=30, η_mem=0.5`；η=0.1/0.3 时 η_mem 同步取 0.25/0.75。`η` 与 `η_mem` 是效率假设，不是硬件利用率实测；0.1s 也是假设的固定服务开销。decode 必须同时受算力和显存带宽约束，否则会得到远超物理合理范围的速度。

**重要修正**：FP8 dense 峰值是 1979 TFLOPS，不是带稀疏的 3958 TFLOPS。使用后者会双重夸大理论容量。

### 容量与负载

`C_ref = 副本数 × B_ref / S(I_mean,O_mean)`。一个副本在参考 batch 下可容纳 B_ref 个有效并发槽。以混合池总容量为参考，`λ = load × C_ref(mixed)`，load 取 0.3/0.8/1.2；这样低负载不会因 Qwen 理论容量较高而让全 DeepSeek 基线必然过载。η 改变时按新的参考容量归一化，因此敏感性表比较的是**相对压力**，不是相同 QPS。

## 4. 排队与质量模型

- 每个模型池是 `c×B_ref` 个相同有效并发槽的 FCFS 队列，属于 **M/G/(cB) 风格近似**。槽数不是额外 GPU，也不表示真实 continuous batching 的逐 token 调度。
- 不用单请求速度乘 batch，也不声称复现 continuous batching、KV 分页、prefill/decode 重叠或逐 token 调度。
- 请求服务完成后释放服务器；统计窗口为到达后 1200s，前置 300s 预热，窗口后到达不计入。
- 端到端延迟超过 10s 记为超时，但请求不删除、生成工作不撤销。
- 质量用按任务类别的概率模拟。每题预采样一个共享随机数，使“错误互补”情景下强模型至少不会比弱模型更容易答错该题。
- 规则路由只看任务类型；队列感知对难题比较两池当前 FCFS 预计等待，选择等待较短者（平手优先 DeepSeek），否则溢出到 Qwen。决策不看未来流量、未来输出长度或真实正确性。

## 5. 显存检查与尚未解决的缺口

DeepSeek 第三方记录：CUDA graph 开启后总 KV 为 574,611 token，参考负载约 30×1300=39,000 token，量级上可容纳。**这不证明所有长度/并发组合都安全。**

Qwen 配方给出 39.7GB GPU 权重，H100 为 80GB；但未找到与 30 并发匹配的 KV/状态实测。不能由“权重装得下”推出目标并发可行。本轮把参考并发当作待验证条件，并用 η 敏感性展示速度不确定性的影响；**KV 容量敏感性尚未实现**。

因此当前结论是“在这个服务模型下系统行为如何”，不是“这两套真实部署一定达到这个容量”。

## 6. 复现

```bash
python3 -m pip install -e '.[dev]'
python3 -m pytest -q
python3 scripts/run_experiments.py
python3 scripts/check_results.py
```

输出：`outputs/week1/results.json`（配置哈希、全部 2700 次运行、135 行汇总）与 `outputs/week1/report.md`。随机种子、Python 版本、生成时间均记录在 JSON 中。

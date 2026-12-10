# 生产代码 Agent 的 Token 画像调研

核查日期：2026-12-10。官方来源快照保存在 [`evidence/qoder/`](evidence/qoder/)。

## 1. 官方资料能确认什么

| 事实 | 来源 | 对仿真的意义 |
|---|---|---|
| Agent 一次用户请求会触发多次模型调用 | [Credits](https://docs.qoder.com/Credits)、[执行循环](https://docs.qoder.com/cli/how-it-works) | 不能把一次用户任务等同于一次模型请求 |
| 上下文包括系统提示、工具、Skills、消息、代码/工具结果等 | [上下文管理](https://docs.qoder.com/qoder/context-compaction) | 输入长度不只是用户 prompt |
| 官方给出 50K/200K 上下文窗口的 Credits 中位数 | Credits | 是窗口规模与额度参考，**不是平均 token 消耗** |
| Editor Ask 约 3/4 Credits，Editor Agent 约 7/12 Credits，200K Agent 约 50 Credits | Credits | 只能作为任务形态参考，不能换算 token |
| SDK 可读取单次模型请求 input/output token 与会话统计 | [Cost and usage](https://docs.qoder.com/cli/sdk/cost-usage) | 公司内可以做真实聚合测量 |
| 自定义模型支持 OpenAI/Anthropic Compatible 本地 Endpoint | [Custom models](https://docs.qoder.com/qoder/custom-models) | 具备接入本地推理服务的官方路径 |
| Repo Wiki 使用固定模型并单独消耗 Qoder Credits | Custom models / Credits | **不能默认所有功能都走本地模型** |

**不能从 Credits 反推 token。** Credits 还受模型价格、缓存、思考强度、工具调用和促销影响。官方也没有发布生产代码 token 的均值、P50/P95 或按任务类型的实际分布。

## 2. 敏感数据意味着什么

如果本地模型要处理生产数据，建模目标应从“金融短问答”扩展为“生产代码 Agent 的模型调用流”：

- 一次任务可能读取多个文件、搜索结果、命令输出和历史消息，随后多次调用模型。
- 长上下文会重复 prefill；prefix cache 可降低重复计算，但不会自动消除计费 token 或 KV 占用。
- 压缩会减少后续上下文，但压缩本身也有成本和信息损失。
- 输出包含思考、答案、工具调用参数，不能只用可见答案长度。
- 需确认 Qoder 的实际模型路由：自定义 Endpoint 可以指向本地服务，但 Repo Wiki 等固定模型功能可能仍走云端。是否允许生产数据进入这些功能，需要单独确认。

因此，“使用订阅 Qoder”**不能直接证明**所有生产数据都留在本地，也不能直接给出 GPU token 需求。

## 3. 建议采集的真实指标

只采集聚合直方图，不提交代码、prompt、工具结果或敏感内容。

每个模型调用记录：

```text
task_id, call_index, task_type, model, revision
input_tokens, output_tokens, reasoning_tokens
cache_read_tokens, cache_write_tokens（服务端暴露时）
system/tools/skills/messages/code/tool_result 的上下文占比
TTFT, TPOT, end_to_end_latency, queue_delay
retry_count, timeout, cancelled, http_status
context_window, compaction_count, prefix_cache_hit
```

每个用户任务记录：总调用数、总输入/输出 token、总 wall time、成功标准、用户思考时间。

优先输出 P50/P90/P95/P99，并按 `completion / ask / agent` 和仓库规模分桶。至少采集数个工作日，覆盖高峰与低谷。

## 4. 当前仿真中的生产场景假设

配置：[`configs/week1_production_code.json`](../configs/week1_production_code.json)。

| 任务 | 权重 | 单次输入 | 单次输出中位数 | 每任务调用数 | SLA |
|---|---:|---:|---:|---:|---:|
| 代码补全 | 50% | 8K | 512 | 1 | 15s |
| 代码问答 | 30% | 32K | 1,536 | 1 | 60s |
| Agent 步骤 | 20% | 128K | 4,096 | 8 | 300s |

推导出的平均量：

- 每个**模型调用**：约 **39.2K input / 1.57K output token**（含输出对数正态均值修正）。
- 每个**用户任务**：约 **218.4K input / 7.42K output token**，平均 **2.4 次模型调用**。

这些数字是用于暴露系统瓶颈的**情景假设**，不是 Qoder 或公司实测。选择 8K/32K/128K 是为了覆盖从补全到长上下文 Agent 的层级；128K 对应官方 200K 窗口下的保守单次输入假设。

## 5. 部署与容量的相应调整

- 总预算修正为 **48 张 H100**：全 Qwen 48 副本、全 DeepSeek 12 副本、混合 32 Qwen + 4 DeepSeek。
- 生产场景参考并发从 30 降为 **4**。DeepSeek 最坏固定上下文按 `4×(128K+约5K) < 574,611 KV token` 检查；Qwen 的 KV 容量仍缺证据。
- DeepSeek 速度来自 B=30 的短 prompt 测点，复用于 B=4 属于**未验证外推**，不能解释为长上下文实测。
- 使用任务级 SLA：补全 15s、问答 60s、Agent 步骤 300s。长输出不可能套用统一 10s SLA。
- 负载单位改为**模型调用/s**，同时报告等效用户任务/s。

按上述任务混合，48 卡在 η_mem=0.5 下的理论容量与 token 需求为：

| 方案 | 模型调用/s | 用户任务/s | 输入 token/s | 输出 token/s |
|---|---:|---:|---:|---:|
| 全 Qwen | 5.07 | 2.11 | 约 462K | 约 15.7K |
| 全 DeepSeek | 1.26 | 0.53 | 约 115K | 约 3.9K |
| 理想混合池 | 3.80 | 1.58 | 约 346K | 约 11.8K |
| 静态规则 | 0.50 | 0.21 | 约 46K | 约 1.5K |

这说明生产 Agent 的瓶颈不只是 output token/s：长上下文带来的 input/prefill 与 KV 压力同样关键。以上仍是理论估算，不是公司容量承诺。

## 6. 结论

最值得补充的不是“Qoder 每个 Credit 等于多少 token”，而是公司内**每次模型调用的输入/输出 token 分布、每任务调用次数、缓存命中与任务级 SLA**。在这些数据到位前，生产场景只能作为敏感性压力测试，不能作为容量承诺。

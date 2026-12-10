# 连续batch版本：调度规则与服务时间的边界

核查：2026-12-10。此版复用旧`week1/profiles.py`中的H100部署、checkpoint、权重与状态代理；没有执行模型、下载权重或重新调整系数以改变策略胜负。对应来源见[上一版模型证据](../../week1/evidence/models.md)。

## 采用的公开调度语义

[vLLM V1官方优化文档](https://docs.vllm.ai/en/latest/configuration/optimization/#chunked-prefill)描述：chunked prefill可把prefill块与decode放入同一批；优先安排decode，再使用剩余`max_num_batched_tokens`安排prefill。请求数限制、token预算、状态内存是不同约束。这支持模拟“每一步重新组成batch”，而不支持把固定batch size直接换算为固定吞吐。

官方[preemption说明](https://docs.vllm.ai/en/latest/configuration/optimization/#preemption)也指出KV不足时可能抢占并重算，且这会增加时延。具体目标模型的实现、内存分配器与kernel行为仍需实测；采用这组规则不等于复现完整vLLM源码。

## 每副本每步服务代理

`step_time(profile, prefill_items, decode_contexts, overlap=0)`：

- `prefill_items`记录本步各请求处理的输入token数及此前已处理上下文。
- `decode_contexts`记录本步各decode请求的当前上下文；无投机解码时每条推进1个token。
- `Tp = 本步prefill token总数 / (原prefill速度 × prefill_scale)`。
- `Td = decode请求数 / (原aggregate_decode_tps × decode_scale)`，使用decode请求的平均上下文。
- `Tstep = Tp + Td − overlap × min(Tp,Td)`，每个混合step只消耗这一份副本时间。

默认`overlap=0`是两阶段耗时相加的保守情景。`0.5/1`仅用于检验部分/充分重叠假设，不称真实混合kernel效率或严格性能上下界。**不能让两个阶段同时免费获得整张GPU的吞吐。** `prefill_scale`与`decode_scale`独立放缩；原`speed_scale`继续作用于两阶段。

没有从step公式推断网络、检索或路由CPU开销。混合batch的权重读取复用、kernel干扰、MoE专家不均匀、主机PLE传输和混合attention成本尚未独立校准。

## 沿用画像的限制

| 项目 | 保留的代理 | 解释限制 |
|---|---|---|
| H decode | 旧4×H100测点约束的TPOT形状 | 测点client concurrency不等于已证实engine batch；TPOT可能已含其他请求prefill干扰，此处再合计Tp可能重复计入部分开销 |
| L decode | H100有效带宽、活动权重并集和稀疏/循环状态读取代理 | 未有匹配H100混合batch实测；不能用H200结果冒充校准 |
| Prefill | 旧H30k/L6.5k token/s线性估计 | 不同块数/已有上下文只改变输入计数，不是精确attention FLOPs模型 |
| 不同上下文 | 以decode请求平均上下文评估吞吐 | 未校准异质长度batch的额外成本，因此应展示长文档场景与相位速度敏感性 |

## 每rank状态容量

`state_bytes(profile, context_tokens, block_size=16)`先将当前context向上取整到token block，再计算`(固定状态 + 向上取整token数 × 每token代理字节) × kv_scale`。结果是**每GPU/rank**的整数bytes，不是乘TP卡数后的总量。

- token block取整是可检查的容量近似；不宣称DS压缩attention或Qwen循环状态的真实allocator都使用普通KV page布局。
- `context_tokens=0`仍包含固定每请求状态；释放请求应移除整份allocation。
- 两模型的state系数、固定项、池容量沿用已记录的来源/假设，不因本轮连续batch而修改。
- 与完整可见输出预算预留相比，按当前context计量只改变内存准入与增长机制；其收益和压力需要由引擎实际执行，而非预先假定。

原版与本版都应称“有来源约束的服务代理”。本轮主要验证连续batch与资源约束的机制、策略排序对假设的稳定性，不声称预测目标生产集群的绝对秒数。

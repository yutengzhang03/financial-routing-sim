# 连续batch版：本次改动与冻结假设

本轮研究固定负载下的并发、吞吐和排队，沿用48张H100 SXM80GB及旧版任务/长度来源。没有真实GPU执行、API调用、质量标签或公司生产数据。

| 部分 | 本次采用 | 解释边界 |
|---|---|---|
| 部署 | 独立实例：H8×TP4＋L16×TP1；全H12×TP4、全L48×TP1 | 均48卡；每实例独立调度，不建48卡共享batch，不做跨实例expert parallel |
| 调度 | 每step优先decode，各推进1个token；剩余预算按FIFO处理prefill块 | 参照vLLM V1的规则；不是完整vLLM源码复现；无投机生成/MTP |
| Batch | 默认max_num_seqs=16，max_num_batched_tokens=2048 | 实际batch由请求、token预算、状态内存决定，不等凑满再执行 |
| 首token | 原始prefill最后一块结束时产生；单token回答可此时结束 | 更接近普通自回归服务；与旧版另加一次decode的定义不同 |
| 状态内存 | 主实验按当前context增长；reserved模式完整预算预留作对照 | 每rank固定+token代理及16token块取整，不是两模型原生allocator公式 |
| 状态不足 | 增量模式允许抢占、释放状态、重算已知历史；费用和次数计入 | 真正重复token与恢复阶段全部prefill量分别计数；输出许可参与单请求可容纳检查，路由不读未来EOS |
| Step耗时 | Tp+Td；overlap=0/.5/1作情景敏感性 | 混合kernel耗时尚未实测；不把情景范围称严格上下界 |
| 服务画像 | 继承H/L旧coeff；prefill与decode各自.5/2倍敏感性 | H测点可能已含prefill干扰；L仍缺匹配H100实测；本轮未为产生收益调coeff |
| 输入输出 | BizFinBench.v2六类输入均值，旧模型输出代理及长文档输出假设 | 同一请求在两模型具有相同输出需求；不把模型名当作实测生成记录 |
| 到达 | 固定2/6/10 req/s的Poisson；main/comparison120秒，sensitivity60秒 | 有限固定窗口，自然产生不同请求数；不是无限稳态或峰谷恢复实验 |
| 排空/截止 | 到达窗口后排空1800秒；响应目标120秒 | 均为实验设定；拒绝/未完成保留在分母，完整P95不能用成功子集替代 |
| 路由 | 沿用全H、全L、随机、长度、存量工作量；混合约50%H且±2请求 | 配额仍可覆盖策略，必须显示实际H比例/覆盖比例；不是相同质量证明 |
| 估时 | 沿用可见输出许可的一半等存量估计 | 不是oracle，不声称升级了路由算法；本次主要变化在服务调度 |
| 新旧对照 | 同到达内容、窗口、截止；另设continuous reserved控制KV变化 | 首token及scheduler均改变，不能把版本差异全部归因“batch更好” |
| 统计 | 3个seed；配对请求流；平均逐seed P95和t区间 | 区间只覆盖条件随机性；不同服务假设的不确定性单独扫描 |

证据：[服务规则与耗时](evidence/service.md)，[旧版模型画像](../week1/evidence/models.md)，[长度代理](../week1/evidence/workloads.md)。完整数值和矩阵以`results/config_snapshot.json`为准。

当前主动省略：多轮、跨模型迁移、动态搬卡、负载峰谷控制器、prefix跨请求复用、路由CPU/网络/检索耗时。低负载绝对时延可能因此被低估；目标是比较给定服务画像下的机制和趋势。

Batch统计分两种：`mean_decode_batch_window_*`只统计到达窗口内的忙时；`mean_decode_batch_*`统计到排空/截止的全部忙时。两者均将纯prefill步骤的decode并发记为0，空闲副本不计入忙时分母。默认图表优先使用窗口口径。

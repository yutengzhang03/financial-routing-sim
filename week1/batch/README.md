# 第一周升级：连续batch与48卡服务仿真

**先看 [交互报告](results/report.html) 或 [简要结果](results/REPORT.md)。** 采用vLLM式逐步调度规则，服务耗时仍来自有来源约束的估算；没有执行模型或租GPU。单轮基线见[上级目录](../BASELINE.md)。

## 运行

Python 3.10+；仿真与测试使用标准库，绘图另需matplotlib。

```bash
python3 -m unittest discover -s week1/batch/tests -v
python3 -m week1.batch.experiments --workers 2
uv run --no-project --with matplotlib==3.10.8 python -m week1.batch.report
python3 -m week1.batch.audit
open week1/batch/results/report.html
```

有checkpoint时使用`--resume`续跑；代码和配置指纹必须一致。改变实验配置需使用新的`--output`目录。`--quick`使用短窗口，只检查机制，报告生成器不会将quick结果作为正式报告。

## 三层含义

| 层级 | 本版处理 |
|---|---|
| 集群 | 48 H100 SXM80GB；默认H8×4卡＋L16×1卡，路由到模型和具体副本 |
| 副本 | 每个副本独立组成连续batch；TP4的四卡协同执行同一个batch |
| 每一步 | 优先安排decode，每条普通生成请求推进1 token；剩余token预算安排prefill块 |

`max_num_seqs`是参与步骤的序列上限；`max_num_batched_tokens`是该步骤token预算；模型状态内存还会单独限制准入。**实际batch随请求进入与结束变化，不固定等于上限，也不是48卡共享一个batch。**

## 相对上一版

- 不再把最多32个decode步骤合并成一个调度量子；每步可更新batch。
- Prefill与decode可进入同一步调度；首token在最终prefill步骤结束产生。
- 默认状态按当前上下文增长；完整可见输出预算预留为对照。抢占与重算有计数和服务代价。
- 到达率固定，观察窗口固定，不再用固定请求总数间接改变窗口长度；不增加“低峰—高峰—恢复”情景。
- 保留H份额约束和五种策略。它是同份额诊断条件，不是模型质量保证；报告展示配额干预率。

混合步骤耗时采用`Tp + Td - overlap × min(Tp, Td)`。默认`overlap=0`；其他值是耦合假设，不是实测kernel效率或严格性能上下界。[服务与状态口径](evidence/service.md)保留所有限制。

## 实验与指标

主矩阵使用三类金融流量、2/6/10 req/s和五种策略。敏感性覆盖序列上限、token预算、状态准入方式、阶段重叠，以及分别调整H/L的prefill/decode速度。新旧引擎另用匹配流量比较，并保留reserved-to-reserved对照。

具体次数与冻结参数以`results/config_snapshot.json`为准。每组多个seed，各策略共享请求和到达轨迹；正式窗口为主矩阵/对照120s、敏感性60s，再按配置排空。

报告会自动给出两组直接证据：全H在不同QPS下的实际batch、期末等待和窗口内吞吐；以及最高QPS时序列上限8/16/32对应的P95、实际H batch与H/L抢占次数。结论只读取本轮结果，不预设饱和阈值或“上限越大越好”。

重点观察：

- P95响应、首token、等待和窗口内吞吐；所有到达都保留在分母。
- H/L实际decode batch、调度batch、步骤数、混合步骤数、单步最大token数。
- 等待/运行中的请求数、状态内存峰值、抢占次数和重算token。
- 实际H比例、配额干预和GPU忙碌秒；没有API成本或正确率结论。

主图和切片使用`mean_decode_batch_window_H/L`，仅在到达窗口内按副本忙时加权，排除后续排空；纯prefill步骤记decode batch=0。它不是按步骤等权平均，也不是配置上限。旧`mean_decode_batch_H/L`仍保留在原始JSON/CSV中，表示包含排空的全程忙时均值；`mean_scheduled_batch_window_H/L`同样只覆盖到达窗口。缺失或删失的完整P95保持空值，legacy未记录的新指标不补成0。

## 文件

- `service.py`：沿用H100画像、混合步骤时间和按rank计算的状态代理。
- `engine.py`：逐步batch、准入、状态增长、结束/抢占与计数。
- `experiments.py`：配对实验、断点续跑与聚合；`audit.py`：结果复核。
- `report.py`：离线HTML、PNG/SVG和精简Markdown；不修改数值实验结果。
- `results/manifest.json`记录仿真来源；`report_manifest.json`单独记录报告输入及产物哈希。

**解释边界：**新旧版本还改变了首token时刻与状态语义，不把所有差值归因于“batch优化”。目标模型的H100混合batch速度尚未实测，结果用于检查机制和假设敏感性，不承诺生产集群的绝对秒数。

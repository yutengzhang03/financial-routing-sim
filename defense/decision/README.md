# 现成决策模型选型与调度复核

[七款模型配对表](comparison/router_pairs.csv) · [服务时间与容量复核](comparison/README.md) · [实验总览](../EXPERIMENTS.md)

**推荐下一轮验证 Decider Flash 1.2 和 Nemotron 3.5 Decision 8B。** 前者是基于 Qwen3.5-4B 的轻量候选，后者可用于对照服务耗时。Decider 1.2 作为更大规模的质量参照。三者已有真实的历史 API 输出，尚未在本机部署其公开权重。小模型能否以更低成本提供相近结果仍须在目标硬件上测量。

[实测记录汇总](results/routers.csv) · [原生十选一和调度对照](results/summary.csv) · [四条中英文示例](results/examples.jsonl) · [本机复现](REPRODUCE.md)

## 七个可下载候选与一个云端参照

| 候选 | 接口与适用性 | 本项目证据 | 三类运算命中 | 判断 P50 |
|---|---|---|---:|---:|
| [Decider 1.2](https://huggingface.co/perplexity-ai/pplx-decider-v1.2) | Perplexity 基于 Qwen3.8-27B，多问题决策 | OpenRouter 历史调用 | 378/427 | 801.74 ms |
| [Decider Flash 1.2](https://huggingface.co/perplexity-ai/pplx-decider-flash-v1.2) | Perplexity 基于 Qwen3.5-4B，多问题决策 | OpenRouter 历史调用 | 294/427 | 828.87 ms |
| [Nemotron 3.5 Decision 8B](https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Decision-8B-BF16) | NVIDIA 决策模型，可选指定候选项 | OpenRouter 历史调用 | 315/427 | 894.83 ms |
| [Joey‑1](https://huggingface.co/baselabs/joey-1) | Base Labs 基于 Qwen3.5-2B 的决策模型 | OpenRouter 历史调用 | 163/427 | 934.22 ms |
| [Laya Multilingual](https://huggingface.co/convaiinnovations/laya-multilingual) | 322M，可自定义多个选择题、返回选项概率 | 本机 Apple GPU 跑完 427 轮 | 108/427 | 139.72 ms |
| [RouteFM-BGE](https://huggingface.co/AIGNLAI/RouteFM) | 给候选逐一打分，需要历史画像 | 本地路由头 4,270 个分数已复算 | 不输出运算分类 | 历史 254 ms |
| [S1 Auto Router](https://huggingface.co/system1models/s1-llm-auto-router) | 固定类别和五级难度，可作上游信号 | 本机 CPU 跑完 427 轮 | 不做三分类 | 4.05 ms |
| Drex Max Finance | OpenRouter 金融专项 API，保留为云端参照 | OpenRouter 历史调用 | 319/427 | 1062.49 ms |

以上七个候选均有公开权重，接口不完全相同。前五个可以做自定义选项决策。RouteFM 和 S1 只作为补充对照。若严格需要七个支持自定义选项的模型，可另评估 [Qwen3.5-0.8B 社区决策模型](https://huggingface.co/mghafiri/qwen3.5-0.8B-decision-model) 和 [LingDT-Decision-Fast-1.0](https://huggingface.co/antdigital-ai/LingDT-Decision-Fast-1.0)。这两款仅调研，未填入任何替代成绩。各产品部署应单独核对许可证。

**口径。** 复用了五份各 427 条的真实 Decisions API 响应，已核对版本、题号、请求散列和原始概率。公开权重与云端端点属于相应型号，未验证精度、量化和线上实现完全一致。云端耗时含网络。本地 Laya 和 S1 只读问句与历史问句，API 还可见报告及前文参考答案，各模型耗时、命中率不宜作为相同条件下的纯模型排名。实测命中数指原始题目标准解题程序包含的累计运算数（0、1、至少 2），不代表执行模型的真实回答准确率。

## 为什么需要把模型决策和集群调度分开

对同一份材料提两个独立问题。第一，直接在十个模型与思考档位中选一个。第二，给出查数、单步、多步的概率分布。前者可以直接执行，后者可以交给调度器。选项概率不能直接解释成答对概率。

- Nemotron 直接推荐时 345 轮选择小模型关闭思考，但运算类型仍判对了 315 轮。需要分别评估直接执行和利用其难度判断的效果。
- Laya 在本次提示下只把 3 轮判为单步，实际有 153 轮。S1 的 427 个最高概率难度档中，425 个落在最低两档。即便接口可用，现有配置下也不宜直接作为内网首选。
- 对英文财报任务的结论不能直接迁移至中文基金业务。四条独立示例用于展示接口及误判，不计入 427 轮统计。

## 统一决策开销的对照实验

保留同一模型真实预测，用同一套模拟执行环境比较三档流量和五条配对请求流。每次派发均设为 8 毫秒，隔离网络和设备差别。固定 48 张 H100 的 36/10/2 配比、3% 重答、30 秒前缀保留、连续提交 180 秒并追踪至排空。项目用能力表和解题依赖模拟作答。下表为每秒 15 段新对话时的整段平均时间，单位为秒。

| 输入模型 | 只看任务 | 单请求优化 | 兼顾同批 | 兼顾同批的模拟准确率 |
|---|---:|---:|---:|---:|
| Decider 1.2 | 60.60 | 24.49 | 24.02 | 88.34% |
| Decider Flash 1.2 | 107.44 | 25.51 | 24.80 | 87.05% |
| Nemotron 3.5 Decision 8B | 95.30 | 23.02 | 22.63 | 86.33% |
| Joey‑1 | 213.24 | 58.23 | 57.48 | 90.80% |
| Laya Multilingual | 119.86 | 33.25 | 32.90 | 82.34% |
| RouteFM | 228.05 | 66.84 | 66.22 | 91.32% |
| Drex Max Finance | 94.71 | 28.64 | 28.10 | 89.10% |

只看任务（static）仍使用预测质量筛选和单独运行时间。单请求优化（expected）加入排队、缓存、组批信息。兼顾同批（boost）再计入其他请求多等的时间。这三列之间使用相同的预测和模拟质量约束。高负载下部分策略积压严重，对话可能在停止提交后才完成。结果用于比较调度行为，不作为本地硬件实测时延或稳定容量。

另有六个模型提供原生十选一（native），直接按返回动作执行。这组不做同一质量筛选，历史提示中的档位预算也与当前仿真预算有差异，所以单列在 CSV，不与后三项做纯调度归因。RouteFM 无同构十选一输出，S1 无同构三分类输出，分别不跑对应实验。合计 (6 × 4 + 1 × 3) × 3 × 5 = 405 条仿真轨迹。

**答辩建议。** 展示一个本机 Laya 的输入输出示例，说明现成模型如何在不训练分类头的情况下直接选择候选。再用同一款决策模型的真实预测固定问题判断，让评委看到引入实时负载前后的差异。选型页把本机、云端、统一计时仿真标清。原来 ExtraTrees 的容量、耗时和负载切换结论不能移用到其他模型。

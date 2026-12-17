# W3 · 真实 Router 信号如何影响集群调度？

在项目根目录运行 `python3 -m week3`，打开 [本机演示](http://127.0.0.1:8954)。选择“期望耗时路由”，在 Router 下拉框切换 Jev、RouteFM、Drex Finance、Joey 1、关键词估计和模拟预测。固定种子后切换 Router 复用任务流。“分流与实验”中的“当前分流”随参数变化，其他图是固定对照。历史延迟可在仿真参数中开启。

[演示截图](results/demo.png) · [五种子汇总](results/summary.csv) · [逐次回放](results/runs.csv) · [门槛误差](results/errors.csv) · [预热窗口](results/window.csv)

**本轮结果**　按 13.33 项新任务/秒、94% 单步门槛、同为 8 ms 路由开销，Drex Finance 的平均耗时最短，RouteFM 的整段模拟准确率最高。结果只覆盖本次选取的 ConvFinQA 子集和 W2 假设。

| Router | 运算类别命中 | 每轮路由 P50 | 平均任务耗时 | 整段模拟准确率 | 计入历史延迟后的耗时 |
|---|---:|---:|---:|---:|---:|
| Drex Max Finance | 319/427 | 1,062 ms | 20.38 s | 87.66% | 24.79 s |
| Jev 1.14 | 301/427 | 819 ms | 21.68 s | 86.55% | 25.07 s |
| RouteFM-BGE | 直接预测十档 | 254 ms | 36.39 s | 90.98% | 38.35 s |
| Joey 1 | 163/427 | 934 ms | 36.42 s | 90.68% | 41.95 s |

Drex 的门槛提高到 95% 后，平均 23.83 秒，模拟准确率 89.28%。Joey 1 取 92% 时为 30.52 秒和 89.27%。这是同一评估集上的事后观察。若要选生产门槛，应在独立验证集上先选再测。

## 2026-12-17 新增 Decisions 对照

[实际 API 统计](results/api_summary.csv) · [八模型小样本](PILOT.md) · [Drex 演示截图](results/expanded_demo.png)

- [Drex Max Finance](https://openrouter.ai/nace-ai/drex-max-finance) 与 [Joey 1](https://openrouter.ai/baseten/joey-1) 各 427 轮。每个请求含两道选择题，分别判断运算类别、直接推荐档位。每模型包含 12 轮共同样本和新增 415 轮。仿真只采用前者的概率分布，十个执行档位由代码选择。
- Drex 输入 636,157、输出 175,259 token，费用 $0.03816942。Joey 输入 651,529、输出 854 token，费用 $0.00651529。累计 $0.04468471。费用来自 OpenRouter 返回用量并已对账，不含此前 Jev 的费用。
- Nemotron 8B 付费端点有 10 次未收到可验证结果，后续 3 次返回 HTTP 429。只有此前 12 轮免费版记录可用，未参与 427 轮对照。其余没有完整覆盖的模型也仅在小样本中展示。
- 评估集有查值 147 轮、单运算 153 轮和复合运算 127 轮。Joey 判为复合运算的有 288 轮，Drex 为 41 轮。对应默认高流量下每项任务平均生成量为 1,691 和 1,312 token，包含思考和重新生成。难度分类与最终答题质量是两个指标。

## 1. 从已有实验中复用了什么

| 来源 | 历史记录及 W3 用法 |
|---|---|
| TypeSafe Jev 1.14.0 | 427 次真实 API 判断。直接选档有 423 次选小模型关闭思考。改用三类运算难度的概率分布，与当前十档能力表相乘。输入含财报、当前问句和标准历史，未输入当前答案。 |
| RouteFM-BGE | 复用本地 [RouteFM](https://huggingface.co/AIGNLAI/RouteFM) 权重和 [BGE](https://huggingface.co/BAAI/bge-base-en-v1.5) 问句向量。按当前 W2 能力表和预算重新运行路由头，逐档校准十个成功率。只看当前及此前问句。 |
| OpenRouter Decisions | Drex 和 Joey 覆盖 427 轮。免费模型只在独立小样本回放中比较。原 four-routers.csv 的 4 轮不并入本次样本。 |

原记录位于相邻项目的 `gf/runs/jev-w3/convfinqa`、`gf/runs/routefm-w3`、`gf/runs/openrouter-w3`。旧 RouteFM 使用更早的质量与长度假设，逐轮十档校准误差为 11.69 个百分点。未沿用其预测表或旧版集群结果。

**真实部分**为 Router 输出。**假设部分**包括下游三个执行模型的能力、生成长度、GPU 吞吐及排队。没有调用三个执行模型。各 Router 可见的内容不同，不能将差异全部归因于模型本身。Jev 使用标准历史，执行模拟出现上游错误时仍复用该预测。

## 2. 配对实验

![Router 对比](results/routers.png)

- [ConvFinQA](https://github.com/czyssrs/ConvFinQA) dev 按财报划分。26 份财报、53 段、196 轮用于 RouteFM 画像，17 份、40 段、135 轮校准，79 份、120 段、427 轮评估。每轮十档共 4,270 个预测目标。评估集是 W2 固定子集。重复回放用于模拟流量，无新增独立题目。
- 48 张 H100 按大中小 36 / 10 / 2 卡，单副本并发槽上限 24 / 32 / 48。原题按整段难度 39 / 33 / 28 抽样，采用原题长度模式。每轮 3% 概率由用户重新生成一次。最终一问答对计整段成功，同时保留错误依赖传播。
- 十档候选先过单步质量门槛，再按含排队、传输、预填充、解码与重新生成的预计总耗时择优。全部未达标时选择预计正确率最高的候选。Jev 的选项置信度未作答对率使用。关键词估计用校准集的难度频率，RouteFM 仅用这套频率估算思考长度。模拟预测有 90% 概率识别真实难度，只是参考。
- 4 档流量 × 8 种策略 × 5 个种子，另加 80 次历史开销和 125 次门槛扫描，共 365 次。每次从空集群发起 180 秒任务，全部跟踪到完成。流量内按种子核对到达序列、题号和调用数。固定大模型使用原分配中的 36 卡，另外 12 卡留空。固定策略无单独模型判断开销。
- 模拟正确率的误差按 427 轮 × 10 档等权算平均绝对误差。Drex 为 4.55、Jev 为 4.84、关键词为 7.04、RouteFM 为 8.87、Joey 为 9.76 个百分点。误差小不保证选中档位表现更好。Jev 在整体上偏乐观 2.52 个百分点，RouteFM 低估 0.83 个百分点。

![门槛扫描](results/thresholds.png)

![路由开销](results/overhead.png)

主对照对各预测来源统一按每次 8 ms。敏感性对照用表中的历史 P50 替换每轮首答的 8 ms，重新生成仍按 8 ms 调度。Jev 含网络和 12 项判断，Drex、Joey 含网络和两项判断，RouteFM 来自本机 30 次单条计时。各组不能直接比较底层推理速度，均不包含 Router 排队。

## 3. 为什么 Demo 的读数和主图不同

![预热后排队](results/window.png)

另做 5 种预测源 × 5 个种子的默认回放验证。先预热 300 秒，再连续观察 180 秒，不排空。Jev、关键词、RouteFM 平均排队分别为 0.47、0.81、377.98 条。Drex 和 Joey 平均排队分别为 0.47 和 399.25 条。RouteFM、Joey 的队列线性斜率约为每分钟 +85.31 和 +90.82 条。窗口内已完成任务无法代表尚未完成的慢任务，Demo 还只显示最近 60 秒完成的任务均值。

右图按观察期首答入队数计，用模拟器的隐藏难度事后核查所选档位。Jev 有 6.20% 的选择在能力表中低于 94%，RouteFM 为 1.18%。这里衡量选档偏差，与整段答错率分开。下一步适合评估路由决策对其他任务等待时间的影响。

## 4. 本地复现

仓库自带[脱敏数值文件](fixtures/router.json)，仅含题号、逐轮预测、拆分统计和来源哈希。无需 API 密钥、权重或网络即可回放。重新生成数值表才需要原始实验资产。

```bash
python3 -m unittest week3.tests.test_router
python3 -m week3.study
python3 -m week3.window
python3 -m week3.plot
```

最后一步需要 Matplotlib 和中文字体。可选的重新校准命令如下。沿用原实验的 PyTorch 环境、NumPy、SciPy、RouteFM 1.1.0 及本地 assets，使用[固定版压缩包](https://github.com/czyssrs/ConvFinQA/blob/cf3eed2d5984960bf06bb8145bcea5e80b0222a6/data.zip)。程序校验 dev 数据、问题向量的文本顺序和路由头摘要，不请求在线模型。

```bash
python3 -m week3.prepare --runs ../gf/runs --archive /path/to/data.zip
```

若需重新生成补测数据，在本机原始日志齐备时运行 `python3 -m week3.import_full --runs ../gf/runs`。程序只导入完整且版本一致的 427 轮，不发起网络请求。

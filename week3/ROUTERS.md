# W3 · 八个 Router 的全量回放

**沿用 W2 的 ConvFinQA。** 以完整多轮对话为主，另将同一批问题逐轮拆开做独立请求对照。

[固定与动态 α 实验](alpha/README.md) · [分流量对比图](alpha/results/comparison.png) · [分 Router 数据](alpha/results/breakdown.csv)

前期实验见[校准、集群调度与用户节奏](lab/README.md)和[交互结果](lab/results/index.html)。本页下方的图表保留初版实验设置，便于对照。

在项目根目录运行 `python3 -m week3.demo`（也支持 `python3 -m week3`），打开 [集群调度](http://127.0.0.1:8955)。选择「期望耗时路由」，默认选中 GPT-6 Luna。切换 Router 即可在同一批任务上比较。固定种子可复现，「换一批」只重抽任务和执行随机数。动画不调用外部模型。

**覆盖范围**　每个真实 Router 都有 120 段 ConvFinQA 对话、427 个带轮次标识的问题（426 个唯一输入）的预测。演示可选八款真实 Router 和模拟预测。关键词基线仅用于离线对照。界面中的 427 轮表示题库容量。给定时间窗口按流量从题库取样，独立题量不会随反复回放增加。旧的 12 轮记录仅供[历史核查](PILOT.md)，已移除小样本菜单、接口和图表入口。

[演示截图](results/demo.png) · [真实 API 用量](results/api_summary.csv) · [分类结果](results/classification.csv) · [各档预测误差](results/errors.csv) · [汇总](results/summary.csv) · [逐次实验](results/runs.csv) · [预热窗口](results/window.csv)

## 1. 实际调用与版本

2026-12-17 通过 OpenAI 官方 Decisions 接口新增 427 次 GPT-6 Luna 判断，按返回用量估算 $0.06485975。上批 OpenRouter 新增 1,269 次，费用 $0.068783394。两者使用不同账户，费用分列。执行模型未实际调用。下表按难度判断命中数排列，耗时为原始记录的中位数，API 计时包含网络。

| Router | 运算分类命中 | P50 | 最近两批新增请求 | 对应费用 |
|---|---:|---:|---:|---:|
| Decider 1.2 | 378/427 | 802 ms | 427 | $0.012723140 |
| Drex Max Finance | 319/427 | 1,062 ms | 0 | 已有记录 |
| Nemotron 3.5 Decision 8B | 315/427 | 895 ms | 415 | $0.049698684 |
| Jev 1.14 | 301/427 | 819 ms | 0 | 已有记录 |
| Decider Flash 1.2 | 294/427 | 829 ms | 427 | $0.006361570 |
| GPT-6 Luna | 286/427 | 1,098 ms | 427 | 约 $0.06485975 |
| Joey 1 | 163/427 | 934 ms | 0 | 已有记录 |
| RouteFM-BGE | 直接预测十档 | 254 ms | 0 | 本机离线 |

- 两款 Perplexity 模型均为独立的付费 v1.2 批次。未复用免费 v1.3 的预测。Nemotron 复用已验证的同版本 12 轮，补测其余 415 轮，响应版本均为 `nvidia/nemotron-3.5-decision-8b-20261208`。LingDT 的同版本仅有免费端点，剩余免费额度不足，未进入全量回放。[OpenRouter 模型目录](https://openrouter.ai/api/v1/models?output_modalities=decisions)
- 每轮给定相同财报、当前问题与标准历史，不提供当前答案或未来问题。API 同时回答运算难度与直接选档，仿真只用难度分布估计十档答对率。Jev 的历史请求还包含十个可解性判断。标准历史保持不变，实际仿真中的上游错误不会改变后续离线预测。
- [RouteFM](https://huggingface.co/AIGNLAI/RouteFM) 仅使用当前和此前问句的 BGE 向量。画像、校准与评估按财报隔离，分别覆盖 26 / 17 / 79 份财报，196 / 135 / 427 轮。RouteFM 独立校准十档分数，未输出运算类别。不同 Router 可见输入、执行设备和并发条件有差异。

![真实难度判断与模拟预测误差](results/diagnostics.png)

Decider 1.2 在复合运算中命中 94/127，Flash 1.2 为 12/127。这里的类别来自原题累计程序的运算次数，历史中已有中间结果时，当轮新增计算可能更少。右图将每个问题的十个候选等权，与假设的执行模型能力比较。分类命中率与整段问答准确率应分开解读。

### GPT-6 Luna 的实际输出

「分流与实验」中的「Luna 诊断」可在累计运算和本轮新增两种评分口径间切换。左侧各行是参考类别，各列是模型判断。切换只更新 427 轮的诊断，不影响当前回放、主实验标签或路由策略。[诊断页](results/luna_diagnostic.png) · [第三周汇报 PPT](Week3-多轮财报问答中的八种路由器对比.pptx)

[逐轮用量与判断](results/luna_usage.csv) · [回放截图](results/luna_demo.png) · [OpenAI Decisions](https://developers.openai.com/api/docs/guides/decisions) · [价格](https://developers.openai.com/api/docs/pricing)

每次请求使用相同的公开财报、标准历史和两个选择题。将十选一与三分类的标签和描述按原顺序转换到官方接口。每轮校验返回模型、选项、题号和概率分布。427 次请求全部成功，无重试。端到端中位数约 1,098 ms，含网络时间，最多六个并发请求。输出字段是结构化概率，接口报告的输出 token 为零。

输入共 615,491 token，其中缓存写入 132,426、命中 0、普通输入 483,065。按标准费率，每百万普通输入 $0.10、30 分钟写入 $0.125、缓存命中 $0.01。估算费用未加地区溢价，未经账单核对。

Luna 直接推荐小模型关闭思考 340 次。主仿真使用三类难度概率和同一求解器。累计运算标签下命中 286/427，其中查值 137/147、单步 141/153、复合 8/127。111 轮复合被判为单步，其中 110 轮可以复用前文已有运算。若事后按同组历史中可复用的最长程序前缀扣减，命中 388/427，但此时只剩 1 轮复合运算。这个诊断不参与路由或主表排名。

## 2. 高流量下的仿真

![全量对照](results/routers.png)

| Router | 平均任务耗时 | 整段模拟准确率 | 代入历史 P50 后的耗时 |
|---|---:|---:|---:|
| Nemotron 8B | 18.01 s | 83.74% | 21.76 s |
| GPT-6 Luna | 18.06 s | 82.64% | 22.96 s |
| Flash 1.2 | 18.78 s | 84.64% | 22.22 s |
| Decider 1.2 | 19.67 s | 88.29% | 22.78 s |
| Drex Finance | 20.38 s | 87.66% | 24.79 s |
| Jev | 21.68 s | 86.55% | 25.07 s |
| RouteFM | 36.39 s | 90.98% | 38.35 s |
| Joey 1 | 36.42 s | 90.68% | 41.95 s |

按每秒 13.33 项新任务、94% 单步门槛和统一 8 ms 调度开销比较。相较于 Jev，Decider 1.2 平均少用 2.01 秒，整段模拟准确率高 1.74 个百分点。调整各档门槛会改变结论。

![历史延迟敏感性](results/overhead.png)

![门槛实验](results/thresholds.png)

## 3. 实验口径

- 48 张 H100 按 36 / 10 / 2 卡分配。每副本并发槽上限 24 / 32 / 48。按整段难度 39 / 33 / 28 分层抽样。每轮模拟用户以 3% 概率重新生成一次。上游错误按题目依赖传播，最后一问决定整段成败。
- 由 Python 在达标候选中选择预计总耗时最短者，包含排队、传输、预填充、解码和可能的重新生成。均未达标时选预计正确率最高者。基线中的固定大模型只使用其分配到的 36 卡。固定规则不调用预测模型。
- 每组输入持续 180 秒后跟踪到全部任务完成，使用五个相同种子。4 档流量 × 12 种策略 × 5 种子共 240 次，另外 160 次历史延迟和 225 次门槛扫描，共 625 次。逐种子核对到达序列、题号和调用次数。输入延迟采用每轮首答的中位数，重新生成沿用原选档。未建模 Router 自身排队。
- 另做 45 次预热对照（八个真实来源及关键词，各五个种子）。预热 300 秒再观察 180 秒，不排空。Demo 主面板按最近 60 秒完成的对话统计，与全量跟踪的主图口径不同。RouteFM 和 Joey 的平均队列分别为 377.98 和 399.25 次调用，另外六个真实来源均低于 1 次。

![预热后队列](results/window.png)

## 4. 本地复现

仓库自带[原始两组预测](fixtures/router.json)和[扩测预测](fixtures/expanded.json)，仅含题号、逐轮预测、拆分统计和来源哈希。无需 API 密钥、权重或网络即可回放。重新生成数值表才需要原始实验资产。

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

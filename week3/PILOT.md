# W3 · 六个 Router 的共同样本

运行 `python3 -m week3`，选择「期望耗时路由」，在 Router 下拉框的「共同样本 · 12 轮」分组切换模型。右上角「分流与实验」可看静态对照。[演示截图](results/pilot_demo.png) · [汇总](results/pilot_summary.csv) · [逐次仿真](results/pilot_runs.csv)

![六种路由预测的真实判断和仿真结果](results/pilot.png)

## 观察

- Decider 与 Nemotron 8B 都正确判断 10/12 轮的运算类别。直接推荐模型时，Decider 有 8 次选小模型关闭思考，Nemotron 12 次都选了这一档。值得进一步比较“直接选档”和“预测难度后由调度器选档”。
- 以难度分布或逐档预测为输入，统一每次 8 ms 的调度开销，Decider 和 Nemotron 的整段模拟准确率相差不到 0.1 个百分点。四段对话无法据此判断哪种 Router 更好。换用历史路由中位耗时后，两者的任务平均耗时为 17.70 秒和 17.38 秒。
- 427 轮完整回放仍只包括 Jev 和 RouteFM 两个真实来源。选择不同样本组会改变问题、长度与难度分布。跨组的耗时和准确率不能直接比较。

## 样本与方法

2026-12-17，从已验证的 ConvFinQA dev 子集按程序标签选 4 份不同财报。每份取一段完整的三轮对话。两段顺序为查值、单运算、复合运算，两段为单运算、查值、复合运算。按固定哈希顺序取样，不按预测结果选题。难度按原始程序累计运算数定义，复用前文中间结果时实际新增操作可能更少。

新增四个免费端点均通过 [OpenRouter Decisions](https://openrouter.ai/blog/announcements/decisions-api-v1/) 读取公开财报、先前问题及标准历史、当前问题。每轮同一请求中有两项选择题，分别是难度三分类和直接十选一。共 48 次成功，均报告费用为零。

| 端点 | 输入 token | 输出 token | 判断命中 | 耗时中位数 |
|---|---:|---:|---:|---:|
| antdigital/lingdt-decision-fast-1.0:free | 23,928 | 0 | 8/12 | 1,743 ms |
| perplexity/pplx-decider-v1.3:free | 15,144 | 24 | 10/12 | 990 ms |
| perplexity/pplx-decider-flash-v1.3:free | 15,144 | 24 | 8/12 | 868 ms |
| nvidia/nemotron-3.5-decision-8b:free | 17,805 | 12 | 10/12 | 1,063 ms |

Jev 1.14 复用此前的两项选择题结果，原调用还包含十个可解性问题。RouteFM-BGE 使用当前 W3 的十档校准结果，只读问句，没有难度分类或直接推荐的同口径输出。各接口的计数和输入范围有差异，API 耗时含网络，RouteFM 引用既有本地 CPU 计时。

每个接口保留难度概率分布，按 W2 三类能力假设估算十档答对率。RouteFM 直接使用十档校准值。Python 从满足 94% 质量门槛的组合中选择预计耗时最短者。表中直接推荐次数仅用于诊断。模拟按 36/10/2 卡、13.33 项新任务/秒、持续提交 180 秒后追踪至完成，使用五个随机种子和两种延迟口径，共 60 次。每四个请求打乱一次对话顺序，按种子核对同样的任务流和调用数。重复回放不增加独立评估样本，也未调用执行模型。

## 仍可扩展的候选

按 2026-12-17 [模型目录](https://openrouter.ai/api/v1/models?output_modalities=decisions) 的输入报价，以此前 427 轮 Jev 的约 98.46 万输入 token 粗估。实际随输入和计费口径变化，费用只覆盖 Router。

| 候选 | 对照目的 | 每百万输入 token | 427 轮估算 |
|---|---|---:|---:|
| [Drex Max Finance](https://openrouter.ai/nace-ai/drex-max-finance) | 金融专项，和通用判断模型做对照 | $0.06 | $0.059 |
| [Joey 1](https://openrouter.ai/baseten/joey-1) | 2B 轻量开放权重模型 | $0.01 | $0.010 |
| [Jev 1.16](https://openrouter.ai/typesafe/jev-1.16) | 同一系列不同版本 | $0.021 | $0.021 |
| [GPT-6 Luna Decisions](https://openrouter.ai/openai/gpt-6-luna-decisions) | 更高单价的通用判断参考 | $0.10 | $0.098 |

本次 Drex 首次请求返回 402，账户无可用付费余额，付费组停止。Joey 未发起请求。两个模型没有纳入结果。

## 离线复现

下列命令使用已保存的[数值预测](fixtures/pilot.json)，不需要密钥。

```bash
python3 -m unittest week3.tests.test_pilot
python3 -m week3.pilot_study
python3 -m week3.plot_pilot
```

如果已在本地保留完整调用记录，可以先执行 `python3 -m week3.import_pilot --runs ../gf/runs` 重建预测文件。只接受所有 12 轮都已验证的模型。原来的 four-routers.csv 只有一份财报四轮，未与本次样本合并。原始 API 记录、题面与密钥不随仓库分发。

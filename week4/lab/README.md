# W4 测试与评测中心

在仓库根目录执行 `python3 -m finroute`，打开 [测试与评测](http://127.0.0.1:8956/#lab)。网页只做本机离线计算。选择「自有任务」可直接试用教学样例，选择「GPU 测试」可导入计时并应用到仿真草稿。网页中的配置不会主动调用外部模型。

## 1. Router 数据与验证

![Router 评测页面](../docs/preview/lab-router.png)

历史配对样例来自 BizFinBench.v2，复用同一输入下 Luna 和 Qwen Flash 的已有真实作答判分。427 轮 ConvFinQA 仍是正式仿真的唯一题库，不把执行模型的仿真正误用作训练真值。

| 训练 180 题，验证 60 题 | 验证正确 | 按历史标价估算的合计费用 | 所选作答平均耗时 |
|---|---:|---:|---:|
| 全用 Luna | 44/60 | $0.01999 | 32.28 s |
| 全用 Qwen Flash | 47/60 | $0.09699 | 31.96 s |
| 本地逻辑回归，门槛 80% | 44/60 | $0.06639 | 35.15 s |
| 已知每题各候选正误的正确率上界 | 49/60 | — | — |

验证集有 42 题两者都对、2 题仅 Luna 对、5 题仅 Qwen Flash 对、11 题都错。当前基线没有优于全用 Luna，且低于全用 Qwen Flash 的正确率。门槛可调，验证成绩不能作为最终测试成绩。历史配对的分组只按相同提示词隔离，不能保证公司或财报隔离。新业务建议按公司、文档或完整会话切分。

- [240 题脱敏特征与标签](results/paired.json)仅含结构特征、分区和执行统计，不含题面、标准答案、模型回答或原始请求标识。全体样本四象限依次为 174、8、25、33。
- [模型参数](results/model.json)和[验证结果](results/validation.json)可通过页面重新生成。重建脱敏数据时运行 `python3 -m week4.lab archive /path/to/gf --out runs/w4-historical`，使用旧项目的已确认结果，核对输入散列和 Token 数，不访问最终测试集。
- 历史费用按原实验统一冷输入刊例价折算，未抵扣订阅，非实际账单。执行耗时来自历史成功请求，含网络，不包含另行测量的 Router 时间。只统计选中候选的费用，不代表采集整个候选矩阵的开销。

### 任务包与判分

[教学任务包](examples/tasks.json)共 15 条，答案、费用、候选预测均为人工构造。[未作答模板](examples/unanswered.json)可填入自有脱敏任务。JSON 字段如下。

| 字段 | 约定 |
|---|---|
| candidates | 2–32 个唯一候选名；模型版本和思考档位应固定 |
| tasks | 每轮唯一 id，group 分组，turn 从 1 开始，task 为可见任务类别，messages 仅含到本轮提问为止的历史 |
| split | tasks 中可显式填 train、validation、test。省略时按 group 稳定哈希约 70/15/15，小样本建议手工分组 |
| references | 独立的 id 到评分规则映射。exact 支持 aliases，number 支持 unit、atol、rtol，review 等待人工判定 |
| observations | 每个 id 与 candidate 最多一条，含 status、answer、version、input_tokens、cache_tokens、output_tokens、elapsed_ms、cost_usd |
| predictions | 可选，按 Router 名 → id → 候选名 → 0–1 的独立成功概率组织。每题候选必须齐全 |
| estimated_costs | 可选，候选名到部署时可知的预计美元费用，不能填当前题实际执行结果 |

数值只解析单一数字，支持千分位、元/万元/亿元、%/bp/bps、美元或倍数。无单位数字沿用参考单位，误差不超过 max(atol, rtol × 参考绝对值)。自由文本须使用 review，再填布尔 correct 及 judge=manual。未测、超时、截断、失败和未判分分别记为 missing、timeout、truncated、error、ungraded，标签为 null。只有完成且获判分的候选进入对应分类器。输入契约要求业务方去掉泄漏到消息正文中的答案和未来问题。

### 命令行

默认 Python 3.10+ 标准库。以下在仓库根目录执行，每次使用新输出目录，避免覆盖。训练和评测工具不依赖 GPU。

```bash
python3 -m week4.lab build week4/lab/examples/tasks.json --out runs/w4-data
python3 -m week4.lab train runs/w4-data/train.jsonl --out runs/w4-model
python3 -m week4.lab predict runs/w4-data/queries.jsonl --model runs/w4-model/model.json --out runs/w4-scores
python3 -m week4.lab evaluate week4/lab/examples/tasks.json --part validation --tau 0.8 --out runs/w4-validation
```

- build 输出三个标签分区、无标签 queries.jsonl 与覆盖统计。网页导出训练数据含任务原文和作答，使用脱敏数据。
- train 仅接受训练分区。每个候选单独拟合 L2 逻辑回归，特征含长度、数字、公式、换行、轮次和可见任务类型。常量标签采用平滑先验。训练分区拟合标准化和费用先验，打分不使用测试答案或实际执行时延。
- evaluate 默认重训本地基线，并评估任务包中所有预测。自有 Router 读取 queries.jsonl，按 predictions 结构写出概率文件，追加 `--predictions 文件 --external-only`。独立评估模式若需要按成本路由，需显式给出 estimated_costs。选模先筛概率达标的最低预计费用项，无达标项或费用不完整时选最高预测概率。调参后再用 `--part test` 做留出评估。
- 所有方案在同一批完整判分样本上比较，报告排除数、分任务表现、调用分配、平均时延、总 Token、费用、最低成本正确候选命中率、Brier 和十箱 ECE。总费用或用量缺字段则留空。最低成本命中分母仅含至少一款答对的题，同价都算命中。Oracle 只给正确率上界。稳定性是末尾加「请简要作答。」前后本地选档一致率，仅用于检查轻微扰动。
- 对接 W4 需训练与 W4 相同的十个候选，并为完整 427 轮生成分数。以 ConvFinQA 的 case ID 作为 group，轮次从 1 开始，predict 追加 `--w4` 可导出 w4.json。在「路由策略 → 导入自有预测」下载对照模板或上传。旧双模型示例不能冒充十档模型。
- 只有 CLI 的 collect 可以向本地模型发送任务。先参考 [服务配置](examples/models.json) 指定本机服务。以下命令只列计划次数，明确执行时才追加 `--execute --limit 30`，数目必须与未执行记录一致。只允许回环地址，要求本地服务本身不代理到外网。参考答案不发送，不自动重试，逐次保存 journal.jsonl，最终生成 dataset.json。可选 input_per_m、cache_per_m、output_per_m 是每百万 Token 美元价。

```bash
python3 -m week4.lab collect week4/lab/examples/unanswered.json --models week4/lab/examples/models.json --out runs/w4-local
```

## 2. GPU 测试与校准

![GPU 性能矩阵](../docs/preview/lab-gpu.png)

先从仿真控制台导出当前硬件 JSON，运行 plans，为每个已部署模型池生成独立测试计划。修改实际引擎、版本、卡型和并行方式。每个部署的结果独立保存。示例的 3 种长度 × 3 档批量，每点预热 1 次，正式重复 3 次，保留 36 条原始记录。

```bash
python3 -m week4.lab plans week4/examples/h100-curve-example.json --out runs/w4-plans
python3 -m week4.lab gpu week4/lab/examples/gpu.json --backend simulation --out runs/w4-sim
python3 -m week4.lab profile runs/w4-sim/raw.json --out runs/w4-profile
```

[示例原始记录](examples/gpu-simulation.json)由 W3 速度模型构造，任何误差只检查数值链路。[公开单卡测评](https://oleksgorpynich.com/blog/single-gpu-inference-part-2)只作参考，首 Token 时间不能直接当 Prefill 耗时。

### 真机采集路径

**原生模型前向**　单卡 CUDA、TP1、BF16/FP16/FP32，使用本地 Transformers 因果模型和 safetensors。不下载权重，不启用远程模型代码。可选依赖为 torch、transformers、safetensors；CPU 冒烟测试使用 Python 3.12、torch 2.14.1、transformers 5.17.0。部署方自行核对 CUDA 版本、模型架构、显存、权重与计划一致性。

```bash
python3 -m week4.lab gpu week4/lab/examples/gpu.json --backend cuda --checkpoint /path/to/local-checkpoint --out runs/w4-native
python3 -m week4.lab profile runs/w4-native/raw.json --base week4/examples/h100-curve-example.json --out runs/w4-calibrated
```

生成等长合成 Token，强制走满输出步数。首段计时含第一枚输出 Token，后续使用 KV 缓存生成余下 Token，阶段边界同步 CUDA。峰值为 PyTorch 张量分配峰值，live_delta_bytes 含其他缓冲，不能充当可用 KV 容量。OOM 点记录失败并跳过该点剩余重复。GPU 可用 KV 预算需由实际部署方填写。CPU 测试计划使用 gpu=CPU 和 FP32，指定 `--backend cpu`，结果禁止导入硬件曲线。可用 `python3 -m week4.lab.cpu_smoke` 以本机随机初始化的小模型验证流程。

**已有服务或多卡部署**　用本地兼容 /v1/completions 的服务，需要支持整数 Token 数组、ignore_eos、流式文本与最终 usage。先确认仅访问该部署，关闭前缀缓存。客户端只观测 TTFT、流式 TPOT 估计和端到端吞吐，实际批量未知。出现异常缓存命中、使用量缺失、流式块不足、长度不符即标记该点失败。每个并发点最多 64 路，消耗真实本机资源。

```bash
python3 -m week4.lab gpu runs/w4-plans/H.json --backend service --url http://127.0.0.1:8000/v1 --out runs/w4-service
python3 -m week4.lab mixed runs/w4-plans/H.json --base week4/examples/h100-curve-example.json --url http://127.0.0.1:8000/v1 --out runs/w4-mixed
```

mixed 单独发出混合输入长度、输出长度的并发请求。按实际发送时间、输入输出长度在一份 W4 副本上回放，输出 TTFT 与端到端的 MAE、MAPE 和有符号偏差。偏差为估算减观测。服务观测含网络、调度与序列化，不能把全部偏差归到推理内核。可去掉 --url，直接以保存的混合 raw.json 为输入复算。

**导入引擎测点**　多卡、FP8、FP4 或专用引擎应从服务端采集真实批量和阶段耗时。以样例 JSON 为结构，kind=engine，created 填真实采集时间，plan 记录版本与部署。rows 中 context 是每序列输入 Token 数，batch 是实际批量，repeat 为负代表预热，正式从 0 开始；output 是每序列生成数。成功点需要 status=ok、prefill_ms、ttft_ms、decode_ms，后者不含首步。可选 peak_bytes、kv_bytes 均以字节计。

profile 只将 2048 上下文的有效参考行写入硬件 JSON。整副本预填充吞吐用批量 1 的输入长度除以前向秒数。解码单步毫秒数为 decode_ms ÷ (output − 1)，整副本吞吐为 1000 × batch ÷ 单步毫秒数。其他上下文计算跨长度误差。缺测、批量覆盖不足、硬件不匹配、客户端或 CPU 样本不能覆盖对应模型参数。原生与服务端来源均依赖操作者正确提供部署元数据，导入前请保留原始记录。前端仅替换目标池的性能项，不自动更改 GPU 分配或显存。

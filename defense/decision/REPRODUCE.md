# 复核与运行

从仓库根目录运行以下命令。无需密钥。原始历史请求不在交付目录中。固定数据先复制到临时工作区再重跑，避免覆盖既有测量。

## 先看一个本地 Decisions 调用

[问题定义](questions.json)写入两个 choice，一个包含十个模型与思考档位，一个区分查值、一步运算、多步运算。示例调用见 [example.py](example.py)，[四条原始输出](results/examples.jsonl)由本机 CPU 上真实运行产生。正式 Laya 测试使用 Apple GPU，候选起始位置逐轮轮换。示例是独立演示，无需纳入正式报告统计。

```python
import json, laya
from pathlib import Path
agent = laya.load("/path/to/laya-multilingual", device="cpu")
questions = json.loads(Path("defense/decision/questions.json").read_text())
result = agent.predict({"current_question": "2023 年的营业收入是多少？",
                        "prior_questions": []}, questions)
print(result["answers"]["route"])
print(result["answers"]["difficulty"])
```

这些输出中，choice 是被选中的选项，probabilities 是选项之间的相对概率。不能把某个选项的概率解释成对应执行模型在金融业务上的真实正确率。十个候选中的预算说明沿用旧提示，是选项描述。集群内实际生成量仍由原来的长度模型决定。

## 不调用 API 复算

```sh
python3 -m defense.decision.report
python3 -m defense.decision.replay core joey nemotron flash12 decider12 drex routefm
python3 -m defense.decision.replay laya_replay laya
python3 -m defense.decision.report
```

- 上述命令只使用本目录与已有的 Week 2、Week 3 仿真模块。report 会核对每份记录都覆盖相同的 427 轮、每组五个种子、请求流指纹、重答指纹、卡数和轮数。
- 如需从原始响应重建，设置 GF_RUNS 指向上一个仓库的 runs，运行 python3 -m defense.decision.archive。该命令核对历史输入散列、题号、版本及输出，读取 OpenRouter 的五个历史批次。只处理已校验的历史响应，不发起新调用。
- RouteFM 使用 week3/fixtures 中历史公开题画像与校准，模型头的 4,270 项分数已经在 [localstudy](../localstudy/README.md) 中复核。它的候选成功率拟合依赖项目仿真参数，不能与三分类命中率直接合并。

## 重新推理

从作者仓库获取 [ConvFinQA 原始压缩包](https://github.com/czyssrs/ConvFinQA/blob/cf3eed2d5984960bf06bb8145bcea5e80b0222a6/data.zip)。local.py 核对 dev.json 的 SHA-256。Laya 推理环境为 laya 0.7.0、PyTorch 2.5.1、Transformers 4.57.1。S1 使用 ONNX Runtime 1.29.0 CPU，四线程，按官方示例进行温度缩放。两个模型均采用公开预训练权重，未训练任何分类头。

```sh
export CF_ARCHIVE=/path/to/data.zip
export HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false
python3 -m defense.decision.local s1 /path/to/s1-llm-auto-router
DEVICE=mps PYTORCH_ENABLE_MPS_FALLBACK=1 python3 -m defense.decision.local laya /path/to/laya-multilingual
python3 -m defense.decision.example /path/to/laya-multilingual
```

| 权重文件 | SHA-256 |
|---|---|
| system1models/s1-llm-auto-router · model.gq.onnx | 53a02107e46be7913f148037b63b4f4735a400f91221789b0aaefcde0ad8da80 |
| convaiinnovations/laya-multilingual · model.safetensors | 9d628fd971b700382ac6f65920a86f149777b2e748e0c955fb3b19695aa8f204 |

模型权重不提交至代码目录。模型卡见[候选说明](README.md)。重跑会因硬件和负载改变计时。

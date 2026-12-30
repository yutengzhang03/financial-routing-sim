# 本地实验复现

请在仓库根目录运行命令。主时钟和 W1–W4 的既有参数保持不变。脚本不调用在线推理服务。重跑会写结果文件，建议把整个子目录复制到临时工作区后运行。

## 离线复核

以下脚本只依赖原仓库仿真代码和 Python 标准库。核对预测、配对和结构完整性，重放四个高峰样例。

```sh
python3 -m defense.localstudy.report
python3 -m defense.localstudy.audit
python3 -m defense.localstudy.verify_extra
```

## 在本机训练并试用两个分类器

当前示例为英文财报问题，参数顺序是当前问题在前、历史问句随后，历史按时间顺序。输出为查数、单步、多步三类概率，不能用作最终作答准确率。使用受信任的原项目权重，勿载入外部提供的 joblib 对象。权重文件不随仓库分发。训练时将模型和校验文件写入本地 defense/localstudy/weights/。环境为 Python 3.13.5，scikit-learn 1.6.1，NumPy 2.1.3，SciPy 1.15.3，joblib 1.4.2。

```sh
export CF_ARCHIVE=/path/to/data.zip
python3 -m defense.localstudy.train forest word
python3 -m defense.localstudy.serve_cpu forest 'What was net revenue in 2019?'
python3 -m defense.localstudy.serve_cpu word 'What was the percentage change?' 'What was net revenue in 2019?' 'And in 2018?'
```

## 本地重新训练

使用作者仓库的 [data.zip](https://github.com/czyssrs/ConvFinQA/blob/cf3eed2d5984960bf06bb8145bcea5e80b0222a6/data.zip)。脚本校验压缩包内 train.json 和 dev.json 的 SHA-256，不读取私有测试标签。文本特征包括历史问句，不含数值答案或计算程序。训练数据与验证、评估按财报和规范化文本隔离。语义分支为冻结编码器加逻辑回归，使用本地缓存的 [BGE](https://huggingface.co/BAAI/bge-base-en-v1.5) 和 [DistilBERT](https://huggingface.co/sentence-transformers/distilbert-base-nli-stsb-mean-tokens)。编码使用 PyTorch 2.5.1、Transformers 4.57.1、四 CPU 线程，最大 192 个 token。分类阶段限制线性代数库单线程。训练会重新生成所选分类器、校验文件和实验预测。

```sh
export CF_ARCHIVE=/path/to/data.zip
export BGE_ROOT=/path/to/bge-base-en-v1.5
export HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1
python3 -m defense.localstudy.fit distil
python3 -m defense.localstudy.fit bge
python3 -m defense.localstudy.train word nb char forest distil bge routefm decider12
python3 -m defense.localstudy.serve_cpu bench
```

serve_cpu bench 会逐一比对本地权重在 427 轮上的概率，再跑五次串行测速。RouteFM 和 Decider 复用 week3/fixtures 中的历史分数，原项目在计算 RouteFM 时单独做了画像和校准。可选的 python3 -m defense.localstudy.refresh 需要本机的 CF_RUNS 路径指向原 gf/runs，且有配套 RouteFM 权重、官方包和 BGE 向量。它在临时目录重建并校验全部分数，不覆盖旧归档。

## 整体仿真

```sh
export JOBS=4
python3 -m defense.localstudy.replay run1 none forest word char nb routefm decider12
python3 -m defense.localstudy.replay run2 distil
python3 -m defense.localstudy.replay run3 bge
python3 -m defense.localstudy.replay uniform1 word nb char forest distil routefm decider12
python3 -m defense.localstudy.replay uniform2 bge
python3 -m defense.localstudy.gate
python3 -m defense.localstudy.capacity sweep 540 1 direct=10,12,13,14,15,16 boost=15,17,19,21,23,25 expected=15,17,19,21,23
python3 -m defense.localstudy.capacity confirm 1800 5 direct=12,13,14 boost=14,15,16 expected=14,15,16
python3 -m defense.localstudy.capacity fine 1800 5 direct=13.5 boost=15.5 expected=15.5
```

最后重跑上方离线复核命令，生成汇总。735 次主回放为 8 个路由器 × 6 种策略 × 3 档流量 × 5 个随机种子，另加 15 次旧规则参照。统一计时 240 次只跑 direct 和 boost。切换验证 120 次，探索性容量粗筛 17 次，容量复核 60 次。合计 1,172 条仿真轨迹，评估题库仍是 120 段、427 轮。种子 301–305 用于主对照，501–505 用于长期容量，701–705 用于切换策略复核。

| 文件 | 说明 |
|---|---|
| results/recognition.csv | 对照标准运算类别的混淆矩阵和三类召回率 |
| results/routers.csv | 各分类器 F1、决策耗时及相对仿真能力表的拟合误差 |
| results/run1.csv、run2.csv、run3.csv | 735 条逐轨迹记录，含请求流指纹和重答指纹 |
| results/summary.csv、gain.csv | 每格五次均值、逐种子配对差 |
| results/uniform_summary.csv | 无 Router 延迟差异的统一计时对照 |
| results/switching.csv | 按最近负载启用同批代价的独立请求流检验 |
| results/stability.csv | 稳定测试各档通过次数、完成率与队列 |

策略 ID 对应关系为 direct 仅按任务、queue 最短队列、wait 最早开始、expected 单请求优化、cluster 固定同批权重、boost 动态同批权重、gate 按流量切换。模型 ID 对应关系为 forest 极端随机树、word 词级回归、nb 互补朴素贝叶斯、char 字符 SVM、distil 和 bge 为语义回归、routefm 为 RouteFM-BGE、decider12 为云端参照。

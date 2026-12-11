# D1修订 · 用公开多轮金融任务计数

**主工作负载选 ConvFinQA dev。** 作者在财报文本和表格上提供连续追问、逐轮可执行程序与执行答案。把一段对话映射为一个 task_id，每轮映射为该模型的一次调用，就有自然的步骤边界。该集于2022年发表，适合研究有依赖的数值任务的输入与答案长度。它的英语财报和短数值答案限定了结果的应用范围。[论文](https://aclanthology.org/2022.emnlp-main.421/) · [作者数据与说明](https://github.com/czyssrs/ConvFinQA)

| 其他候选 | 标注能支持的研究 | 此轮取舍 |
|---|---|---|
| FinChain（2025） | 经专家审查的参数化金融题，带可执行的符号推导，适合研究一次作答中的内部计算步骤 | 优先作为下一种任务。若将程序拆成多次调用，需要记录这是实验者的拆分。[作者项目](https://mbzuai-nlp.github.io/finchain/) |
| FinQA（2021） | 财报问答带金标准推理程序，可评估算术链 | 适合作单调用对照。与ConvFinQA有来源重叠，联合划分时按财报去重。[作者仓库](https://github.com/czyssrs/FinQA) |
| TAT-QA（2021） | 混合表格和文本，含证据、答案类型和算术推导 | 可覆盖抽取、计数与算术，调用边界需另外设计。[作者仓库](https://github.com/NExTplusplus/TAT-QA) |
| BizFinBench.v2（2026） | 中英文金融任务，包含多轮历史理解 | 延续第一周中文长度参照。作者公布的任务级输入均值与本表逐轮数字口径不同。[作者统计](https://github.com/HiThink-Research/BizFinBench.v2) |

## 实际计数

作者 data.zip 中完整 data/dev.json，421个唯一对话、1,490轮、每段2–8轮。三套分词器分别计数，共4,470条记录。当前问题和数字答案按原语言处理。P50为中位数，P95为最近秩分位数，每轮等权。

| 模型 | 输入均值 | 输入P50 | 输入P95 | 标准答案均值 | 答案P50 / P95 |
|---|---:|---:|---:|---:|---:|
| DeepSeek-V4-Flash | 899.29 | 866.5 | 1,492 | 3.68 | 4 / 5 |
| Qwen4-35B-A3B-FP8 | 1,033.93 | 980 | 1,826 | 5.86 | 6 / 8 |
| Qwen3.5-4B | 1,033.93 | 980 | 1,826 | 5.86 | 6 / 8 |

**输入构造**。依次拼接 pre_text、按行展开的 table、post_text、前轮问题与参考答案、当前问题。完整字符串一次编码，保留列分隔符、换行和固定英文问答标签。原始标注的当前程序、答案和后续提问只用来核查。历史使用标准答案属于理想历史回放，实际模型的回答或错误可能改变下一轮长度。表中计数为文本载荷，聊天模板、特殊起止符、检索耗时和缓存另计。冷前缀实验按每轮完整输入计量。

**输出边界**。1,486个答案为数字、4个为字符串，取 annotation.exe_ans_list 的值作参考（数字按JSON序列化，保留 .0）。作者程序中的操作和结果变量不直接表示生成模型的思考token。最短参考回答模式采用该列作为可见输出需求；解释型回答需另设可见输出预算。思考需求、上限与返工仍采用显式情景假设。

**真实案例**。开发集首条 `Single_MRO/2007/page_134.pdf-1` 先问2007年与2005年加权平均行权价，继而问差额，再取2005年基数并问相对变动；答案依次为60.94、25.14、35.8、25.14、1.42403。中池五次调用输入为1,316、1,339、1,362、1,389、1,422，参考答案为5、5、4、5、7 token。合计输入6,828、参考输出26。可在[逐轮长度表](turn_lengths.csv)按原始id查询。

## 复现与接入

从[作者固定版本](https://github.com/czyssrs/ConvFinQA/blob/cf3eed2d5984960bf06bb8145bcea5e80b0222a6/data.zip)取得 data.zip。在[清单](summary.json)的各模型revision下载词表到独立目录。H/L下载 tokenizer.json、tokenizer_config.json，L可使用完整的本地tokenizer快照；M下载 tiktoken.model、tokenizer_config.json。核对清单中的SHA-256。全程只用分词及统计，不需要推理权重或API密钥。

```bash
uv run --no-project --with transformers==4.57.3 --with tokenizers==0.22.2 --with tiktoken==0.12.0 \
  python week2/benchmark/count_convfinqa.py --archive /path/to/data.zip \
  --large /path/to/deepseek-tokenizer --middle /path/to/qwen4-tokenizer \
  --small /path/to/qwen3.5-tokenizer --out /tmp/convfinqa-counts
python3 -m week2.ledger --task convfinqa --model M --policy low
python3 -m week2.ledger --task convfinqa --model M --policy step
```

H/L使用 Hugging Face AutoTokenizer 的纯文本编码。M使用官方BPE词表及正则的 tiktoken 普通文本路径，并已逐轮与该revision的 Qwen4Tokenizer 核对输入、问题和答案的长度。同一段对话始终选择同一个模型。CSV的 role 是基于当前**可见问句**的简单选档假设（含变化、比例等词则review），其余为light。它可能误判只需查表的提问。步骤权重先固定1，实际输入、参考输出与情景思考量可分别替换。D2从本表按对话ID采样整链，保持原顺序，开发集用于建模；正式泛化结论需要独立划分。

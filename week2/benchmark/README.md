# 多轮问答输入

使用 ConvFinQA 的逐轮问题和参考答案统计长度，供多轮仿真构建请求流。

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

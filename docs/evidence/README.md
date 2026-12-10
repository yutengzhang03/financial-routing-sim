# 证据快照

取证日期：2026-12-09。快照用于保留第一轮实际读取的内容；模型运行时应使用配置中锁定的 revision，而不是滚动的主分支。

| 文件 | 来源 | 版本/说明 | SHA-256 |
|---|---|---|---|
| `deepseek-h100-compressa.md` | https://raw.githubusercontent.com/kaitakuai/experiments/main/2026-07/deepseek-v4-flash-4xh100/compressa-perf-comparison.md | 固定 commit `64255bf6384ee3880f51a15a191fb819cbdc195c` | `69a8c5da…6888` |
| `deepseek-h100-readme.md` | 同仓库 `README.md` | 同上 | `8857cb4a…9e3` |
| `deepseek-h100-metrics.json` | 同仓库 `artifacts/compressa_parsed.json` | 同上；含 s2 输入/输出吞吐原始指标 | `abb84bdb…9d5` |
| `qwen4-h100-recipe.json` | https://recipes.vllm.ai/Qwen/Qwen4-35B-A3B.json?hardware=h100 | 查询 `hardware=h100`；动态页面快照 | `0e1dc84f…29f` |
| `deepseek-v4-flash-model-card.md` | https://huggingface.co/deepseek-ai/DeepSeek-V4-Flash/raw/main/README.md | 取证时主分支；HF revision `60d8d70770c6776ff598c94bb586a859a38244f1` | `c4d71481…610` |
| `qwen4-model-card.md` | https://huggingface.co/Qwen/Qwen4-35B-A3B/raw/main/README.md | 取证时主分支；HF revision `96ea0a8503cae69ab63ba4710bce595e50d2998e` | `eed00fb5…b42` |

硬件规格来源：https://www.nvidia.com/en-eu/data-center/h100/ 。H100 SXM 80GB 的 FP8 dense 峰值为 1979 TFLOPS，3958 TFLOPS 标注为 with sparsity。

BizFinBench.v2 来源：https://arxiv.org/html/2601.06401v2#S3.SS4 ，作者仓库取证时 HEAD 为 `b4d65ff68a5ac1a37fbfee6e71aaa41b3a84f6e3`。本轮只使用论文表内的题量和输入均值，没有复制 benchmark 数据。

## Qoder 官方文档快照（2026-12-10）

| 文件 | 官方页面 | SHA-256 |
|---|---|---|
| `qoder/credits.md` | https://docs.qoder.com/Credits.md | `247985bc…97b5` |
| `qoder/context-compaction.md` | https://docs.qoder.com/qoder/context-compaction.md | `61143e2a…9b0` |
| `qoder/cost-usage.md` | https://docs.qoder.com/cli/sdk/cost-usage.md | `c38f85fc…f7f` |
| `qoder/custom-models.md` | https://docs.qoder.com/qoder/custom-models.md | `121daa11…7774` |
| `qoder/how-it-works.md` | https://docs.qoder.com/cli/how-it-works.md | `a367e7d8…4249` |
| `qoder/usage.md` | https://docs.qoder.com/cli/usage.md | `1bab1c77…4d96` |

解读见 [`PRODUCTION_TOKEN_RESEARCH.md`](../PRODUCTION_TOKEN_RESEARCH.md)。快照是取证日内容，不代表公司实际部署或用量。

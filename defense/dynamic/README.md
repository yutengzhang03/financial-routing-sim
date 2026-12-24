# 19 页答辩版的智能路由对照

结果页的“智能路由”统一指按负载调节同批等待权重的 `boost`。第 9 页的等权例子用于讲解计分。保留的 [18 页实验归档](../FINAL.md) 使用等权，结果略有不同。

- 第 12–13 页统一按 8 毫秒派发，读取 [三档结果](../results/e1_summary.csv)、[其他策略](../results/all_strategies.csv) 和 [完全随机](../../week3/lab/results/baseline_summary.csv) 的 all10。第 13 页选取五种策略。
- 第 14–16 页每秒发起 15 组新对话。七款 API 各回放五条相同的请求流，首答按每题历史耗时计，重答 8 毫秒。固定规则不调用路由器，按 8 毫秒基础派发。按路由器与种子等权取平均。七款路由器复用同一批五条固定规则基线。
- 第 17 页的稳定档位取自 [30 分钟复核](../results/capacity_summary.csv)。右图取 [每分钟记录](../results/capacity_minutes.csv) 中 boost、1800 秒的轨迹，合计三个模型池，再按每三分钟、五次回放求平均。

| 第 14 页对照 | 平均耗时（秒） | P95（秒） | 模拟准确率 | 每段累计排队（秒） |
|---|---:|---:|---:|---:|
| [固定规则](../results/e1_runs.csv) rule | 46.38 | 98.89 | 83.19% | 12.42 |
| [排队最少](keyed_queue.csv) queue | 45.71 | 89.23 | 89.07% | 4.40 |
| [只看自身耗时](../results/e3_keyed.csv) expected | 35.16 | 65.30 | 87.86% | 2.81 |
| [智能路由](keyed_boost.csv) boost | 34.87 | 65.14 | 88.02% | 2.87 |

与固定规则相比，智能路由在 30/35 组中提速且模拟准确率提高。与只看自身耗时相比，34/35 组平均提速，每段平均省 293 毫秒，P95 平均少 160 毫秒，排队多 52 毫秒。这部分已计入 11.51 秒的整体节省。对比基于未舍入值。均为离线仿真，不涉及新增 API 调用。

## 复算

在仓库根目录执行下面的命令。它使用 [按题回放](../e3.py) 和 [原调度器](../common.py) 对照两份新增 CSV，不覆盖归档。

```bash
python3 - <<'PY'
import csv
from math import isclose
from pathlib import Path
from defense.e3 import run
for policy in ('boost', 'queue'):
    path = Path('defense/dynamic') / f'keyed_{policy}.csv'
    with path.open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len({(r['router'], r['seed']) for r in rows}) == 35
    for r in rows:
        a = run((r['router'], int(r['seed']), policy, 'keyed'))
        for key in ('stream', 'n', 'steps', 'calls', 'cards', 'retry_hash'):
            assert str(a[key]) == r[key]
        for key in ('seconds', 'wait', 'accuracy', 'p95', 'H', 'M', 'L'):
            assert isclose(a[key], float(r[key]), abs_tol=1e-9, rel_tol=0)
    print(policy, len(rows))
PY
```

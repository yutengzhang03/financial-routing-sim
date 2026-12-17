"""Audit complete matched cells and generate D3 summary tables from seed results."""
import argparse
import csv
import hashlib
import json
import math
import statistics
from pathlib import Path

from .day3 import CASES, CONFIG, FACTORS, LAYOUT, REFERENCE, SEEDS, SETTINGS, SOURCE, csv_write

METRICS = ("throughput", "on_time_rate", "coverage", "completed_p95_s", "planned_thinking_per_task",
           "completed_tokens_per_task", "actual_thinking", "pending", "calls_waiting", "gpu_busy_s")


def interval(values):
    if any(x is None for x in values):
        return None, None, None
    mean = statistics.mean(values)
    half = 2.77645 * statistics.stdev(values) / math.sqrt(len(values))
    return mean, mean-half, mean+half


def read_runs(root):
    result = {}
    for name in ("runs.csv", "shuffle.csv"):
        with (root/name).open() as file:
            for row in csv.DictReader(file):
                key = (row["model"], row["load"], row["policy"], row["group"], int(row["seed"]))
                assert key not in result
                result[key] = {k: (float(row[k]) if row[k] else None) for k in METRICS}
                result[key]["trace"] = row["trace_digest"]
                assert int(row["tasks"])==sum(int(row[k]) for k in ("pending","complete","rejected"))
                assert 0 <= int(row["on_time"]) <= int(row["mature"]) <= int(row["tasks"])
    return result


def generate(root):
    data = read_runs(root)
    config=json.loads((root/"config.json").read_text())
    assert config["length_sha256"]==hashlib.sha256(SOURCE.read_bytes()).hexdigest()
    assert config["workflow_sha256"]==hashlib.sha256(CONFIG.read_bytes()).hexdigest()
    assert config["prefill_tokens_s"] == SETTINGS["assumptions"]["prefill_tokens_s"]
    cal,ev = set(config["calibration_cases"]),set(config["evaluation_cases"])
    reports=lambda cases:{c.split("_",1)[1].rsplit("/",1)[0] for c in cases}
    assert not reports(cal)&reports(ev)
    assert cal|ev=={case for case,m in CASES if m=="M"}
    summaries=[];differences=[]
    for model in LAYOUT:
        for load in FACTORS:
            policies=[*SETTINGS["models"][model]["levels"],"step","random","shuffle"]
            for group in ("all","2_turn","3plus_turn"):
                for policy in policies:
                    batch=[data[model,load,policy,group,seed] for seed in SEEDS]
                    target=[data[model,load,"step",group,seed] for seed in SEEDS]
                    assert all(x["trace"]==y["trace"] for x,y in zip(batch,target))
                    if policy=="shuffle":
                        assert all(x["planned_thinking_per_task"]==y["planned_thinking_per_task"]
                                   for x,y in zip(batch,target))
                    entry=dict(model=model,load=load,policy=policy,group=group,seeds=len(batch))
                    for metric in METRICS:
                        vals=[r[metric] for r in batch]
                        for suffix,value in zip(("mean","lo95","hi95"),interval(vals)):
                            entry[metric+"_"+suffix]=value
                        if policy in ("random","shuffle") and all(v is not None for v in vals):
                            delta=[t[metric]-v for t,v in zip(target,vals)]
                            mean,lo,hi=interval(delta)
                            differences.append(dict(model=model,load=load,group=group,comparison="step_minus_"+policy,
                                                    metric=metric,mean=mean,lo95=lo,hi95=hi))
                    summaries.append(entry)
    assert len(data)==len(summaries)*len(SEEDS)==855
    csv_write(root/"summary.csv",summaries)
    csv_write(root/"paired_differences.csv",differences)
    md=["# D3 · 三模型逐步思考强度基线", "",
        "48张H100按32/12/4分给大、中、小模型。每个单池实验仅向目标池发送任务，入口绑定模型，全链保持。180秒内持续输入，60秒任务期限。质量固定、无返工、冷前缀。180秒观察配60秒示例期限，给前120秒进入的任务留足完整判定时间。三档压力取标定参考流量的35%、100%、150%。各池负载分别标定，表内比较采用同池同流。", "",
        "## 负载与对照", "",
        "本轮采用 [W2 服务设定](../../README.md)，H/M/L 的单副本 prefill 约为 30,000 / 25,000 / 58,716 token/s。按新服务时间重算各池基准流量。固定流量下的速度对照见 [D4](../d4/README.md)。", "",
        f"ConvFinQA dev按公司/财年分组，固定{len(cal)}段对话用于标定，另{len(ev)}段用于评估。每池固定高思考档，在一个副本上重放256个同时可用的标定轮次，取中间约60%完成斜率。三个种子平均后乘副本数、除以标定集平均轮数，得到参考任务/秒。真实依赖链从空系统开始；参考值只用于选择压力档。", "",
        "|池 / 参考档|副本|参考任务/秒|轻载 / 近容量 / 高压（任务/秒）|参考档三档期末排队调用数|",
        "|---|---:|---:|---|---|"]
    lookup={(r["model"],r["load"],r["policy"],r["group"]):r for r in summaries}
    for model,ref in config["reference"].items():
        rates=" / ".join(f'{ref["rates"][k]:.3f}' for k in FACTORS)
        queues=" / ".join(f'{lookup[model,k,ref["level"],"all"]["calls_waiting_mean"]:.1f}' for k in FACTORS)
        md.append(f'|{model} / {ref["level"]}|{ref["replicas"]}|{ref["reference_tasks_s"]:.3f}|{rates}|{queues}|')
    md+=["","固定档全部枚举（大池3档，中池4档，小池3档）。按步规则沿用D1可见问句特征。在线随机基线仅用标定集学到的review比例（58.91%）和种子抽档。三池按步使用的轻/审查档分别为off/high、low/high、on_short/on_long。小池短/长预算属理论情景。",
         "", "等预算补充对照在每项任务内部打乱规则原先选定的档位，保证每个任务的全链计划思考量、可见输出与档位次数完全相同。这项离线消融需预知全链档位集合，仅用于隔离档位顺序。在线随机和按步规则均在调用边界作决策。",
         "", "总计240次固定档、规则及在线随机实验，另加45次任务内打乱，共285次。每格5个种子；各策略复用相同任务、到达时间与模型绑定。明细另按2轮和3轮以上拆分。已到期限的任务分母仅包括在前120秒进入的任务。积压包括在途任务，排队调用单列。P95仅描述完成子集，配套提供完成覆盖率。",
         "", "## 高压下的分池结果", "",
         "|池|策略|计划思考token/任务|窗口吞吐（任务/秒）|已到期按时率|完成覆盖|完成子集P95（秒）|期末在途任务|",
         "|---|---|---:|---:|---:|---:|---:|---:|"]
    for model in LAYOUT:
        for p in [*SETTINGS["models"][model]["levels"],"step","random","shuffle"]:
            r=lookup[model,"heavy",p,"all"]
            md.append(f'|{model}|{p}|{r["planned_thinking_per_task_mean"]:.1f}|{r["throughput_mean"]:.3f}|{r["on_time_rate_mean"]:.1%}|{r["coverage_mean"]:.1%}|{r["completed_p95_s_mean"]:.2f}|{r["pending_mean"]:.1f}|')
    md+=["","## 高压下，按步规则比随机多完成了多少任务？","","差值按相同种子计算后平均。括号为配对差值95% t区间，单位是任务/秒。负数表示按步规则完成得更少。预算偏差以在线随机相对按步的全到达任务计划思考量计算。","",
         "|池|在线随机预算偏差|按步减在线随机|按步减任务内等预算打乱|","|---|---:|---:|---:|"]
    for model in LAYOUT:
        cost=lambda p:lookup[model,"heavy",p,"all"]["planned_thinking_per_task_mean"]
        vals=[]
        for policy in ("random","shuffle"):
            d=next(r for r in differences if (r["model"],r["load"],r["group"],r["comparison"],r["metric"])==
                   (model,"heavy","all","step_minus_"+policy,"throughput"))
            vals.append(f'{d["mean"]:+.3f} [{d["lo95"]:+.3f}, {d["hi95"]:+.3f}]')
        md.append(f'|{model}|{cost("random")/cost("step")-1:+.1%}|{vals[0]}|{vals[1]}|')
    middle = next(r for r in differences if (r["model"],r["load"],r["group"],r["comparison"],r["metric"])==
                  ("M","heavy","all","step_minus_shuffle","throughput"))
    coverage = lookup["M","heavy","step","all"]["coverage_mean"]
    md+=["",f"中池按步策略的完成覆盖率为 {coverage:.1%}。在线随机的实际思考预算会随任务组成波动。每项任务的预算配平后，中池的吞吐差为 {middle['mean']:+.3f} 任务/秒，区间 [{middle['lo95']:+.3f}, {middle['hi95']:+.3f}]。完成子集 P95 需结合覆盖率解读。",
         "", "此外对D1的四步财报和两步制度问答做了26次单任务控制回放。三模型的所有固定档和按步档均完成整链，各步token与D1合成账单逐一核对。这些是机制样例。[控制轨迹](workflow_controls.csv)"]
    short=lookup["M","heavy","step","2_turn"]
    long=lookup["M","heavy","step","3plus_turn"]
    md.append(f'按对话长度拆开，中池高压按步策略的2轮/3轮以上已到期按时率为{short["on_time_rate_mean"]:.1%}/{long["on_time_rate_mean"]:.1%}，完成子集P95为{short["completed_p95_s_mean"]:.1f}/{long["completed_p95_s_mean"]:.1f}秒，覆盖率为{short["coverage_mean"]:.1%}/{long["coverage_mean"]:.1%}。')
    md+=["","![高压下按步规则相对两种对照的吞吐差和区间](budget-comparison.png)","","## 复核与使用","","[逐种子主实验](runs.csv) · [等预算对照](shuffle.csv) · [各负载及任务长度汇总](summary.csv) · [配对差值](paired_differences.csv) · [冻结配置与样本划分](config.json)",
         "", "完整任务的计划预算包括截止前尚未提交的轮次，仅用于事后对照。实际生成量只计到窗口终点。completed_tokens_per_task只统计完整任务，actual_thinking为窗内实际思考总量。报告中的百分比为种子内比率的等权平均；区间仅度量随机种子波动。",
         "", "复现时从仓库根目录依次运行：", "", "~~~bash","python3 -m week2.baseline.day3 --out /tmp/gf2-d3","python3 -m week2.baseline.day3 --out /tmp/gf2-d3 --shuffle-only","python3 -m week2.baseline.day3_controls --out /tmp/gf2-d3","python3 -m week2.baseline.day3_report --out /tmp/gf2-d3","uv run --no-project --with matplotlib==3.10.8 python -m week2.baseline.day3_plot --out /tmp/gf2-d3","~~~"]
    (root/"README.md").write_text("\n".join(md)+"\n")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=CONFIG.parent/"baseline"/"d3")
    generate(parser.parse_args().out)

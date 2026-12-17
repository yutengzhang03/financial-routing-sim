"""Render the D3 comparison from paired seed differences."""
import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from week2.ledger import CONFIG


def draw(root):
    with (root/"paired_differences.csv").open() as f:
        data = {(r["model"],r["comparison"]):r for r in csv.DictReader(f)
                if r["group"]=="all" and r["load"]=="heavy" and r["metric"]=="throughput"}
    fig, ax = plt.subplots(figsize=(8.2,3.4),layout="constrained")
    for comparison,label,color,offset in (
        ("step_minus_random","vs. calibrated random","#398c84",.12),
        ("step_minus_shuffle","vs. equal-budget shuffle","#8053ad",-.12)):
        for i,model in enumerate("HML"):
            r=data[model,comparison]
            value,lo,hi=[float(r[k]) for k in ("mean","lo95","hi95")]
            ax.errorbar(value,2-i+offset,xerr=[[value-lo],[hi-value]],fmt="o",capsize=4,
                        color=color,label=label if i==0 else None)
    ax.set_yticks(range(3),["Qwen3.5-4B","Qwen4-35B-A3B","DeepSeek-V4-Flash"])
    ax.set_ylim(-.55,2.55)
    ax.axvline(0,color="#647280",linewidth=1,linestyle="--")
    ax.set_xlabel("Step rule minus control, completed tasks / second")
    ax.set_title("High load per pool  |  Paired mean and 95% t interval, 5 seeds",loc="left")
    ax.spines[["top","right"]].set_visible(False)
    ax.legend(loc="lower right",frameon=False)
    fig.savefig(root/"budget-comparison.png",dpi=160)
    plt.close(fig)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=CONFIG.parent/"baseline"/"d3")
    draw(parser.parse_args().out)

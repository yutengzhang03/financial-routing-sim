"""Generate the table supporting the revised deck, using the recorded replications."""

from .report import read, mean, save


def tables():
    names = {
        "forest": "ExtraTrees",
        "word": "词级逻辑回归",
        "char": "字符 SVM",
        "nb": "互补朴素贝叶斯",
        "distil": "DistilBERT 回归",
        "bge": "BGE 回归",
        "routefm": "RouteFM",
        "decider12": "Decider（云端）",
    }

    def keep(r):
        return float(r["qps"]) == 15 and r["policy"] == "boost"

    runs = {r["router"]: r for r in read("summary.csv") if keep(r)}
    uniform = {r["router"]: r for r in read("uniform_summary.csv") if keep(r)}
    routers = {r["router"]: r for r in read("routers.csv")}
    rows = []
    for key, label in names.items():
        m = routers[key]
        r = runs[key]
        rows.append(
            dict(
                model=label,
                recognition=(
                    round(float(m["class_acc"]) * 100, 1) if m["class_acc"] else ""
                ),
                p50_ms=round(float(m["p50"]), 2),
                ttft=round(float(r["ttft"]), 3),
                ttlt=round(float(r["ttlt"]), 2),
                seconds=round(float(r["seconds"]), 2),
                sim_acc=round(float(r["accuracy"]) * 100, 2),
                no_overhead_seconds=round(float(uniform[key]["seconds"]), 2),
            )
        )
    save("selection.csv", rows)
    return rows


if __name__ == "__main__":
    tables()

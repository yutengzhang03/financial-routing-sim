"""Recompute summary tables and self-contained viewer from the paired event runs."""

import os, json, csv
from pathlib import Path
from statistics import mean
from run import BASE, run
import show

os.chdir(Path(__file__).resolve().parent)
allruns = []
matrices = {}
summaries = []
display = {}
baseline_matrices = set()
for spec in sorted(Path(".").glob("*.json")):
    tag = spec.stem
    if not (Path("results") / (tag + ".csv")).exists():
        continue
    config = json.loads(spec.read_text())
    rows = list(csv.DictReader(open("results/" + tag + ".csv")))
    expected = list(run(config))
    assert len(rows) == len(expected), (tag, len(rows), len(expected))
    grouped = {}
    for row, (k, M, u, seed, duration, warm, full, kwargs) in zip(rows, expected):
        assert row["name"] == k and int(row["users"]) == u and int(row["seed"]) == seed
        assert all(0 <= float(row[m]) <= 1.000001 for m in "HML")
        assert abs(sum(float(row["share" + m]) for m in "HML") - 1) < 1e-6
        assert (
            abs(sum(float(row["wait" + m]) for m in "HML") - float(row["avgq"])) < 1e-5
        )
        mat = {**BASE, **M}
        if k in matrices:
            assert matrices[k] == mat
        matrices[k] = mat
        pure = not kwargs
        if pure:
            baseline_matrices.add(json.dumps(mat, sort_keys=True))
        allruns.append((tag, row, pure))
        grouped.setdefault((k, u), []).append(row)
    for d in show.load(tag):
        k, u = d["name"], d["users"]
        group = grouped[k, u]
        matches = [v for v in config if u in v["users"] and k in v["matrices"]]
        assert len(matches) == 1
        cfg = matches[0].get("config", {})
        d["tag"] = tag
        d["caps"] = "/".join(str(v) for v in cfg.get("concurrency", [24, 32, 48]))
        d["output"] = cfg.get("visible") or "variable"
        d["input"] = cfg.get("prompt") or "source"
        d["score_only"] = bool(cfg.get("score_only"))
        d["spread"] = max(d[m] for m in "HML") - min(d[m] for m in "HML")
        d["seeds"] = " ".join(r["seed"] for r in group)
        d["active"] = "/".join(
            "%.2f" % (d[m] * cap * n)
            for m, cap, n in zip("HML", cfg.get("concurrency", [24, 32, 48]), (9, 9, 3))
        )
        summaries.append(d)
        if tag in ("validate", "confirm", "bias", "holdout", "border"):
            display[f"{tag}/{k}/{u}"] = {
                **d,
                "traces": [[float(n) for n in r["qseries"].split()] for r in group],
            }
with open("results/summary.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=summaries[0].keys())
    w.writeheader()
    w.writerows(summaries)
with open("results/matrices.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(
        ["name", "action", "lookup_percent", "single_percent", "compound_percent"]
    )
    for k, mat in matrices.items():
        for a, row in mat.items():
            w.writerow([k, a, *row])
n = sum(p for t, r, p in allruns)


def high(r):
    return float(r["floor"]) >= 0.80 and float(r["range"]) <= 0.15


def stable(r):
    return (
        abs(float(r["slope"])) <= 1
        and abs(float(r["pending"])) <= 1
        and float(r["avgq"]) < 10
        and abs(float(r["rate"]) - float(r["finished"])) / float(r["rate"]) <= 0.01
    )


print(
    "all",
    len(allruns),
    "pure",
    n,
    "matrices",
    len(baseline_matrices),
    "high",
    sum(p and high(r) for t, r, p in allruns),
    "high & stable",
    [(t, r["name"], r["users"]) for t, r, p in allruns if p and high(r) and stable(r)],
)
for t, r, p in allruns:
    if t == "holdout" and r["name"] == "s132_512":
        print(r["users"], r["seed"], high(r), stable(r), round(float(r["avgq"]), 2))
template = Path("template.html.in")
if template.exists():
    names = {k.split("/")[1] for k in display}
    data = dict(
        results=display,
        matrices={k: matrices[k] for k in names},
        count=len(baseline_matrices),
    )
    Path("index.html").write_text(
        template.read_text().replace(
            "/*DATA*/", json.dumps(data, separators=(",", ":"))
        )
    )

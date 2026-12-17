"""Cross-check each individual serving replica against its pool mean."""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean
import json, csv
import run
from week2.predict import engine
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent


def audit(job):
    name, _, users, seed, T, w, _, kwargs = job
    simulate = engine.simulate
    rows = []

    def capture(*args, **kw):
        metrics, hist, calls = simulate(*args, **kw)
        cfg = args[3]
        totals = {(m, i): 0 for m in cfg.layout for i in range(cfg.layout[m])}
        for c in calls:
            totals[c.model, c.replica] += max(0, min(c.end, T) - max(c.start, w))
        for (m, i), duration in totals.items():
            rows.append(
                dict(
                    name=name,
                    seconds=T,
                    users=users,
                    seed=seed,
                    pool=m,
                    replica=i,
                    slots=cfg.limit(m),
                    occupancy=duration / (T - w) / cfg.limit(m),
                )
            )
        return metrics, hist, calls

    with patch.object(engine, "simulate", capture):
        summary = run.evaluate(job)
    for m in "HML":
        assert (
            abs(mean(r["occupancy"] for r in rows if r["pool"] == m) - summary[m])
            < 1e-8
        )
    return rows


if __name__ == "__main__":
    jobs = []
    for tag, name, n in [
        ("holdout", "s132_512", 415),
        ("validate", "base", 750),
        ("validate", "s132", 750),
    ]:
        jobs.extend(
            j
            for j in run.run(json.loads((ROOT / (tag + ".json")).read_text()))
            if j[0] == name and j[2] == n
        )
    with ProcessPoolExecutor(4) as pool:
        rows = [r for result in pool.map(audit, jobs) for r in result]
    with (ROOT / "results/replicas.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    for k in ["base", "s132", "s132_512"]:
        for m in "HML":
            group = [r for r in rows if r["name"] == k and r["pool"] == m]
            vals = [
                mean(r["occupancy"] for r in group if r["replica"] == i)
                for i in sorted(set(r["replica"] for r in group))
            ]
            print(
                k, m, round(min(vals) * 100, 2), round(max(vals) * 100, 2), flush=True
            )

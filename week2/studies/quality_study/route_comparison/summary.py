from pathlib import Path
import csv, math
from statistics import mean, stdev
from collections import defaultdict

root = Path(__file__).resolve().parent


def read(path):
    with open(path) as f:
        return list(csv.DictReader(f))


def metrics():
    groups = defaultdict(list)
    hashes = defaultdict(set)
    for name in ("demo", "full", "sweep", "extra", "lower", "near", "matched"):
        for row in read(root / (name + ".csv")):
            groups[int(row["duration"]), int(row["users"]), row["policy"]].append(row)
            hashes[row["duration"], row["users"], row["seed"]].add(
                (row["stream_id"], row["tasks"])
            )
    assert all(len(v) == 1 for v in hashes.values())
    return groups


def summarize(groups):
    summary = []
    for (duration, n, name), rows in groups.items():
        out = dict(seconds=duration, users=n, policy=name, runs=len(rows))
        for key in [
            "accuracy",
            "mean_s",
            "wait_s",
            "other_s",
            "retries",
            "avgq",
            "trend",
            "arrivals",
            "finished",
        ]:
            out[key] = mean(float(r[key]) for r in rows)
        summary.append(out)
    return summary


if __name__ == "__main__":
    groups = metrics()
    data = summarize(groups)
    for d in data:
        print(
            "%4d %3d %10s %d %5.2f%% %7.2fs wait%7.2f other%6.2f trend%+7.1f good%5.2f"
            % (
                d["seconds"],
                d["users"],
                d["policy"],
                d["runs"],
                100 * d["accuracy"],
                d["mean_s"],
                d["wait_s"],
                d["other_s"],
                d["trend"],
                d["finished"],
            )
        )
    if len(data) == 53 and all(d["runs"] == 5 for d in data):
        from compare import study

        ref = {
            r["seed"]: r
            for r in read(study.ROOT / "results/holdout.csv")
            if r["name"] == "s132_512" and r["users"] == "415"
        }
        for r in groups[3600, 415, "p95"]:
            for a, b in [
                ("accuracy", "acc"),
                ("mean_s", "latency"),
                ("trend", "slope"),
                ("avgq", "avgq"),
            ]:
                assert math.isclose(float(r[a]), float(ref[r["seed"]][b]), abs_tol=1e-8)
        print("Verified five paired runs against quality_study/holdout.")
        with (root / "summary.csv").open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=data[0])
            writer.writeheader()
            writer.writerows(data)
        for T in (180, 3600):
            for name in ["H", "H48", "joint"]:
                a = groups[T, 415, "p95"]
                b = groups[T, 415, name]
                assert [r["seed"] for r in a] == [r["seed"] for r in b]
                diffs = [
                    100 * (float(x["accuracy"]) - float(y["accuracy"]))
                    for x, y in zip(a, b)
                ]
                uncertainty = 2.776 * stdev(diffs) / math.sqrt(5)
                print(T, name, "delta pp %.3f +/- %.3f" % (mean(diffs), uncertainty))

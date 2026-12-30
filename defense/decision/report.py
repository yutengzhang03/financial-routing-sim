"""Verify 427 keyed records per model and pair all simulated workload streams."""

import json, csv, statistics as st
from collections import defaultdict, Counter
from .replay import OUT, BANK, entries


def save(name, rows):
    with (OUT / name).open("w") as f:
        w = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main():
    records = []
    for name in ["laya", "joey", "flash12", "nemotron", "decider12", "drex", "s1"]:
        raw = json.loads((OUT / (name + ".json")).read_text())
        assert len(raw) == len({(r["case"], r["turn"]) for r in raw}) == 427
        times = [r["ms"] for r in raw]
        rec = dict(
            router=name,
            n=len(raw),
            p50_ms=round(st.median(times), 2),
            p95_ms=round(sorted(times)[405], 2),
        )
        if name != "s1":
            ref = entries(name)
            counts = Counter(x[2] for x in ref.values())
            rec["hits"] = sum(
                r["choice"]
                == ["lookup", "single", "multi"][
                    BANK[r["case"]][r["turn"]]["difficulty"]
                ]
                for r in raw
            )
            rec["acc_pct"] = round(100 * rec["hits"] / len(raw), 2)
            rec.update(
                {
                    m: sum(n for k, n in counts.items() if k.startswith(m + "/"))
                    for m in "LMH"
                }
            )
            rec["frequent"], rec["frequent_n"] = counts.most_common(1)[0]
        else:
            print(
                "S1 bins",
                Counter(r["difficulty5"].index(max(r["difficulty5"])) + 1 for r in raw),
            )
        records.append(rec)
    save("routers.csv", records)
    grouped = defaultdict(list)
    pairs = defaultdict(set)
    for path in ["core.csv", "laya_replay.csv"]:
        for r in csv.DictReader((OUT / path).open()):
            pairs[r["rate"], r["seed"]].add(
                tuple(
                    r[k]
                    for k in ["n", "stream", "calls", "steps", "retry_hash", "cards"]
                )
            )
            grouped[r["router"], r["policy"], float(r["rate"])].append(r)
    assert len(pairs) == 15 and all(len(v) == 1 for v in pairs.values())
    assert len(grouped) == 81
    report = []
    for (name, policy, q), rows in sorted(grouped.items()):
        assert len(rows) == 5 and {int(r["seed"]) for r in rows} == set(range(301, 306))
        row = dict(router=name, policy=policy, rate=round(q, 2))
        row.update(
            {
                k: round(st.mean(float(r[k]) for r in rows), 5)
                for k in ["seconds", "accuracy", "wait", "p95", "H", "M", "L"]
            }
        )
        report.append(row)
    save("summary.csv", report)
    print("verified", sum(map(len, grouped.values())), "runs")


if __name__ == "__main__":
    main()

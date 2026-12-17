from statistics import mean
from collections import defaultdict
import csv, sys


def load(name):
    groups = defaultdict(list)
    for row in csv.DictReader(open("results/" + name + ".csv")):
        if row["qseries"] is None:
            continue
        groups[(row["name"], int(row["users"]))].append(row)
    data = []
    for (k, u), rows in groups.items():
        d = {
            a: mean(float(r[a]) for r in rows) if rows[0][a] else None
            for a in rows[0]
            if a not in ["name", "qseries", "seed"]
        }
        d.update(
            name=k,
            users=u,
            n=len(rows),
            worst=max(float(r["avgq"]) for r in rows),
            maxdrift=max(float(r["slope"]) for r in rows),
            minload=min(d[m] for m in "HML"),
        )
        data.append(d)
    return data


def show(d):
    def perc(f):
        return "/".join("%4.1f" % (d[f + m] * 100) for m in "HML")

    print(
        "%12s %4d %d" % (d["name"], d["users"], d["n"]),
        perc(""),
        perc("busy"),
        "Q%6.1f drift%+5.1f B%+5.1f  acc%.2f t%5.1f"
        % (
            d["avgq"],
            d["slope"],
            d["pending"],
            100 * (d["acc"] or 0),
            d["latency"] or 0,
        ),
    )


if __name__ == "__main__":
    for tag in sys.argv[1:]:
        for row in load(tag):
            show(row)

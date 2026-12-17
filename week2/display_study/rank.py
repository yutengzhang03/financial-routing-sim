from experiment import *
from collections import defaultdict


def read(tag):
    g = defaultdict(list)
    for row in csv.DictReader(open(R / "results" / (tag + ".csv"))):
        if row["blocks"] is not None:
            g[
                row["policy"],
                int(row["users"]),
                int(row["x"]),
                int(row["y"]),
                float(row["mix"]),
            ].append(row)
    for (p, u, x, y, m), rows in g.items():
        a = {"p": p, "u": u, "x": x, "y": y, "m": m, "n": len(rows)}
        for key in (
            "H",
            "M",
            "L",
            "queue",
            "drift",
            "pending",
            "t",
            "acc",
            "q95",
            "qfirst",
            "qlast",
            "incoming",
            "finished",
        ):
            a[key] = mean(float(r[key]) for r in rows) if rows[0][key] else 0.0
        a["floor"] = min(a[k] for k in "HML")
        a["gap"] = max(a[k] for k in "HML") - a["floor"]
        a["maxq"] = max(float(r["queue"]) for r in rows)
        a["maxd"] = max(abs(float(r["drift"])) for r in rows)
        yield a


def show(r):
    print(
        "%7s %3d %4d %4d %.2f %d" % (r["p"], r["u"], r["x"], r["y"], r["m"], r["n"]),
        "/".join("%4.1f" % (100 * r[k]) for k in "HML"),
        "Q%5.2f D%+5.2f B%+5.2f %4.1fs %.2f%%"
        % (r["queue"], r["drift"], r["pending"], r["t"], r["acc"] * 100),
    )


if __name__ == "__main__":
    for tag in sys.argv[1:]:
        for r in read(tag):
            show(r)

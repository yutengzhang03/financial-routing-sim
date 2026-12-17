import collections, csv, sys
from statistics import mean


def read(tag):
    groups = collections.defaultdict(list)
    for r in csv.DictReader(open("results/" + tag + ".csv")):
        if r["blocks"] == None:
            continue
        groups[(r["policy"], int(r["users"]), r["cards"], r["duration"], r["warmup"])].append(r)
    out = []
    for (p, u, c, duration, warmup), rows in groups.items():
        d = dict(policy=p, users=u, cards=c, reps=len(rows), full=rows)
        for (
            k
        ) in "queue q95 qmax drift pending incoming finished qfirst qlast t acc H M L shareH shareM shareL gap waitH waitM waitL".split():
            d[k] = mean(float(r[k]) for r in rows if r[k]) if rows[0][k] else 0.0
        d["spread"] = max(d[k] for k in "HML") - min(d[k] for k in "HML")
        d["worst"] = max(float(r["queue"]) for r in rows)
        out.append(d)
    return out


def show(d):
    print(
        "%s %4d %8s %2d   %4.1f/%4.1f/%4.1f   %4.1f  Q%5.1f  dQ%+5.1f dN%+5.1f  avg%4.1f acc%5.2f"
        % (
            d["policy"][0],
            d["users"],
            d["cards"],
            d["reps"],
            *[d[k] * 100 for k in "HML"],
            d["spread"] * 100,
            d["queue"],
            d["drift"],
            d["pending"],
            d["t"],
            100 * d["acc"],
        )
    )


if __name__ == "__main__":
    for tag in sys.argv[1:]:
        data = read(tag)
        for p, u in sorted(set((d["policy"], d["users"]) for d in data)):
            g = [d for d in data if d["policy"] == p and d["users"] == u]
            if tag == "screen":
                print(p, u, len(g), min(d["queue"] for d in g))
                a = sorted(
                    [d for d in g if d["queue"] < 10 and d["drift"] < 10],
                    key=lambda x: x["spread"],
                )
                b = sorted(g, key=lambda x: x["queue"])
                c = sorted(g, key=lambda x: x["spread"])
                for d in [*a[:4], *b[:1], *c[:1]]:
                    show(d)
            else:
                for d in sorted(g, key=lambda x: x["spread"]):
                    show(d)

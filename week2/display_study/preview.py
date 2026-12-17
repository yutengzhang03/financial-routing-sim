from experiment import *
from week2.switch.web import generate as rules
from week2.predict.web import generate as expect
import gzip


def demo(p, n, x, y):
    params = dict(
        cards=[36, 9, 3],
        horizon=180,
        cache=True,
        policy=p,
        users=n,
        input=x or None,
        visible=y or None,
        detection=80,
        false_alarm=5,
        gap=1,
    )
    api = rules
    if p == "predict":
        params["target"] = 95
        api = expect
    calls = json.loads(gzip.decompress(api(params)))["calls"]
    row = dict(policy=p, users=n, inputs=x, outputs=y)
    for t in [75, 120, 179]:
        active = [c for c in calls if c[6] != None and c[6] <= t * 1e6 < (c[7] or 1e12)]
        row[str(t)] = [
            round(100 * sum(c[2] == m for c in active) / k)
            for m, k in zip("HML", [216, 288, 144])
        ] + [sum(c[5] <= t * 1e6 < (c[6] if c[6] is not None else 1e12) for c in calls)]
    return row


if __name__ == "__main__":
    with open(R / "results" / "demo.csv", "w") as f:
        rows = [
            demo(p, n, x, y)
            for p in ("joint", "predict")
            for n, x, y in [
                (450, 0, 0),
                (300, 0, 256),
                (300, 0, 320),
                (250, 0, 512),
                (200, 4096, 512),
                (200, 0, 768),
                (300, 0, 512),
                (300, 0, 640),
            ]
        ]
        wr = csv.DictWriter(f, fieldnames=rows[0])
        wr.writeheader()
        wr.writerows(rows)
        for r in rows:
            print(*r.values())

from rank import *
from hybrid import mixed
from week2.predict import engine
from week2.switch.engine import simulate


def sample(d):
    p, n, x, y = d["p"], d["u"], d["x"], d["y"]
    cfg = Config(visible=y, prompt=x or None)
    tasks = stream(n, 101)
    if p == "joint":
        calls = simulate(tasks, 101, cfg, trace=True)[2]
    else:
        with mixed(int(p[6:]) / 100) if p.startswith("static") else nullcontext():
            calls = engine.simulate(tasks, 101, cfg=cfg, finish_all=False)[2]
    events = []
    for c in calls:
        assert c.replica < cfg.layout[c.model]
        events.append(
            [
                c.model,
                c.replica,
                round(c.arrival, 4),
                round(c.start or 9999, 4),
                round(c.end or 9999, 4),
                2 if c.retry else int(c.high),
            ]
        )
    return events


def build():
    cases = []
    for p, n, x, y in [
        ("joint", 250, 0, 512),
        ("predict", 250, 0, 512),
        ("joint", 200, 4096, 512),
        ("joint", 300, 0, 320),
        ("predict", 300, 0, 320),
        ("predict", 300, 0, 512),
        ("predict", 300, 0, 640),
        ("static80", 300, 0, 512),
        ("static80", 250, 0, 768),
        ("static75", 300, 0, 640),
    ]:
        tag = "testmix" if p.startswith("static") else "long"
        d = next(
            r for r in read(tag) if (p, n, x, y) == (r["p"], r["u"], r["x"], r["y"])
        )
        assert d["n"] == 3 and d["maxd"] < 0.1
        cases.append({**d, "events": sample(d)})
    (R / "index.html").write_text(
        (R / "template.html.in")
        .read_text()
        .replace("/*DATA*/", json.dumps(cases, separators=(",", ":")))
    )
    with (R / "results/recommended.csv").open("w", newline="") as f:
        w = csv.DictWriter(
            f, fieldnames=[k for k in cases[0] if k != "events"], extrasaction="ignore"
        )
        w.writeheader()
        w.writerows(cases)


if __name__ == "__main__":
    build()

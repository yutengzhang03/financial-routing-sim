from pathlib import Path
import csv, sys, json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from statistics import mean
from unittest.mock import patch
from contextlib import nullcontext
from itertools import product

R = Path(__file__).resolve().parent
if (R.parents[1] / "predict").exists():
    sys.path.insert(0, str(R.parents[2]))
from week2.studies.allocation import scan
from week2.switch.policy import Config, BANK, stream

assert Config().cards == (36, 9, 3) and Config().concurrency == (24, 32, 48)


def evaluate(job):
    p, u, x, y, s, t, w, full, subset = job

    def conf(**kw):
        return Config(**kw, prompt=x or None, visible=y or None)

    orig = scan.stream

    def mix(users, seed, horizon):
        from random import Random

        rng = Random(seed + 38000)
        simple = [
            a
            for a, steps in BANK.items()
            if sum(st["signal"] == "lookup" for st in steps) >= 0.6 * len(steps)
        ]
        return [
            replace(t, case=rng.choice(simple)) if rng.random() < subset else t
            for t in orig(users, seed, horizon)
        ]

    from hybrid import mixed

    split = p.startswith("static")
    routing = mixed(int(p[6:]) / 100) if split else nullcontext()
    with routing, patch.object(scan, "Config", conf), patch.object(
        scan, "stream", mix if subset else orig
    ):
        mix.cache_clear = orig.cache_clear
        r = scan.test(((36, 9, 3), "predict" if split else p, u, s, t, w, full))
        r["policy"] = p
    return dict(x=x, y=y, mix=subset, **r)


def inputs(group):
    if group == "search":
        for p in ("joint", "predict", "p_93"):
            for n in [300, 450, 225, 375, 150, 500, 600]:
                for x in (0, 4096, 8192):
                    for y in (0, 96, 128, 192, 256, 384, 512, 768, 1024):
                        if n * (y or 70) > 234000:
                            continue
                        yield p, n, x, y, 101, 180, 60, False, 0
    else:
        for p, u, x, y, seeds, t, w, full, subset in json.load(
            open(R / (group + ".json"))
        ):
            for n, s in product(u, seeds):
                yield p, n, x, y, s, t, w, full, subset


if __name__ == "__main__":
    tag = sys.argv[1]
    with ProcessPoolExecutor(int(sys.argv[2])) as ex, (
        R / "results" / (tag + ".csv")
    ).open("w", newline="") as f:
        for i, r in enumerate(ex.map(evaluate, inputs(tag))):
            if not i:
                writer = csv.DictWriter(f, fieldnames=list(r))
                writer.writeheader()
            writer.writerow(r)
            if i % 10 == 0:
                f.flush()

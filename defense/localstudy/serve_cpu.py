"""Minimal in-process Router for English financial questions. No network or GPU access."""

from pathlib import Path
from time import perf_counter_ns
import json, sys, hashlib
import joblib
import numpy as np
from scipy.special import softmax

ROOT = Path(__file__).parent


def model(name):
    if name not in ("forest", "word"):
        raise ValueError(name)
    # Only use locally trained models. Never deserialize a path supplied by a caller.
    folder = ROOT / "weights"
    path = folder / (name + ".joblib")
    if not path.exists() or not (folder / "checksums.json").exists():
        raise SystemExit("Train the local models first: python3 -m defense.localstudy.train forest word")
    if (
        hashlib.sha256(path.read_bytes()).hexdigest()
        != json.loads((folder / "checksums.json").read_text())[name]
    ):
        raise RuntimeError("Checkpoint changed")
    m, t = joblib.load(path)

    def predict(question, previous=()):
        if not question.strip():
            raise ValueError("Empty question")
        text = (
            "Q: "
            + question
            + (" [SEP] Previous: " + " | ".join(previous[::-1]) if previous else "")
        )
        scores = (
            m.decision_function([text])
            if name == "word"
            else np.log(m.predict_proba([text]).clip(1e-7))
        )
        return softmax(scores[0] / t).tolist()

    return predict


def bench():
    from .fit import rows

    _, _, test = rows()
    stats = {}
    for key in ("forest", "word"):
        m = model(key)
        archive = json.loads((ROOT / "results" / (key + ".json")).read_text())
        items = []
        for k, i, q, y in test:
            raw, _, hist = q[3:].partition(" [SEP] Previous: ")
            items.append((raw, hist.split(" | ")[::-1] if hist else []))
        for x, ref in zip(items, archive["turns"], strict=True):
            assert np.allclose(m(*x), ref[2], atol=1e-9, rtol=1e-6)
        times = []
        for _ in range(5):
            for x in items:
                a = perf_counter_ns()
                m(*x)
                times.append((perf_counter_ns() - a) / 1e6)
        stats[key] = dict(
            count=len(times),
            ms_p50=float(np.median(times)),
            ms_p95=float(np.quantile(times, 0.95)),
            ms_mean=float(np.mean(times)),
            serial_calls_per_s=1000 / np.mean(times),
            artifact_bytes=(ROOT / "weights" / (key + ".joblib")).stat().st_size,
        )
    (ROOT / "results" / "cpu.json").write_text(json.dumps(stats, indent=2) + "\n")
    print(stats)


if __name__ == "__main__":
    if sys.argv[1] == "bench":
        bench()
    else:
        m = model(sys.argv[1])
        print(
            json.dumps(
                dict(zip(["lookup", "single", "multi"], m(sys.argv[2], sys.argv[3:])))
            )
        )

"""Rebuild offline Router inputs for the current W2 ten-action profile.

Only this command needs RouteFM, torch, numpy, scipy, and the original archives.
No questions, reference answers, credentials, or model weights enter the fixture.
"""

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
from statistics import median
import sys
import zipfile
from week2.baseline.day3 import split_cases, CASES
from week2.switch.policy import BANK
from week2.switch.prepare import describe
from week2.predict.solver import HIGH_ACTIONS
from week2.switch.engine import PROFILES, decode_time
from week2.lengths import distribution, STYLES

HERE = Path(__file__).parent


def sha(data):
    return hashlib.sha256(data).hexdigest()


def report(case):
    return case.split("_", 1)[1].rsplit("/", 1)[0]


def partition():
    training, _ = split_cases()
    groups = sorted(
        set(map(report, training)), key=lambda x: sha(("context" + x).encode())
    )
    if len(groups) != 43 or set(groups) & set(map(report, BANK)):
        raise ValueError("Report split changed")
    return {
        case: ("profile" if report(case) in groups[:26] else "calibration")
        for case in training
    }


def logistic(raw, truth):
    # Same regularized per-action recalibration as the earlier RouteFM pilot.
    import numpy as np
    from scipy.special import logit, expit

    z = logit(np.clip(raw, 1e-5, 1 - 1e-5))
    a, b = np.zeros(truth.shape[1]), np.ones(truth.shape[1])
    for _ in range(40):
        p = expit(a + b * z)
        v = p * (1 - p)
        aa = v.sum(0) + 0.5
        ab = (z * v).sum(0)
        bb = (z * z * v).sum(0) + 1
        ga = (p - truth).sum(0) + 0.5 * a
        gb = ((p - truth) * z).sum(0) + b - 1
        slope = np.maximum(
            0, b - np.clip((aa * gb - ab * ga) / (aa * bb - ab**2), -1, 1)
        )
        a -= np.clip((ga + ab * (slope - b)) / aa, -1, 1)
        b = slope
    return a, b


def proxy_cost(case, t, a, d):
    # Only historical profile rows use the operation label and service estimates.
    length = int(CASES[case, a.model][t]["input"])
    visible = sum(w * s[1] for w, s in zip((0.6, 0.3, 0.1), STYLES))
    budget = distribution(
        a.name if a.name in ("M/high", "L/on_short", "L/on_long") else a.level, d
    )
    n = visible + sum(budget) / len(budget) - 1
    return length / PROFILES[a.model]["prefill_tokens_per_second"] + n * decode_time(
        a.model, 1, length + n / 2
    )


def build(runs, archive):
    os.environ.update(HF_HUB_OFFLINE="1", TOKENIZERS_PARALLELISM="false")
    import numpy as np
    from scipy.special import logit, expit
    import torch

    torch.set_num_threads(4)
    source = runs / "routefm-w3"
    sys.path.insert(0, str(source / "assets/pkg"))
    from routefm.predict import load_router, predict_arrays
    from routefm.checkpoints import ARTIFACTS

    head = source / "assets/head/model.safetensors"
    if (
        sha(head.read_bytes()) != ARTIFACTS["bge"]["weights_sha256"]
        or sha(head.with_name("config.json").read_bytes())
        != ARTIFACTS["bge"]["config_sha256"]
    ):
        raise ValueError("RouteFM digest mismatch")
    router = load_router(head, expected_encoder="bge")
    with zipfile.ZipFile(archive) as z:
        raw = z.read("data/dev.json")
    manifest = json.loads((HERE.parent / "week2/benchmark/summary.json").read_text())
    if sha(raw) != manifest["dev_sha256"]:
        raise ValueError("ConvFinQA dev hash mismatch")
    data = {c["id"]: c for c in json.loads(raw)}
    groups = {**partition(), **dict.fromkeys(sorted(BANK), "test")}
    rows = {k: [] for k in ["profile", "calibration", "test"]}
    for k, part in groups.items():
        history = []
        steps = describe(data[k])
        if part == "test" and steps != BANK[k]:
            raise ValueError(k)
        for t, q in enumerate(data[k]["annotation"]["dialogue_break"]):
            text = "Question: " + q
            if history:
                text += "\nEarlier questions: " + " | ".join(history[::-1])
            rows[part].append((k, t, text, steps[t]))
            history.append(q)
    texts = sorted(
        {r[2] for group in rows.values() for r in group}, key=lambda x: (len(x), x)
    )
    vectors = np.load(source / "questions.npz", allow_pickle=False)
    if str(vectors["digest"]) != sha(json.dumps(texts).encode()) or vectors[
        "x"
    ].shape != (len(texts), 768):
        raise ValueError("Question text or BGE embeddings do not match")
    vec = dict(zip(texts, vectors["x"]))
    prof, cal, test = rows.values()
    if list(map(len, (prof, cal, test))) != [196, 135, 427]:
        raise ValueError("Unexpected split sizes")

    def labels(records):
        return np.array(
            [
                [a.success[s["difficulty"]] for a in HIGH_ACTIONS]
                for k, t, text, s in records
            ]
        )

    def features(records):
        return np.array([vec[r[2]] for r in records])

    costs = np.array(
        [
            [proxy_cost(k, t, a, s["difficulty"]) for a in HIGH_ACTIONS]
            for k, t, text, s in prof
        ]
    )
    names = [a.name for a in HIGH_ACTIONS]
    predicted = predict_arrays(
        router,
        np.repeat(features(prof)[None, :, :], len(names), axis=0),
        labels(prof).T,
        costs.T,
        features(cal + test),
        model_names=names,
        target_batch_size=96,
    )
    scores = np.asarray(predicted["predicted_score"])
    if scores.shape != (len(cal + test), 10) or not np.isfinite(scores).all():
        raise ValueError("RouteFM output shape")
    a, b = logistic(scores[: len(cal)], labels(cal))
    calibrated = expit(a + b * logit(np.clip(scores[len(cal) :], 1e-5, 1 - 1e-5)))
    by_signal = {
        key: np.bincount(
            [s["difficulty"] for *_, s in cal if s["signal"] == key], minlength=3
        ).tolist()
        for key in ("lookup", "math", "ratio")
    }
    jev_file = runs / "jev-w3/convfinqa/decisions.csv"
    with jev_file.open(encoding="utf-8-sig") as f:
        decisions = list(csv.DictReader(f))
    jev = {(r["case"], int(r["turn"]) - 1): r for r in decisions}
    if len(decisions) != len(jev) or set(jev) != {(k, t) for k, t, *_ in test}:
        raise ValueError("Jev keys mismatch")
    output = {}
    for (k, t, text, _), p in zip(test, calibrated):
        r = jev[k, t]
        if (
            r["question"] != data[k]["annotation"]["dialogue_break"][t]
            or r["version"] != "jev-1.14.0"
        ):
            raise ValueError(k)
        weights = [float(r["diff_" + s]) for s in ["lookup", "single", "multi"]]
        if min(weights) < 0 or abs(sum(weights) - 1) > 0.021:
            raise ValueError(weights)
        output.setdefault(k, []).append([weights, p.round(8).tolist()])
    metadata = dict(
        actions=names,
        quality=[a.success for a in HIGH_ACTIONS],
        calibration_counts=by_signal,
        split={
            name: [
                len({report(k) for k, *_ in group}),
                len({k for k, *_ in group}),
                len(group),
            ]
            for name, group in rows.items()
        },
        latency_ms=dict(
            jev=round(median(float(r["wall_ms"]) for r in decisions), 3),
            routefm=round(
                median(json.loads((source / "latency_ms.json").read_text())), 3
            ),
        ),
        sha256=dict(
            dev=sha(raw),
            jev=sha(jev_file.read_bytes()),
            embeddings=sha((source / "questions.npz").read_bytes()),
            routefm=ARTIFACTS["bge"]["weights_sha256"],
        ),
    )
    print(metadata)
    (HERE / "fixtures").mkdir(exist_ok=True)
    (HERE / "fixtures/router.json").write_text(
        json.dumps(
            dict(**metadata, cases=output), separators=(",", ":"), allow_nan=False
        )
        + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--runs", type=Path, required=True)
    p.add_argument("--archive", type=Path, required=True)
    args = p.parse_args()
    build(args.runs, args.archive)

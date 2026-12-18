"""Apply the frozen ConvFinQA reference and RouteFM-BGE to new English questions."""

import argparse, json, os, sys, zipfile, time
from pathlib import Path
from week3.prepare import (
    partition,
    describe,
    proxy_cost,
    logistic,
    sha,
    HERE,
    BANK,
    HIGH_ACTIONS,
)
from .decisions import public
from .common import OUT


def score(raw, runs):
    archive = raw / "conv.zip"
    inputs = public(raw)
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
    from routefm.api import _BGETextEncoder

    directory = source / "assets/bge"
    if (
        sha((directory / "model.safetensors").read_bytes())
        != "c7c1988aae201f80cf91a5dbbd5866409503b89dcaba877ca6dba7dd0a5167d7"
    ):
        raise ValueError("BGE checksum mismatch")
    encoder = _BGETextEncoder(str(directory), None, "cpu", 24, 512)
    texts = [
        "Question: " + r["prompt"].rsplit("Question: ", 1)[1].removesuffix("\nAnswer:")
        for r in inputs
    ]
    start = time.monotonic()
    targets = encoder(texts)
    predicted = predict_arrays(
        router,
        np.repeat(features(prof)[None, :, :], len(names), axis=0),
        labels(prof).T,
        costs.T,
        np.concatenate((features(cal), targets)),
        model_names=names,
        target_batch_size=96,
    )
    scores = np.asarray(predicted["predicted_score"])
    if scores.shape != (len(cal) + 600, 10) or not np.isfinite(scores).all():
        raise ValueError("Invalid scores")
    a, b = logistic(scores[: len(cal)], labels(cal))
    fixed = expit(a + b * logit(np.clip(scores[len(cal) :], 1e-5, 1 - 1e-5)))
    result = {r["id"]: v.round(8).tolist() for r, v in zip(inputs, fixed)}
    print(
        "questions",
        len(result),
        "batch elapsed",
        round(time.monotonic() - start, 3),
        flush=True,
    )
    (OUT / "local.json").write_text(
        json.dumps(
            dict(actions=names, score=result), separators=(",", ":"), allow_nan=False
        )
        + "\n"
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("raw", type=Path)
    p.add_argument("runs", type=Path)
    x = p.parse_args()
    score(x.raw, x.runs)

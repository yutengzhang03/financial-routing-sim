"""Inference only. Fetch public checkpoints separately, never train on evaluation labels."""

import json, time, hashlib, os, sys, statistics, zipfile
from pathlib import Path
from collections import Counter
from week2.switch.policy import BANK

ROOT = Path(__file__).parent
DATA = Path(os.environ.get("CF_ARCHIVE", "data.zip"))


def records():
    with zipfile.ZipFile(DATA) as src:
        raw = src.read("data/dev.json")
    assert (
        hashlib.sha256(raw).hexdigest()
        == "9665dd60f106e5cd41d37537edac97bbd26eb7629ad63ca2390b19d4619ba51b"
    )
    for ex in json.loads(raw):
        k = ex["id"]
        if k not in BANK:
            continue
        questions = ex["annotation"]["dialogue_break"]
        for i, q in enumerate(questions):
            yield k, i, q, questions[:i]


def s1(path):
    from tokenizers import Tokenizer
    import numpy as np
    import onnxruntime as ort

    tok = Tokenizer.from_file(str(path / "tokenizer/tokenizer.json"))
    tok.enable_truncation(512, strategy="only_second")
    opt = ort.SessionOptions()
    opt.intra_op_num_threads = 4
    opt.inter_op_num_threads = 1
    engine = ort.InferenceSession(
        str(path / "model.gq.onnx"), opt, providers=["CPUExecutionProvider"]
    )
    scale = json.load(open(path / "meta.json"))["temperatures"]["difficulty"]

    def predict(q, hist):
        enc = tok.encode((" | ".join(hist) or "(new conversation)")[-600:], q)
        ids = np.asarray([enc.ids], dtype=np.int64)
        y = (
            engine.run(None, {"input_ids": ids, "attention_mask": np.ones_like(ids)})[
                1
            ][0]
            / scale
        )
        prob = np.exp(y - y.max())
        prob = prob / prob.sum()
        return dict(difficulty5=prob.tolist(), score=float(prob @ np.arange(1, 6)))

    return predict


def laya(path):
    import laya, torch

    torch.set_num_threads(1)
    agent = laya.load(str(path.resolve()), device=os.getenv("DEVICE", "cpu"))
    qs = json.loads((ROOT / "questions.json").read_text())
    order = list(qs["route"]["criteria"].items())
    index = -1

    def predict(q, hist):
        nonlocal index
        j = index % len(order)
        index += 1
        qs["route"]["criteria"] = dict(order[j:] + order[:j])
        r = agent.predict({"current_question": q, "prior_questions": hist}, qs)
        v = r["answers"]["difficulty"]
        a = r["answers"]["route"]
        return dict(
            action=a["choice"],
            choice=v["choice"],
            prob=[v["probabilities"][t] for t in ("lookup", "single", "multi")],
        )

    return predict


def main(which, path):
    fn = {"s1": s1, "laya": laya}[which](Path(path))
    fn("What is the reported revenue?", [])
    out = []
    batch = list(records())
    if which == "laya":
        by_key = {(x[0], x[1]): x for x in batch}
        batch = [
            by_key[r["case"], r["turn"]]
            for r in json.loads((ROOT / "results" / "decider12.json").read_text())
        ]
    for k, i, q, h in batch:
        start = time.perf_counter()
        ans = fn(q, h)
        ans.update(case=k, turn=i, ms=(time.perf_counter() - start) * 1000)
        out.append(ans)
        if len(out) in (1, 2, 5, 10) or len(out) % 25 == 0:
            print(len(out), ans, flush=True)
    assert len(out) == 427
    print(which, len(out), statistics.median(r["ms"] for r in out))
    (ROOT / "results" / (which + ".json")).write_text(
        json.dumps(out, separators=(",", ":"))
    )


if __name__ == "__main__":
    main(*sys.argv[1:])

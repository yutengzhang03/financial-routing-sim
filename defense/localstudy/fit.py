"""Train local question routers. No calls to hosted inference; disjoint reports and inputs."""

import json, hashlib, os, sys, time, zipfile, re
from pathlib import Path
import numpy as np
from week2.switch.prepare import describe
from week2.switch.policy import BANK
from week3.prepare import report

ROOT = Path(__file__).parent
OUT = ROOT / "results"
DATA = Path(os.environ.get("CF_ARCHIVE", "data.zip"))
ASSETS = Path(os.environ.get("BGE_ROOT", "BAAI/bge-base-en-v1.5"))
sha = lambda x: hashlib.sha256(x).hexdigest()


def rows():
    def convert(raw):
        for r in raw:
            k = r["id"]
            prior = []
            for i, (q, d) in enumerate(
                zip(r["annotation"]["dialogue_break"], describe(r), strict=True)
            ):
                text = (
                    "Q: "
                    + q
                    + (" [SEP] Previous: " + " | ".join(prior[::-1]) if prior else "")
                )
                yield (k, i, text, d["difficulty"])
                prior.append(q)

    with zipfile.ZipFile(DATA) as f:
        x, y = f.read("data/train.json"), f.read("data/dev.json")
    assert (
        sha(x) == "c100932b73f3237f0474cbb6baa04e1662050cba948791f2e3a5d496b78e0b50"
        and sha(y) == "9665dd60f106e5cd41d37537edac97bbd26eb7629ad63ca2390b19d4619ba51b"
    )
    dev = {r["id"]: r for r in json.loads(y)}
    test = list(convert([dev[k] for k in sorted(BANK)]))
    assert len(test) == 427 and all(
        d == BANK[k][t]["difficulty"] for k, t, q, d in test
    )
    seen = set(map(report, BANK))
    pool = [r for r in json.loads(x) if report(r["id"]) not in seen]
    val_reports = {
        report(r["id"])
        for r in pool
        if int(sha(report(r["id"]).encode())[:8], 16) % 5 == 0
    }
    norm = lambda z: re.sub(r"\W+", "", z[2].lower())
    banned = set(map(norm, test))
    val = [
        r
        for r in convert(pool)
        if report(r[0]) in val_reports and norm(r) not in banned
    ]
    banned.update(map(norm, val))
    train = [
        r
        for r in convert(pool)
        if report(r[0]) not in val_reports and norm(r) not in banned
    ]
    for a, b in [(train, val), (val, test), (train, test)]:
        assert not {report(r[0]) for r in a} & {report(r[0]) for r in b}
        assert not set(map(norm, a)) & set(map(norm, b))
    return train, val, test


def dense(name, texts, nt):
    import torch
    from transformers import AutoTokenizer, AutoModel

    torch.set_num_threads(4)
    src = (
        str(ASSETS)
        if name == "bge"
        else "sentence-transformers/distilbert-base-nli-stsb-mean-tokens"
    )
    tok = AutoTokenizer.from_pretrained(src, local_files_only=True)
    model = AutoModel.from_pretrained(
        src, local_files_only=True, use_safetensors=True
    ).eval()

    @torch.inference_mode()
    def emb(xx):
        batch = tok(
            xx, truncation=True, max_length=192, padding=True, return_tensors="pt"
        )
        h = model(**batch).last_hidden_state
        if name == "bge":
            e = h[:, 0]
        else:
            mask = batch["attention_mask"].unsqueeze(-1)
            e = (h * mask).sum(1) / mask.sum(1)
        return torch.nn.functional.normalize(e, dim=1).numpy()

    keys = sorted(set(texts), key=lambda x: (len(x), x))
    v = {}
    for i in range(0, len(keys), 32):
        if i % 640 == 0:
            print(name, i, len(keys), flush=True)
        batch = keys[i : i + 32]
        v.update(zip(batch, emb(batch)))
    xt = np.stack([v[t] for t in texts])
    ms = []
    for q in texts[-nt:]:
        start = time.perf_counter()
        emb([q])
        ms.append(1000 * (time.perf_counter() - start))
    np.savez(name + ".npz", x=xt, ms=ms, tag=sha(json.dumps(texts).encode()))
    print(name, "done", np.median(ms), flush=True)


if __name__ == "__main__":
    a, b, c = rows()
    print(
        "cases/turns",
        [(len(set(x[0] for x in r)), len(r)) for r in (a, b, c)],
        flush=True,
    )
    dense(sys.argv[1], [x[2] for x in a + b + c], len(c))

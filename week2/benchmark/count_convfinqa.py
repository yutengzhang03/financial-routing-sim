"""Count published ConvFinQA dev turns with local tokenizer assets only."""
import argparse
import base64
import csv
import hashlib
import json
import math
import re
import statistics
from importlib.metadata import version
from pathlib import Path
from zipfile import ZipFile

import tiktoken
from transformers import AutoTokenizer

DATA_REV = "cf3eed2d5984960bf06bb8145bcea5e80b0222a6"
REVISIONS = {
    "H": ("deepseek-ai/DeepSeek-V4-Flash", "60d8d70770c6776ff598c94bb586a859a38244f1"),
    "M": ("Qwen/Qwen4-35B-A3B-FP8", "96ea0a8503cae69ab63ba4710bce595e50d2998e"),
    "L": ("Qwen/Qwen3.5-4B", "851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a"),
}
DEV_HASH = "9665dd60f106e5cd41d37537edac97bbd26eb7629ad63ca2390b19d4619ba51b"


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def token_encoder(tier, path):
    if tier == "M":
        # Same ordinary-text BPE as the official Qwen4Tokenizer, without loading custom Python.
        config = json.loads((path / "tokenizer_config.json").read_bytes())
        ranks = {}
        for line in (path / "tiktoken.model").read_bytes().splitlines():
            word, rank = line.split()
            ranks[base64.b64decode(word)] = int(rank)
        enc = tiktoken.Encoding(name="qwen4-ordinary", pat_str=config["pretokenize_regex"],
                                mergeable_ranks=ranks, special_tokens={})
        return enc.encode_ordinary
    tok = AutoTokenizer.from_pretrained(path, local_files_only=True, trust_remote_code=False)
    return lambda text: tok.encode(text, add_special_tokens=False)


def encoder(tier, path):
    encode = token_encoder(tier, path)
    return lambda text: len(encode(text))


def turns(case):
    table = "\n".join(" | ".join(row) for row in case["table"])
    document = "\n".join([*case["pre_text"], table, *case["post_text"]])
    history = []
    ann = case["annotation"]
    for index, (question, answer) in enumerate(zip(ann["dialogue_break"], ann["exe_ans_list"], strict=True), 1):
        # Original numbers use JSON's decimal representation, including trailing .0.
        reference = answer if isinstance(answer, str) else json.dumps(answer, allow_nan=False)
        current = f"Question: {question}\nAnswer:"
        prompt = "\n\n".join([document, *history, current])
        yield index, question, prompt, reference
        history.append(current + " " + reference)


def stats(values):
    ordered = sorted(values)
    return dict(mean=round(statistics.mean(values), 2), p50=statistics.median(ordered),
                p95=ordered[math.ceil(len(ordered)*.95)-1], minimum=ordered[0], maximum=ordered[-1])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("archive", "large", "middle", "small", "out"):
        parser.add_argument("--"+arg, type=Path, required=True)
    args = parser.parse_args()
    with ZipFile(args.archive) as archive:
        source = archive.read("data/dev.json")
    if sha(source) != DEV_HASH:
        raise ValueError("Unexpected dev.json revision")
    cases = json.loads(source)
    rows = []
    summary = {"revision": DATA_REV, "dev_sha256": DEV_HASH, "dialogues": len(cases),
               "versions": {p: version(p) for p in ("transformers","tokenizers","tiktoken")}, "models": {}}
    for tier, folder in zip(REVISIONS, (args.large, args.middle, args.small)):
        count = encoder(tier, folder)
        measured = []
        for case in cases:
            for turn, question, prompt, reference in turns(case):
                measured.append(dict(task_id=case["id"], turn=turn, model=tier,
                                     role=("review" if re.search(r"\b(change|difference|percent(?:age)?|ratio|average|total)\b", question, re.I) else "light"),
                                     question=count(question), input=count(prompt), reference=count(reference)))
        rows.extend(measured)
        files = ("tiktoken.model", "tokenizer_config.json") if tier == "M" else ("tokenizer.json", "tokenizer_config.json")
        summary["models"][tier] = dict(model=REVISIONS[tier][0],revision=REVISIONS[tier][1],
                                       assets={f:sha((folder/f).read_bytes()) for f in files},
                                       turns=len(measured), **{k:stats([r[k] for r in measured])
                                                               for k in ("input","reference","question")})
    args.out.mkdir(exist_ok=True, parents=True)
    with (args.out/"turn_lengths.csv").open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=rows[0],lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    (args.out/"summary.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False)+"\n")


if __name__ == "__main__":
    main()

"""Build a metadata-only manifest from public archives and frozen tokenizer assets."""

import argparse
import ast
import json
import re
import zipfile
import week2
from collections import defaultdict, Counter
from pathlib import Path
from week2.switch.policy import BANK
from week3.prepare import partition
from week2.switch.prepare import signal
from .common import OUT, digest, dump

W2 = Path(week2.__file__).parent / "benchmark"
# Reviewed the 126 TAT-DQA test issuer slugs against the FinQA ticker universe.
SHARED = {
    "adobe-systems-inc",
    "american-tower-corporation",
    "conagra-brands-inc",
    "jack-henry-associates-inc",
    "netapp-inc",
}


def clean(s):
    return re.sub("[^a-z0-9]", "", s.lower())


def company(s):
    key = s.split("/")[0].split("_", 1)[-1]
    return "UA" if key == "UAA" else key


def arithmetic(raw):
    # Parse only, never evaluate annotations. Distinguish unary signs from binary subtraction.
    expr = (
        re.sub(r"[,\s$%]", "", raw)
        .replace("−", "-")
        .replace("×", "*")
        .replace("÷", "/")
    )
    try:
        tree = ast.parse(expr, mode="eval")
    except (SyntaxError, ValueError):
        return None
    nodes = list(ast.walk(tree))
    if not all(
        isinstance(
            x,
            (
                ast.Expression,
                ast.Constant,
                ast.UnaryOp,
                ast.USub,
                ast.UAdd,
                ast.BinOp,
                ast.Add,
                ast.Sub,
                ast.Mult,
                ast.Div,
            ),
        )
        for x in nodes
    ):
        return None
    n = sum(isinstance(x, ast.BinOp) for x in nodes)
    return n or None


def doc(r):
    return "\n".join(
        [*r["pre_text"], *(" | ".join(row) for row in r["table"]), *r["post_text"]]
    )


def item(
    ds,
    split,
    uid,
    firm,
    report,
    table,
    question,
    context,
    answer,
    prog,
    ops,
    kind,
    source,
    history="",
):
    prompt = context + "\n\n" + history + "Question: " + question + "\nAnswer:"
    return dict(
        dataset=ds,
        split=split,
        id=uid,
        issuer=firm,
        report=report,
        table_hash=digest(clean(" ".join(" ".join(row) for row in table))),
        question_hash=digest(clean(question)),
        prompt_hash=digest(prompt),
        category=kind,
        source=source,
        operations=ops,
        difficulty=min(ops, 2),
        signal=signal(question),
        prompt=prompt,
        answer=answer,
        derivation=prog,
    )


def sample(rows, n, blocked, *, cap=999):
    # Deterministic proportional selection, preferring underrepresented strata.
    groups = defaultdict(list)
    for r in rows:
        if r["question_hash"] not in blocked:
            groups[r["category"], r["difficulty"], r["source"]].append(r)
    for g in groups.values():
        g.sort(key=lambda r: digest("cross-v1/" + r["id"]))
    pop = {k: len(g) for k, g in groups.items()}
    taken = Counter()
    tables = Counter()
    result = []
    while len(result) < n:
        if not groups:
            raise ValueError("Not enough eligible rows")
        k = min(groups, key=lambda k: ((taken[k] + 0.5) / pop[k], k))
        g = groups[k]
        r = g.pop()
        if not g:
            del groups[k]
        if r["question_hash"] in blocked or tables[r["table_hash"]] >= cap:
            continue
        result.append(r)
        taken[k] += 1
        tables[r["table_hash"]] += 1
        blocked.add(r["question_hash"])
    return sorted(result, key=lambda r: r["id"])


def build(raw):
    def load(f):
        return json.loads((raw / f).read_bytes())

    with zipfile.ZipFile(raw / "conv.zip") as z:
        dev = z.read("data/dev.json")
    if digest(dev) != json.loads((W2 / "summary.json").read_text())["dev_sha256"]:
        raise ValueError("archive")
    conv = json.loads(dev)
    blocked = {company(x) for x in set(BANK) | set(partition())}
    dev_companies = {company(x["id"]) for x in conv}
    tables = set()
    questions = set()
    result = []
    for x in conv:
        tables.add(digest(clean(" ".join(" ".join(row) for row in x["table"]))))
        a = x["annotation"]
        hist = ""
        for j, q in enumerate(a["dialogue_break"]):
            questions.add(digest(clean(q)))
            if x["id"] not in BANK:
                continue
            ref = a["exe_ans_list"][j]
            if not isinstance(ref, str):
                ref = json.dumps(ref, allow_nan=False)
            steps = a["turn_program"][j]
            ops = steps.count("(")
            result.append(
                item(
                    "ConvFinQA",
                    "dev",
                    x["id"] + "@" + str(j + 1),
                    company(x["id"]),
                    x["id"].rsplit("/", 1)[0].split("_", 1)[1],
                    x["table"],
                    q,
                    doc(x),
                    ref,
                    steps,
                    ops,
                    ("lookup", "single", "multi")[min(2, ops)],
                    "report",
                    hist,
                )
            )
            hist += "Question: " + q + "\nAnswer: " + ref + "\n\n"
    if len(result) != 427:
        raise ValueError("conv")
    counts = {"conv_blocked_issuers": len(blocked)}

    def fin(file, split):
        pool = []
        for x in load(file):
            firm = company(x["id"])
            if firm in blocked:
                continue
            a = x["qa"]
            prog = a["program"]
            ops = len(re.findall(r"\b[a-z_]+\(", prog))
            source = "+".join(sorted({s.split("_")[0] for s in a["gold_inds"]}))
            ref = str(a["answer"]).strip() or str(a["exe_ans"])
            r = item(
                "FinQA",
                split,
                x["id"],
                firm,
                x["id"].rsplit("/", 1)[0],
                x["table"],
                a["question"],
                doc(x),
                ref,
                prog,
                ops,
                "table_op" if "table_" in prog else "arithmetic",
                source,
            )
            if r["table_hash"] not in tables and r["question_hash"] not in questions:
                pool.append(r)
        counts[split + "_fin_pool"] = len(pool)
        return pool

    finpool = fin("fin.json", "test") + fin("findev.json", "dev")
    feval = sample(finpool, 300, questions)
    counts["fin_eval_also_outside_full_conv_dev_issuers"] = sum(
        r["issuer"] not in dev_companies for r in feval
    )
    blocked.update(r["issuer"] for r in feval)
    tables.update(r["table_hash"] for r in feval)
    fcal = sample(fin("fintrain.json", "train"), 60, questions)
    tables.update(r["table_hash"] for r in fcal)
    mapping = {
        q["uid"]: (x["doc"]["source"], q["question"])
        for x in load("dqatest_gold.json")
        for q in x["questions"]
    }
    tat = []
    bad = 0
    for x in load("tat.json"):
        table = x["table"]["table"]
        context = "\n".join(
            [" | ".join(row) for row in table] + [v["text"] for v in x["paragraphs"]]
        )
        for q in x["questions"]:
            report, question = mapping[q["uid"]]
            if question != q["question"]:
                raise ValueError("TAT UID mismatch")
            firm = report.rsplit("_", 1)[0].lower()
            if firm in SHARED:
                continue
            kind = q["answer_type"]
            prog = q["derivation"]
            ops = (
                arithmetic(prog)
                if kind == "arithmetic"
                else int(kind == "count" or q["req_comparison"])
            )
            if ops is None:
                bad += 1
                continue
            ans = q["answer"]
            ref = ", ".join(map(str, ans)) if isinstance(ans, list) else str(ans)
            if q["scale"]:
                ref += " " + q["scale"]
            r = item(
                "TAT-QA",
                "test_gold",
                q["uid"],
                firm,
                report,
                table,
                question,
                context,
                ref,
                prog,
                ops,
                kind,
                q["answer_from"],
            )
            if r["question_hash"] not in questions and r["table_hash"] not in tables:
                tat.append(r)
    counts.update(tat_pool=len(tat), tat_parse_excluded=bad)
    firms = sorted({r["issuer"] for r in tat}, key=lambda x: digest("reserve/" + x))
    reserve = set(firms[: len(firms) // 5])
    teval = sample(
        [r for r in tat if r["issuer"] not in reserve], 300, questions, cap=2
    )
    tables.update(r["table_hash"] for r in teval)
    tcal = sample(
        [r for r in tat if r["issuer"] in reserve and r["table_hash"] not in tables],
        60,
        questions,
        cap=2,
    )
    for group, part in [
        (result, "eval"),
        (feval, "eval"),
        (teval, "eval"),
        (fcal, "reserve"),
        (tcal, "reserve"),
    ]:
        for r in group:
            r["part"] = part
    return result + feval + teval + fcal + tcal, counts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("raw", type=Path)
    parser.add_argument("assets", type=Path)
    args = parser.parse_args()
    from week2.benchmark.count_convfinqa import encoder
    from week2.baseline.day3 import CASES

    for file, meta in json.loads(
        (Path(__file__).parent / "sources.json").read_text()
    ).items():
        if digest((args.raw / file).read_bytes()) != meta["sha256"]:
            raise ValueError(file)
    rows, counts = build(args.raw)
    print(counts, flush=True)
    for model, meta in json.loads((W2 / "summary.json").read_text())["models"].items():
        folder = args.assets / model
        for f, h in meta["assets"].items():
            if digest((folder / f).read_bytes()) != h:
                raise ValueError(f)
        enc = encoder(model, folder)
        for r in rows:
            for k in ("prompt", "answer", "derivation"):
                r[model + "_" + k] = enc(r[k])
            if r["dataset"] == "ConvFinQA":
                case, j = r["id"].rsplit("@", 1)
                ref = CASES[case, model][int(j) - 1]
                assert (
                    int(ref["input"]) == r[model + "_prompt"]
                    and int(ref["reference"]) == r[model + "_answer"]
                )
        print(model, max(r[model + "_prompt"] for r in rows), flush=True)
    for r in rows:
        for k in ("prompt", "answer", "derivation"):
            del r[k]
    dump("items.csv", rows)
    (OUT / "audit.json").write_text(json.dumps(counts, indent=2) + "\n")


if __name__ == "__main__":
    main()

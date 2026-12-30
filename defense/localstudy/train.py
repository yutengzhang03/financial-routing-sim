"""Fit and time six classifiers, archive historical RouteFM and OpenRouter outputs."""

from .fit import rows, OUT, sha
from week2.predict.solver import HIGH_ACTIONS as ACT
from week3.router import forecast as archive
import json, sys, time, hashlib
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.naive_bayes import ComplementNB
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC
from sklearn.metrics import log_loss, f1_score, accuracy_score
from scipy.special import softmax
from scipy.optimize import minimize_scalar
from sklearn.pipeline import make_pipeline
from defense.e3 import timings
from week3.router import latency
import joblib


def logits(m, x):
    if hasattr(m, "decision_function"):
        return m.decision_function(x)
    return np.log(m.predict_proba(x).clip(1e-7))


def fit(keys):
    train, val, test = rows()
    ts = [r[2] for r in train + val + test]
    ys = [np.array([q[3] for q in subset]) for subset in (train, val, test)]
    n, nv, nt = map(len, (train, val, test))
    words = dict(ngram_range=(1, 2), min_df=2, sublinear_tf=True)
    lr = lambda: LogisticRegression(C=12, max_iter=600, random_state=41)
    models = {
        "word": make_pipeline(TfidfVectorizer(**words), lr()),
        "nb": make_pipeline(TfidfVectorizer(**words), ComplementNB(alpha=0.2)),
        "char": make_pipeline(
            TfidfVectorizer(
                analyzer="char_wb", ngram_range=(3, 5), min_df=4, sublinear_tf=True
            ),
            LinearSVC(C=1, random_state=41),
        ),
        "forest": make_pipeline(
            TfidfVectorizer(**words, max_features=4200),
            ExtraTreesClassifier(
                n_estimators=100,
                max_depth=44,
                min_samples_leaf=2,
                random_state=41,
                n_jobs=1,
            ),
        ),
        "distil": lr(),
        "bge": lr(),
    }
    for name in keys:
        costs = np.zeros(nt)
        met = {}
        if name in models:
            m = models[name]
            xx = ts
            if name in ["distil", "bge"]:
                f = np.load(name + ".npz", allow_pickle=False)
                assert str(f["tag"]) == sha(json.dumps(ts).encode())
                xx = f["x"]
                costs = f["ms"]
            m.fit(xx[:n], ys[0])
            v = logits(m, xx[n : n + nv])
            tau = minimize_scalar(
                lambda t: log_loss(ys[1], softmax(v / t, axis=1)),
                bounds=(0.2, 5),
                method="bounded",
            ).x
            met.update(tau=tau, val_f1=f1_score(ys[1], v.argmax(1), average="macro"))
            folder = OUT.parent / "weights"
            folder.mkdir(exist_ok=True)
            path = folder / (name + ".joblib")
            joblib.dump((m, tau), path, compress=3)
            checks = folder / "checksums.json"
            digests = json.loads(checks.read_text()) if checks.exists() else {}
            digests[name] = hashlib.sha256(path.read_bytes()).hexdigest()
            checks.write_text(json.dumps(digests, indent=2) + "\n")
            pp = []
            logits(m, xx[-1:])
            for j in range(nt):
                a = time.perf_counter_ns()
                p = softmax(logits(m, xx[n + nv + j : n + nv + j + 1]) / tau, axis=1)[0]
                costs[j] += (time.perf_counter_ns() - a) / 1e6
                pp.append(p.tolist())
            forecast = list(zip(pp, [None] * nt))
        else:
            forecast = [archive(name, k, i, BANK[k][i]["signal"]) for k, i, *_ in test]
            costs = np.array(
                [
                    (
                        float(timings()[k, i][name])
                        if name == "decider12"
                        else latency(name, True)
                    )
                    for k, i, *_ in test
                ]
            )
        if name != "routefm":
            pred = np.argmax([p for p, _ in forecast], axis=1)
            met.update(
                f1=f1_score(ys[2], pred, average="macro"),
                class_acc=accuracy_score(ys[2], pred),
            )
        qs = np.array([a.success for a in ACT])
        yhat = np.array(
            [s if s is not None else np.array(p) @ qs.T for p, s in forecast]
        )
        met.update(
            mae=np.abs(yhat - qs.T[ys[2]]).mean(),
            p50=float(np.median(costs)),
            p95=float(np.quantile(costs, 0.95)),
            ms=float(costs.mean()),
        )
        if name == "routefm":
            met.pop("p95")
        rec = [
            [k, i, p, s, float(ms)]
            for (k, i, *_), (p, s), ms in zip(test, forecast, costs, strict=True)
        ]
        print(name, met, flush=True)
        (OUT / (name + ".json")).write_text(
            json.dumps(dict(name=name, metrics=met, turns=rec), separators=(",", ":"))
        )


if __name__ == "__main__":
    fit(
        sys.argv[1:]
        or ["nb", "word", "char", "forest", "distil", "bge", "routefm", "decider12"]
    )

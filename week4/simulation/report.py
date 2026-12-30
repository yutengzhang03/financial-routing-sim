"""Trace archive: independent task batches, and a small summary for the UI."""

from collections import defaultdict
from hashlib import sha256
from statistics import fmean
from zipfile import ZipFile, ZIP_DEFLATED
import json, sys, time

from week2.switch.policy import steps_for
from week1.engine import percentile
from .engine import execute, environment
from .config import (
    MODELS,
    NAMES,
    capacity,
    validate,
    check,
    groups as device_groups,
    replica_map,
)


def encode(x):
    return json.dumps(
        x, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode()


def mean(seq):
    return fmean(seq) if seq else 0.0


def step_detail(x, steps, mapping, w):
    def ms(x):
        return round(x * 1000, 3)

    start = x.arrival - x.routing_s - x.transfer
    wall = x.end - start
    return dict(
        at=round(start - w, 5),
        turn=x.turn + 1,
        action=NAMES[x.action_id],
        replica=x.replica,
        group=mapping[x.model][x.replica],
        retry=x.retry,
        switch=x.switch,
        correct=bool(x.correct),
        inherited=bool(x.inherited),
        prompt=x.prompt,
        cache=x.cached,
        visible=x.visible,
        thinking=x.thinking,
        transfer=ms(x.transfer),
        router=ms(x.routing_s),
        wait=ms(x.start - x.arrival),
        first=ms(x.first - start),
        prefill=ms(x.first - x.start),
        decode=ms(x.end - x.first),
        elapsed=ms(wall),
        level=steps[x.turn]["difficulty"],
        question=steps[x.turn].get("question"),
        decision=x.decision,
    )


def series_rows(samples, summary, counts, alphas, clock, w, offset=0):
    totals = {m: [0, 0] for m in MODELS}
    completed = [[] for _ in samples]
    for r in summary:
        if r[3] is None:
            continue
        s = int(r[3] // 1) - offset
        if 0 <= s < len(samples):
            completed[s].append(r[4])
    series = []
    for i, s in enumerate(samples):
        point = dict(
            t=i + 1 + offset,
            arrivals=counts[i],
            completed=len(completed[i]),
            alpha=mean(alphas[i]) if alphas[i] else None,
            latency=mean(completed[i]) if completed[i] else None,
        )
        for m, a in s.items():
            for k in [0, 1]:
                totals[m][k] += a[k]
            inp, out, decode, ticks = clock.sec[m][i + w]
            point[m] = dict(
                active=totals[m][0],
                queue=totals[m][1],
                incoming=a[2],
                hit=a[3],
                prompt=a[4],
                switch=a[5],
                retry=a[6],
                prefill=inp,
                output=out,
                batch=round(decode / ticks, 3) if ticks else 0,
            )
        series.append(point)
    return series


def collect(c, cfg, tasks, clock, archive):
    w = c["warmup"]
    end = cfg.horizon
    groups = defaultdict(list)
    for call in clock.released:
        groups[call.task].append(call)
    events = []
    summary = []
    samples = [{m: [0, 0, 0, 0, 0, 0, 0] for m in MODELS} for _ in range(end - w)]
    alphas = [[] for _ in samples]
    counts = [0] * len(samples)
    traces = {}
    cohort = []
    mapping = replica_map(c)
    for i, t in enumerate(tasks):
        calls = groups[t.id]
        last = calls[-1]
        idx = int(t.arrival) - w
        if idx >= 0:
            counts[idx] += 1

        steps = steps_for(t)
        wait = service = 0
        path = []
        history = []
        for j, x in enumerate(calls):
            start = x.arrival - x.routing_s - x.transfer
            wall = x.end - start
            service += wall
            wait += x.start - x.arrival
            path.append(x.model)
            dec = x.decision
            history.append(step_detail(x, steps, mapping, w))
            if x.arrival < end and x.end >= w:
                events.append(
                    [
                        i,
                        MODELS.index(x.model),
                        x.replica,
                        round(x.arrival - w, 4),
                        round(x.start - w, 4),
                        round(x.end - w, 4),
                        x.action_id,
                        int(x.retry),
                        int(x.switch),
                        j,
                    ]
                )
            when = int(x.arrival) - w
            k = x.model
            if 0 <= when < len(samples):
                s = samples[when][k]
                s[2] += 1
                s[3] += x.cached
                s[4] += x.prompt
                s[5] += int(x.switch)
                s[6] += int(x.retry)
            if dec and w <= start < end:
                alphas[int(start) - w].append(dec["alpha"])
            # Difference arrays reconstruct active and waiting counts at s+1-epsilon.
            for slot, lo, hi in [(0, x.start, x.end), (1, x.arrival, x.start)]:
                lo = max(int(lo) - w, 0)
                hi = max(int(hi) - w, 0)
                if lo < len(samples):
                    samples[lo][k][slot] += 1
                if hi < len(samples):
                    samples[hi][k][slot] -= 1
        if idx >= 0:
            cohort.append((service, wait, bool(last.correct), calls))
        title = getattr(t, "topic", None) or t.case.split("_", 1)[-1].split("/page")[0]
        summary.append(
            [
                i,
                title,
                round(t.arrival - w, 4),
                round(last.end - w, 4),
                round(service, 4),
                round(wait, 4),
                int(last.correct),
                len(steps),
                "".join(path),
                sum(x.retry for x in calls),
                sum(x.switch for x in calls),
                sum(x.output for x in calls),
                sum(x.cached for x in calls),
            ]
        )
        traces[i] = dict(id=i, case=t.case, steps=history)
        if i % 32 == 31 or i == len(tasks) - 1:
            archive.writestr("traces/" + str(i // 32), encode(traces))
            traces = {}
    check(cohort, "窗口内没有新任务，请延长仿真或增大流量")
    series = series_rows(samples, summary, counts, alphas, clock, w)
    jobs = [a[0] for a in cohort]
    accepted = [r for a in cohort for r in a[3]]
    first = [r for r in accepted if not r.retry]
    kpi = dict(
        n=len(jobs),
        accuracy=mean([a[2] for a in cohort]),
        time=mean(jobs),
        p95=percentile(jobs, 0.95),
        wait=mean([a[1] for a in cohort]),
        calls=len(accepted),
        retries=len(accepted) - len(first),
        switches=sum(r.switch for r in accepted),
        tokens=sum(r.output for r in accepted),
        cache=sum(r.cached for r in accepted) / max(1, sum(r.prompt for r in accepted)),
        throughput=sum(s["completed"] for s in series) / len(series),
        speed=sum(s[m]["output"] for s in series for m in MODELS) / len(series),
        late=sum(a[3][-1].end > end for a in cohort),
        fallback=sum(r.decision["fallback"] for r in first),
        ttft=mean([r.first - r.arrival + r.routing_s + r.transfer for r in accepted]),
        alpha=mean([r.decision["alpha"] for r in first]),
    )
    for m in MODELS:
        kpi[m] = sum(r.model == m for r in first) / len(first)
    digest = sha256(
        encode([(t.case, t.arrival, getattr(t, "turns", None)) for t in tasks])
    ).hexdigest()
    return dict(
        config=c,
        layout=cfg.layout,
        replicaGroups=mapping,
        groupCaps=[capacity(cfg, c, i) for i, _ in enumerate(device_groups(c))],
        capacity=capacity(cfg, c),
        kpi=kpi,
        stream=digest,
        series=series,
        tasks=summary,
        events=sorted(events, key=lambda x: x[3]),
    )


def compute(c, path):
    start = time.monotonic()
    cfg = validate(c)
    with environment(c), ZipFile(
        path, "w", compression=ZIP_DEFLATED, compresslevel=1
    ) as archive:
        tasks, clock = execute(c, cfg)
        result = collect(c, cfg, tasks, clock, archive)
        meta = {
            k: v for k, v in result.items() if k not in ("tasks", "events", "series")
        }
        meta["elapsed"] = round(time.monotonic() - start, 3)
        archive.writestr("meta", encode(meta))
        archive.writestr("summary", encode(dict(result, **meta)))
        return meta


def main():
    try:
        compute(json.load(sys.stdin), sys.argv[1])
    except ValueError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()

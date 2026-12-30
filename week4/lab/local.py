"""Explicit, loopback-only collectors. No proxy, redirects, retries or remote judge."""

import http.client
import json
import time
from concurrent.futures import ThreadPoolExecutor
from random import Random
from statistics import median
from threading import Barrier
from urllib.parse import urlsplit

from week4.simulation.config import check, num
from .dataset import candidates, queries, digest
from .hardware import batches, config, stamp


def endpoint(url):
    u = urlsplit(url)
    check(
        u.scheme == "http"
        and u.hostname in ("127.0.0.1", "::1")
        and u.port
        and u.path in ("", "/", "/v1", "/v1/")
        and not (u.username or u.password or u.query or u.fragment),
        "只支持本机 http://127.0.0.1:端口/v1",
    )
    return u.hostname, u.port


def post(url, route, body, timeout, headers=None):
    conn = http.client.HTTPConnection(*endpoint(url), timeout=timeout)
    try:
        conn.request(
            "POST",
            "/v1/" + route,
            body=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", **(headers or {})},
        )
        res = conn.getresponse()
        if res.status != 200:
            raise ValueError("HTTP " + str(res.status))
        return conn, res
    except Exception:
        conn.close()
        raise


def timed_request(url, plan, x, ready, seed):
    rng = Random(seed)
    prompt = [rng.randint(128, 4095) for _ in range(x["context"])]
    body = dict(
        model=plan["model"],
        prompt=prompt,
        max_tokens=x["output"],
        temperature=0,
        ignore_eos=True,
        stream=True,
        stream_options={"include_usage": True},
    )
    ready.wait(timeout=30)
    begin = time.perf_counter()
    conn = None
    try:
        conn, res = post(url, "completions", body, 120)
        first = last = None
        usage = {}
        done = False
        for line in res:
            if not line.startswith(b"data:"):
                continue
            item = line[5:].strip()
            if item == b"[DONE]":
                done = True
                break
            packet = json.loads(item)
            usage = packet.get("usage") or usage
            for choice in packet.get("choices", []):
                if choice.get("text"):
                    last = time.perf_counter()
                    if first is None:
                        first = last
        end = time.perf_counter()
        check(
            done
            and usage.get("prompt_tokens") == x["context"]
            and usage.get("completion_tokens") == x["output"],
            "长度不匹配或缺少用量",
        )
        check(first and last > first, "流式块不足，不能计算 TPOT")
        hit = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
        check(not hit, "检测到意外缓存命中")
        return dict(
            status="ok",
            ttft_ms=(first - begin) * 1000,
            tpot_ms=1000 * (last - first) / (x["output"] - 1),
            e2e_ms=1000 * (end - begin),
            begin=begin,
            end=end,
            cache_tokens=hit,
        )
    except (ValueError, TypeError, OSError, http.client.HTTPException) as exc:
        return dict(status="error", failure=type(exc).__name__)
    finally:
        if conn:
            conn.close()


def service(plan, url):
    """Measure streaming wall times on a dedicated local server. Batch remains unknown."""
    config(plan)
    endpoint(url)
    check(max(plan["batches"]) <= 64, "本地服务压测最多并发 64")
    out = dict(kind="service", created=stamp(), plan=plan, rows=[])

    with ThreadPoolExecutor(max(plan["batches"])) as pool:
        for x in batches(plan):
            ready = Barrier(x["batch"])
            jobs = [
                pool.submit(
                    timed_request, url, plan, x, ready, 301 + len(out["rows"]) * 100 + i
                )
                for i in range(x["batch"])
            ]
            rows = [item.result() for item in jobs]
            result = dict(x, requests=rows, actual_batch=None, status="error")
            if all(r["status"] == "ok" for r in rows):
                duration = max(r["end"] for r in rows) - min(r["begin"] for r in rows)
                result.update(
                    status="ok",
                    output_tps=x["batch"] * x["output"] / duration,
                    **{
                        k: median(r[k] for r in rows)
                        for k in ("ttft_ms", "tpot_ms", "e2e_ms")
                    }
                )
            out["rows"].append(result)
    return out


def request_plan(data, source, seed=301):
    names = candidates(data)
    tasks = queries(data, seed)
    check(set(source) == set(names), "候选配置不一致")
    for key, p in source.items():
        endpoint(p["url"])
        check(type(p["model"]) is str and p["model"], "缺少模型标识")
        check(
            type(p.get("options", {})) is dict
            and set(p.get("options", {}))
            <= {
                "temperature",
                "top_p",
                "reasoning_effort",
                "chat_template_kwargs",
                "seed",
            },
            "生成参数不支持",
        )
        num(p["max_tokens"], 1, 131072, "max_tokens")
        for k in ["input_per_m", "output_per_m", "cache_per_m"]:
            if k in p:
                num(p[k], 0, 1e6, k, False)
    seen = {(a["id"], a["candidate"]) for a in data.get("observations", [])}
    return [
        (row, m) for row in tasks.values() for m in names if (row["id"], m) not in seen
    ]


def collect(row, name, adapter):
    body = dict(
        model=adapter["model"],
        messages=row["messages"],
        max_tokens=adapter["max_tokens"],
        **adapter.get("options", {})
    )
    rec = dict(
        id=row["id"],
        candidate=name,
        status="error",
        version=body["model"],
        request_hash=digest(body),
    )
    start = time.perf_counter()
    conn = None
    try:
        conn, res = post(adapter["url"], "chat/completions", body, 120)
        data = json.loads(res.read())
        choice = data["choices"][0]
        msg = choice["message"].get("content")
        status = (
            "ok"
            if choice["finish_reason"] == "stop" and type(msg) is str and msg.strip()
            else "truncated" if choice["finish_reason"] == "length" else "error"
        )
        rec.update(version=data.get("model", body["model"]), answer=msg, status=status)
        if status != "ok":
            rec["failure"] = choice.get("finish_reason") or "empty"
        u = data.get("usage") or {}
        i = u.get("prompt_tokens")
        o = u.get("completion_tokens")
        h = (u.get("prompt_tokens_details") or {}).get("cached_tokens")
        rec.update(input_tokens=i, output_tokens=o, cache_tokens=h)
        if (
            i is not None
            and o is not None
            and "input_per_m" in adapter
            and "output_per_m" in adapter
        ):
            price = adapter["input_per_m"]
            cache = adapter.get("cache_per_m", price)
            if h is not None or price == cache:
                rec["cost_usd"] = (
                    (i - (h or 0)) * price
                    + (h or 0) * cache
                    + o * adapter["output_per_m"]
                ) / 1e6
    except TimeoutError:
        rec.update(status="timeout", failure="timeout")
    except (
        ValueError,
        TypeError,
        OSError,
        http.client.HTTPException,
        KeyError,
        IndexError,
        AttributeError,
    ) as e:
        rec.update(status="error", failure=type(e).__name__)
    finally:
        rec["elapsed_ms"] = (time.perf_counter() - start) * 1000
        if conn:
            conn.close()
    return rec


def mixed_service(plan, url):
    """Independent simultaneous bursts, with distinct lengths per sequence."""
    config(plan)
    endpoint(url)
    sizes = plan["contexts"]
    n = max(plan["batches"])
    check(len(sizes) >= 2 and 2 <= n <= 64, "混合流量至少需要两个长度和 2–64 并发")
    result = dict(kind="mixed", created=stamp(), plan=plan, rows=[])
    with ThreadPoolExecutor(n) as pool:
        for j in range(-plan["warmup"], plan["repeats"]):
            group = [
                dict(
                    context=sizes[(i + j) % len(sizes)],
                    output=max(2, plan["tokens"] // (1 + i % 2)),
                )
                for i in range(n)
            ]
            ready = Barrier(n)
            jobs = [
                pool.submit(
                    timed_request, url, plan, x, ready, 919000 + (j + 20) * 100 + i
                )
                for i, x in enumerate(group)
            ]
            observations = [dict(x, **job.result()) for x, job in zip(group, jobs)]
            result["rows"].append(dict(repeat=j, requests=observations))
    return result

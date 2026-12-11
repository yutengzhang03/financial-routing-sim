"""Three local pools. Small-model assumptions and sources: docs/THREE_TIER.md."""
from week1_batch.service import default_profiles, step_time as existing_step


def profiles():
    old = default_profiles()
    small = dict(
        name="Qwen3.5-4B", model_id="Qwen/Qwen3.5-4B", gpus=1,
        precision="BF16", kv_budget_bytes=32 * 2**30, kv_scale=1.0,
        state_fixed_bytes_per_request=64 * 2**20,
        state_bytes_per_context_token=32768, max_context_tokens=262144,
        prefill_tokens_per_second=2048 / .03488,
        decode_step_seconds=.00412, batch_slope=.12, speed_scale=1.0,
    )
    return {"H": old["H"], "M": old["L"], "L": small}


def step_time(profile, prefill_items, decode_contexts, overlap=0):
    if profile.get("model_id") != "Qwen/Qwen3.5-4B":
        return existing_step(profile, prefill_items, decode_contexts, overlap)
    speed = profile["speed_scale"]
    prefill = sum(tokens for tokens, _ in prefill_items) / profile["prefill_tokens_per_second"] / speed
    batch = len(decode_contexts)
    decode = 0.0
    if batch:
        context = sum(decode_contexts) / batch
        # Extra attention KV reads beyond the reference prompt, 25% effective HBM.
        extra = batch * max(0, context - 2048) * profile["state_bytes_per_context_token"]
        decode = (profile["decode_step_seconds"] * (1 + profile["batch_slope"] * (batch - 1))
                  + extra / (.25 * 3.35e12)) / speed
    return dict(prefill_s=prefill, decode_s=decode, duration_s=prefill + decode - overlap * min(prefill, decode))


def select_tier(request, candidates, max_num_seqs, rng):
    hard = request.get("difficulty") == "hard"
    lookup = request.get("work_type") == "internal_qa"
    preferred = "H" if hard else "L" if lookup else "M"
    orders = {"H": "HML", "M": "MHL", "L": "LMH"}
    tier = next(m for m in orders[preferred] if m in candidates)
    reason = {"H": "复杂研判", "M": "常规分析", "L": "内部资料问答"}[preferred]
    if tier != preferred:
        return tier, reason + " · 可用池回退"
    if not hard:
        higher = "M" if lookup else "H"
        pool = candidates.get(higher)
        if pool and not pool.waiting and len(pool.active) < max(1, max_num_seqs // 4) and rng.random() < .30:
            return higher, reason + " · 上一级空闲补位"
    return tier, reason

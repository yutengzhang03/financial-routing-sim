"""Per-replica service/state proxies for iteration-level continuous batching.

Scheduling is modeled separately from performance. These functions retain the
previous evidence-bounded H100 curves; they are NOT a measured mixed-batch vLLM
performance model. Memory is per GPU/rank, and time is seconds per iteration.
"""
from __future__ import annotations

import math

from week1.profiles import default_profiles as _base_profiles
from week1.profiles import decode_tps, prefill_seconds


def default_profiles():
    """Fresh inherited deployments, with independent phase-speed sensitivities."""
    profiles = _base_profiles()
    for profile in profiles.values():
        profile.update(
            prefill_scale=1.0,
            decode_scale=1.0,
            mixed_step_model='phase sum minus assumed overlap; not measured',
            state_block_model='rounded context-token proxy, not native allocator layout',
        )
    return profiles


def _number(value, name, *, positive=False):
    if (type(value) not in (int, float) or not math.isfinite(value)
            or value < 0 or (positive and value <= 0)):
        raise ValueError(f'{name} must be finite and '+('positive' if positive else 'nonnegative'))


def _tokens(value, name, *, positive=False):
    if type(value) is not int or value < 0 or (positive and value == 0):
        raise ValueError(f'{name} must be a '+('positive' if positive else 'nonnegative')+' integer')


def state_bytes(profile, context_tokens, block_size=16):
    """Allocated request state in bytes PER rank, with conservative token rounding.

    A context of zero still incurs the profile's fixed per-request state.
    Releasing a request means removing this allocation, not calling with zero.
    The block count is a simulation approximation for compressed/recurrent models.
    It is not a claim that either target engine allocates plain attention KV pages.
    """
    _tokens(context_tokens, 'context_tokens')
    _tokens(block_size, 'block_size', positive=True)
    for key in ('state_fixed_bytes_per_request', 'state_bytes_per_context_token'):
        _number(profile[key], key)
    _number(profile['kv_scale'], 'kv_scale', positive=True)
    rounded_tokens = ((context_tokens + block_size - 1) // block_size) * block_size
    size = (profile['state_fixed_bytes_per_request']
            + rounded_tokens * profile['state_bytes_per_context_token']) * profile['kv_scale']
    if not math.isfinite(size):
        raise ValueError('State allocation is not finite')
    return math.ceil(size)


def step_time(profile, prefill_items, decode_contexts, overlap=0.0):
    """Estimate one mixed scheduling iteration.

    prefill_items: iterable of (new token count, already processed context count).
    decode_contexts: iterable of current context counts, one per decoding request.
    Each decode request advances ONE token in this iteration, without speculation.

    Baseline duration = T_prefill + T_decode. The optional overlap coefficient in
    [0,1] subtracts coefficient * min(T_prefill,T_decode). These are alternative
    assumptions, not measured coupling or guaranteed upper/lower latency bounds.
    Independent prefill_scale/decode_scale multiply the inherited speed_scale.
    """
    _number(overlap, 'overlap')
    if overlap > 1:
        raise ValueError('overlap must be between zero and one')
    prefill_scale = profile.get('prefill_scale', 1.0)
    decode_scale = profile.get('decode_scale', 1.0)
    _number(prefill_scale, 'prefill_scale', positive=True)
    _number(decode_scale, 'decode_scale', positive=True)
    _number(profile['speed_scale'], 'speed_scale', positive=True)
    _number(profile['prefill_tokens_per_second'], 'prefill_tokens_per_second', positive=True)
    incoming = 0
    for item in prefill_items:
        if not isinstance(item, (tuple, list)) or len(item) != 2:
            raise ValueError('Each prefill item must contain token_count and prior_context')
        tokens, prior_context = item
        _tokens(tokens, 'prefill token count', positive=True)
        _tokens(prior_context, 'prefill prior context')
        incoming += tokens
    contexts = list(decode_contexts)
    for context in contexts:
        _tokens(context, 'decode context')
    # The inherited prefill proxy is linear and ignores prior context. Preserve
    # that limitation instead of pretending to have measured mixed-attention FLOPs.
    prefill_s = prefill_seconds(profile, incoming) / prefill_scale if incoming else 0.0
    decode_s = 0.0
    if contexts:
        batch = len(contexts)
        aggregate = decode_tps(profile, batch, sum(contexts) / batch) * decode_scale
        _number(aggregate, 'aggregate decode throughput', positive=True)
        decode_s = batch / aggregate
    duration_s = prefill_s + decode_s - overlap * min(prefill_s, decode_s)
    for name, value in (('prefill_s', prefill_s), ('decode_s', decode_s), ('duration_s', duration_s)):
        _number(value, name)
    if (incoming or contexts) and duration_s == 0:
        raise ValueError('Nonempty step must take positive time')
    return {'duration_s': duration_s, 'prefill_s': prefill_s, 'decode_s': decode_s}

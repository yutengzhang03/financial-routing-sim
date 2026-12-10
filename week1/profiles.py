"""Evidence-bounded H100 deployment profiles; estimated services, no model execution.

Memory units are bytes throughout. KV/state reservations and budgets are PER
GPU/rank; decode_tps is aggregate throughput for a replica's active batch.
"""
from __future__ import annotations

import copy
import math

GIB = 2**30
H100_BYTES = 80_000_000_000  # Deliberately conservative conversion of vendor80GB.


def default_profiles():
    common = {'gpu_memory_bytes': H100_BYTES, 'memory_fraction': .90,
              'speed_scale': 1.0, 'kv_scale': 1.0,
              'hardware': 'NVIDIA H100 SXM 80GB',
              'service_status': 'estimated; not measured production performance',
              'mtp_enabled': False}
    h = {**common, 'name': 'DeepSeek-V4-Flash',
         'model_id': 'deepseek-ai/DeepSeek-V4-Flash',
         'revision': '60d8d70770c6776ff598c94bb586a859a38244f1',
         'gpus': 4, 'parallelism': 'TP4 within one NVLink node',
         'precision': 'FP4 experts + mostly FP8 remaining weights; exact custom loader must be checked',
         'weight_storage_bytes': 159_609_485_896,
         'weight_imbalance_factor': 1.10,
         'weight_bytes_per_rank': math.ceil(159_609_485_896 / 4 * 1.10),
         'runtime_bytes_per_rank': 8 * GIB,
         'kv_budget_bytes': 16 * GIB,
         'host_weight_bytes': 0,
         'state_fixed_bytes_per_request': 64 * 2**20,
         'state_bytes_per_context_token': 18.61 * GIB / 574_611,
         'state_model': 'capacity-equivalent proxy from TP4 startup log; not exact CSA/HCA formula',
         'service_model': 'dsv4_h100_anchored',
         'prefill_tokens_per_second': 30_000.0,
         'decode_step_base_seconds': .00885,
         'decode_context_seconds_per_token': 8.8e-8,
         'decode_batch_slope': .048,
         'decode_long_context_batch_slope': .32,
         'decode_long_context_start': 10_000.0,
         'sources': ['https://huggingface.co/deepseek-ai/DeepSeek-V4-Flash/raw/main/README.md',
                     'https://raw.githubusercontent.com/kaitakuai/experiments/main/2026-07/deepseek-v4-flash-4xh100/README.md',
                     'https://raw.githubusercontent.com/kaitakuai/experiments/main/2026-07/deepseek-v4-flash-4xh100/artifacts/compressa_parsed.json']}
    l = {**common, 'name': 'Qwen4-35B-A3B-FP8',
         'model_id': 'Qwen/Qwen4-35B-A3B-FP8',
         'revision': '96ea0a8503cae69ab63ba4710bce595e50d2998e',
         'gpus': 1, 'parallelism': 'TP1; PLE host-RAM offload',
         'precision': 'FP8 checkpoint with some BF16 modules; native compressed attention state',
         'weight_storage_bytes': 60_156_564_986,
         'weight_imbalance_factor': 1.0,
         'weight_bytes_per_rank': 39_700_000_000,
         'runtime_bytes_per_rank': 10 * GIB,
         'kv_budget_bytes': 18 * GIB,
         'host_weight_bytes': 20_500_000_000,
         'state_fixed_bytes_per_request': 128 * 2**20,
         'state_bytes_per_context_token': 8 * 1024,
         'state_model': 'conservative QSA/indexer plus recurrent-state proxy; not exact engine allocation',
         'service_model': 'qwen_h100_bandwidth_proxy',
         'prefill_tokens_per_second': 6_500.0,
         'hbm_bandwidth_bytes_per_second': 3.35e12,
         'bandwidth_efficiency': .25,
         'active_weight_bytes': 3.8e9,
         'weight_union_batch_slope': .18,
         'recurrent_state_bytes_per_request': 60 * 2**20,
         'recurrent_read_write_factor': 2.0,
         'qsa_selected_token_budget': 2048,
         'qsa_kv_read_bytes_per_selected_token': 5689.0,
         'index_read_bytes_per_context_token': 320.0,
         'sources': ['https://huggingface.co/Qwen/Qwen4-35B-A3B/raw/main/README.md',
                     'https://huggingface.co/blog/qwen4#cloud-deployments',
                     'https://recipes.vllm.ai/Qwen/Qwen4-35B-A3B']}
    for profile in (h, l): validate_memory(profile)
    return {'H': h, 'L': l}


def _finite(value, name, positive=False):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0 or (positive and value <= 0):
        raise ValueError(f'{name} must be finite and '+('positive' if positive else 'nonnegative'))


def validate_memory(profile):
    for name in ('gpu_memory_bytes','memory_fraction','gpus','speed_scale','kv_scale',
                 'weight_bytes_per_rank','runtime_bytes_per_rank','kv_budget_bytes'):
        _finite(profile[name], name, positive=True)
    if type(profile['gpus']) is not int: raise ValueError('gpus must be an integer')
    if profile['memory_fraction'] > 1: raise ValueError('Memory fraction exceeds physical memory')
    for name in ('state_fixed_bytes_per_request','state_bytes_per_context_token'):
        _finite(profile[name], name)
    used = profile['weight_bytes_per_rank'] + profile['runtime_bytes_per_rank'] + profile['kv_budget_bytes']
    limit = profile['gpu_memory_bytes'] * profile['memory_fraction']
    if used > limit: raise ValueError(f"{profile.get('name','model')} memory budget exceeds usable H100 memory")
    return {'per_rank_used_bytes': used, 'per_rank_limit_bytes': limit,
            'per_rank_headroom_bytes': limit-used, 'fits': True}


def reserve_bytes(profile, input_tokens, output_budget):
    """Conservative full-context KV/state reservation PER rank, not total GPU use.

    input_tokens and output_budget must be visible/requested values, not hidden
    future output. Fixed + variable state is rounded up; no cross-request cache.
    """
    _finite(input_tokens, 'input_tokens'); _finite(output_budget, 'output_budget')
    _finite(profile['kv_scale'], 'kv_scale', positive=True)
    total = profile['state_fixed_bytes_per_request'] + profile['state_bytes_per_context_token']*(input_tokens+output_budget)
    return math.ceil(total * profile['kv_scale'])


def prefill_seconds(profile, tokens, context_tokens=0):
    """Effective cold prefill estimate; no queue delay or overlap included.

    Week1 uses single-turn text. Linear token scaling is an explicit approximation;
    context_tokens is validated for a stable interface but does not alter this rate.
    """
    _finite(tokens, 'tokens'); _finite(context_tokens, 'context_tokens')
    _finite(profile['speed_scale'], 'speed_scale', positive=True)
    return tokens / (profile['prefill_tokens_per_second'] * profile['speed_scale'])


def decode_tps(profile, batch, mean_context):
    """Aggregate output token/s of one replica for its active batch.

    This is NOT batch times an unchanged single-request speed. Model-specific
    slowdown is evaluated at current active batch and known context size.
    """
    if type(batch) is not int or batch < 0: raise ValueError('batch must be a nonnegative integer')
    _finite(mean_context, 'mean_context'); _finite(profile['speed_scale'], 'speed_scale', positive=True)
    if batch == 0: return 0.0
    if profile['service_model'] == 'dsv4_h100_anchored':
        step = profile['decode_step_base_seconds'] + profile['decode_context_seconds_per_token']*mean_context
        step *= 1 + profile['decode_batch_slope']*(batch-1) + profile['decode_long_context_batch_slope']*(batch-1)*max(0,(mean_context-profile['decode_long_context_start'])/profile['decode_long_context_start'])
        return batch / step * profile['speed_scale']
    if profile['service_model'] == 'qwen_h100_bandwidth_proxy':
        union = min(profile['weight_bytes_per_rank'], profile['active_weight_bytes']*(1+profile['weight_union_batch_slope']*(batch-1)))
        # Storage capacity and bytes read per decode step are different quantities.
        # GDN has fixed recurrent state, QSA reads selected K/V, while the
        # compressed indexer scans a context-dependent representation. This is
        # a derived traffic proxy without kernel/L2/offload calibration.
        recurrent = profile['recurrent_state_bytes_per_request']*profile['recurrent_read_write_factor']
        selected_kv = min(mean_context,profile['qsa_selected_token_budget'])*profile['qsa_kv_read_bytes_per_selected_token']
        index_reads = mean_context*profile['index_read_bytes_per_context_token']
        reads = batch*(recurrent+selected_kv+index_reads)
        bandwidth = profile['hbm_bandwidth_bytes_per_second']*profile['bandwidth_efficiency']
        return batch*bandwidth/(union+reads)*profile['speed_scale']
    raise ValueError('Unknown service model')


def memory_fit_options():
    """Memory arithmetic only: does not establish kernel/parallelism support."""
    base=default_profiles();rows=[]
    for name,counts in [('H',(2,4,8)),('L',(1,2))]:
        for gpus in counts:
            p=copy.deepcopy(base[name]);p['gpus']=gpus
            p['weight_bytes_per_rank']=math.ceil((base[name]['weight_storage_bytes']*1.1/gpus) if name=='H' else base[name]['weight_bytes_per_rank']/gpus)
            try:r=validate_memory(p)
            except ValueError:r={'fits':False,'per_rank_used_bytes':p['weight_bytes_per_rank']+p['runtime_bytes_per_rank']+p['kv_budget_bytes'],'per_rank_limit_bytes':p['gpu_memory_bytes']*p['memory_fraction']}
            rows.append({'model':name,'gpus':gpus,'active_week1_profile':gpus==base[name]['gpus'],**r})
    return rows

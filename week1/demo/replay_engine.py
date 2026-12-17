"""Iteration-level, decode-first continuous-batch simulation.

A replica schedules one token per decoding request and fills remaining token
budget with FIFO prefill chunks. The duration belongs to the entire mixed step.
KV/state can be fully reserved or grow incrementally with explicit recomputation.
This models scheduling semantics, not a bit-for-bit vLLM implementation.
"""
from __future__ import annotations
from collections import deque
from dataclasses import dataclass, field
import heapq
import math
import random

from week1.engine import percentile
from week1.batch.service import state_bytes
from .three_tier import select_tier, step_time

POLICIES = ('all_h', 'all_l', 'random', 'length', 'queue_balanced', 'difficulty', 'random_free', 'locked')


@dataclass
class Replica:
    model: str
    number: int
    profile: dict
    active: list = field(default_factory=list)
    waiting: deque = field(default_factory=deque)
    phase: dict | None = None
    kv_used: int = 0
    kv_peak: int = 0
    prefix_entry: tuple | None = None
    counters: dict = field(default_factory=lambda: {
        'busy': 0.0, 'busy_window': 0.0, 'decode_batch_time': 0.0,
        'scheduled_batch_time': 0.0, 'decode_batch_window_time': 0.0,
        'scheduled_batch_window_time': 0.0, 'step_count': 0, 'mixed_step_count': 0,
        'max_decode_batch': 0, 'max_scheduled_batch': 0, 'max_step_tokens': 0,
        'max_active': 0, 'max_waiting': 0, 'preemptions': 0,
        'recompute_tokens': 0, 'post_preemption_prefill_tokens': 0, 'prefill_work_seconds': 0.0,
        'decode_work_seconds': 0.0, 'output_tokens': 0,
        'prefill_tokens': 0, 'idle_admission_blocks': 0,
    })


def _predicted_work(replica):
    """Visible progress/budget only. This is a workload heuristic, not an oracle."""
    concurrent = max(1, sum(r['prefilled'] == r['prefill_target'] for r in replica.active))
    work = 0.0
    for row in list(replica.active) + list(replica.waiting):
        prefill = row['prefill_target'] - row['prefilled']
        remaining = max(1.0, row['output_budget'] / 2 - row['generated'])
        context = row['input_tokens'] + row['generated']
        duration = step_time(replica.profile,
                             [(prefill, row['prefilled'])] if prefill else [],
                             [context] * concurrent)
        work += duration['prefill_s'] + remaining * duration['decode_s'] / concurrent
    return work


def simulate(requests, profiles, layout, policy, *, max_num_seqs=16,
             max_num_batched_tokens=2048, kv_policy='reserved', block_size=16,
             overlap=0.0, drain_s=1800, seed=0, trace=False, strong_share=.5,
             length_threshold=4096, observation_s=None, censor_at_horizon=False, on_complete=None,
             session_affinity=False, prefix_slot_bytes=0, prefix_ttl_s=30.):
    if policy not in POLICIES: raise ValueError('Unknown policy')
    models = tuple(profiles)
    if set(models) not in ({'H','L'}, {'H','M','L'}) or set(layout) != set(models):
        raise ValueError('Profile and layout pools must agree')
    if any(type(layout[m]) is not int or layout[m] < 0 for m in models):
        raise ValueError('Invalid replica count')
    cards = sum(layout[m] * profiles[m]['gpus'] for m in models)
    if not 0 < cards <= 48: raise ValueError('Allocation exceeds 48 H100s')
    if (policy == 'all_h' and not layout['H']) or (policy == 'all_l' and not layout['L']):
        raise ValueError('Fixed policy has no matching replica')
    if any(type(v) is not int or v <= 0 for v in (max_num_seqs, max_num_batched_tokens, block_size)):
        raise ValueError('Scheduler limits must be positive integers')
    if kv_policy not in ('reserved', 'incremental'): raise ValueError('Unknown KV policy')
    if not 0 <= overlap <= 1 or not 0 <= strong_share <= 1: raise ValueError('Invalid overlap/share')
    if not math.isfinite(drain_s) or drain_s < 0: raise ValueError('Invalid drain')
    if not requests: raise ValueError('Empty request stream')
    if len({r['id'] for r in requests}) != len(requests): raise ValueError('Duplicate request IDs')
    if on_complete is not None and (policy != 'locked' or not censor_at_horizon):
        raise ValueError('Follow-up calls require locked routing and a fixed observation cutoff')

    if session_affinity and (policy != 'locked' or on_complete is None):
        raise ValueError('Session affinity requires locked dependent calls')
    if prefix_slot_bytes:
        if (not session_affinity or kv_policy != 'incremental' or prefix_slot_bytes <= 0
                or not math.isfinite(prefix_ttl_s) or prefix_ttl_s <= 0
                or any(p['kv_budget_bytes'] <= prefix_slot_bytes for p in profiles.values())):
            raise ValueError('Invalid replica-local prefix cache configuration')
        profiles = {m: dict(p, kv_budget_bytes=p['kv_budget_bytes'] - prefix_slot_bytes)
                    for m, p in profiles.items()}

    def validate_request(request):
        if policy == 'locked' and request.get('model') not in profiles:
            raise ValueError('A locked call requires a known model')
        if not math.isfinite(request['arrival']) or request['arrival'] < 0: raise ValueError('Invalid arrival')
        for key in ('input_tokens', 'output_tokens', 'output_budget'):
            if type(request[key]) is not int or request[key] <= 0: raise ValueError('Token counts must be positive integers')
        if request['output_tokens'] > request['output_budget']: raise ValueError('Actual output exceeds visible budget')
        if not math.isfinite(request['deadline_s']) or request['deadline_s'] <= 0: raise ValueError('Invalid deadline')
    for request in requests:
        validate_request(request)
    if censor_at_horizon and drain_s != 0: raise ValueError('Continuous observation cannot include a drain')
    if not censor_at_horizon and drain_s < max(r['deadline_s'] for r in requests): raise ValueError('Drain must include all deadlines')
    arrivals = sorted(requests, key=lambda r: (r['arrival'], str(r['id'])))
    submitted_ids = {r['id'] for r in arrivals}
    last_arrival = arrivals[-1]['arrival']
    horizon = last_arrival if observation_s is None else observation_s
    if not math.isfinite(horizon) or horizon < last_arrival: raise ValueError('Observation ends before an arrival')
    cutoff = horizon + drain_s
    pools = {m: [Replica(m, i, profiles[m]) for i in range(layout[m])] for m in models}
    rows = []; events = []; serial = 0; rng = random.Random(seed); batch_trace = []
    lifecycle = []; snapshots = []; next_snapshot = 0.0; sample_interval = .5

    def record(now, event, row):
        if trace: lifecycle.append(dict(time=now, event=event, id=row["id"], model=row["model"], replica=row["replica"]))

    def sample(now):
        nonlocal next_snapshot, sample_interval
        if trace and now >= next_snapshot:
            snapshots.append(dict(time=now, replicas=[dict(model=m, replica=p.number, kv=p.kv_used, active=len(p.active), waiting=len(p.waiting)) for m in models for p in pools[m]]))
            if len(snapshots) >= 600:
                latest = snapshots[-1]
                snapshots[:] = snapshots[::2]
                if snapshots[-1] is not latest: snapshots.append(latest)
                sample_interval *= 2
            next_snapshot = now + sample_interval
    h_count = 0; decision_count = 0; quota_forced = 0; quota_infeasible = 0

    def resize(replica, row, size):
        replica.kv_used += size - row['kv_bytes']
        row['kv_bytes'] = size
        replica.kv_peak = max(replica.kv_peak, replica.kv_used)
        assert 0 <= replica.kv_used <= replica.profile['kv_budget_bytes']

    def preempt(replica, row, now):
        # Every already emitted token remains visible to the client. Rebuilding
        # the cache processes that known history before generation resumes.
        record(now, 'preempt', row)
        replica.active.remove(row); resize(replica, row, 0)
        row['resident'] = False; row['prefilled'] = 0
        row['prefill_target'] = row['input_tokens'] + row['generated']
        row['recomputing'] = True; row['queued_since'] = now
        row['preemptions'] += 1; replica.counters['preemptions'] += 1
        replica.waiting.appendleft(row)
        replica.counters['max_waiting'] = max(replica.counters['max_waiting'], len(replica.waiting))

    def prefill_state(replica, row, amount):
        context = row['prefilled'] + amount
        # The first sampled token is included in the conservative context proxy.
        if context == row['prefill_target'] and row['generated'] == 0:
            context += 1
        return state_bytes(replica.profile, context, block_size)

    def fit_prefill(replica, row, amount):
        if kv_policy == 'reserved': return amount
        available = replica.profile['kv_budget_bytes'] - replica.kv_used + row['kv_bytes']
        if prefill_state(replica, row, amount) <= available: return amount
        lo = 0; hi = amount
        while lo < hi:
            middle = (lo + hi + 1) // 2
            if prefill_state(replica, row, middle) <= available: lo = middle
            else: hi = middle - 1
        return lo

    def schedule(replica, now):
        nonlocal serial
        if replica.phase is not None or now >= cutoff: return
        selected = []; chosen = set(); remaining = max_num_batched_tokens
        preemptions_before = replica.counters['preemptions']
        # Existing decode work has priority. Reserve the next token BEFORE the
        # GPU step. If needed, recompute-evict the newest unselected resident.
        for row in list(replica.active):
            if not row['resident'] or row['prefilled'] != row['prefill_target']: continue
            if remaining == 0 or len(selected) == max_num_seqs: break
            if kv_policy == 'incremental':
                needed = state_bytes(replica.profile, row['input_tokens'] + row['generated'] + 1, block_size)
                while replica.kv_used - row['kv_bytes'] + needed > replica.profile['kv_budget_bytes']:
                    victim = next((r for r in reversed(replica.active)
                                   if r is not row and r['id'] not in chosen), None)
                    if victim is None:
                        preempt(replica, row, now); break
                    preempt(replica, victim, now)
                if not row['resident']: continue
                resize(replica, row, needed)
            selected.append((row, 'decode', 1)); chosen.add(row['id']); remaining -= 1
        # Resume admitted partial prefills, then admit FIFO waiting requests. A
        # growing-state deadlock is broken by recomputing a tail resident; its
        # recomputation tokens consume the same subsequent scheduling budget.
        for row in list(replica.active):
            if remaining == 0 or len(selected) == max_num_seqs: break
            if not row['resident'] or row['prefilled'] == row['prefill_target']: continue
            maximum = min(remaining, row['prefill_target'] - row['prefilled'])
            amount = fit_prefill(replica, row, maximum)
            while amount == 0 and not selected:
                victim = next((r for r in reversed(replica.active) if r is not row), None)
                if victim is None: raise AssertionError('Individually eligible request cannot progress')
                preempt(replica, victim, now)
                amount = fit_prefill(replica, row, maximum)
            if amount == 0: continue
            if kv_policy == 'incremental': resize(replica, row, prefill_state(replica, row, amount))
            selected.append((row, 'prefill', amount)); chosen.add(row['id']); remaining -= amount
        # As in the vLLM waiting-admission guard, an iteration that evicted
        # residents does not immediately refill that newly freed space.
        while (replica.counters['preemptions'] == preemptions_before and replica.waiting
               and remaining > 0 and len(selected) < max_num_seqs
               and len(replica.active) < max_num_seqs):
            row = replica.waiting[0]
            entry = replica.prefix_entry
            hit = entry is not None and entry[0] == row['id'] and now - entry[2] <= prefix_ttl_s
            if hit:
                row['prefilled'] = entry[1]
            maximum = min(remaining, row['prefill_target'] - row['prefilled'])
            if kv_policy == 'reserved':
                if replica.kv_used + row['full_state_bytes'] > replica.profile['kv_budget_bytes']:
                    replica.counters['idle_admission_blocks'] += 1; break
                amount = maximum
            else:
                amount = fit_prefill(replica, row, maximum)
                if amount == 0:
                    if hit: row['prefilled'] = 0
                    replica.counters['idle_admission_blocks'] += 1; break
            if hit:
                row['cached_input'] = row['prefilled']
                row['computed_context_high_water'] = row['prefilled']
                replica.prefix_entry = None
            replica.waiting.popleft(); replica.active.append(row); row['resident'] = True
            record(now, 'admit', row)
            row['queue_wait'] += now - row['queued_since']
            if row['admitted'] is None: row['admitted'] = now
            if row['start_prefill'] is None: row['start_prefill'] = now
            size = row['full_state_bytes'] if kv_policy == 'reserved' else prefill_state(replica, row, amount)
            resize(replica, row, size)
            selected.append((row, 'prefill', amount)); chosen.add(row['id']); remaining -= amount
        replica.counters['max_active'] = max(replica.counters['max_active'], len(replica.active))
        if not selected:
            if replica.active or replica.waiting: raise AssertionError('Scheduler stalled with eligible pending work')
            return
        prefills = [(amount, row['prefilled']) for row, kind, amount in selected if kind == 'prefill']
        contexts = [row['input_tokens'] + row['generated'] for row, kind, amount in selected if kind == 'decode']
        times = step_time(replica.profile, prefills, contexts, overlap)
        duration = times['duration_s']
        if not math.isfinite(duration) or duration <= 0: raise ValueError('Invalid step duration')
        end = now + duration; observed = max(0.0, min(end, cutoff) - now)
        c = replica.counters; c['busy'] += observed
        observed_window = max(0.0, min(end, horizon) - now)
        c['busy_window'] += observed_window
        c['decode_batch_window_time'] += observed_window * len(contexts)
        c['scheduled_batch_window_time'] += observed_window * len(selected)
        c['decode_batch_time'] += observed * len(contexts)
        c['scheduled_batch_time'] += observed * len(selected)
        c['step_count'] += 1; c['mixed_step_count'] += bool(prefills and contexts)
        c['max_decode_batch'] = max(c['max_decode_batch'], len(contexts))
        c['max_scheduled_batch'] = max(c['max_scheduled_batch'], len(selected))
        c['max_step_tokens'] = max(c['max_step_tokens'], max_num_batched_tokens - remaining)
        c['prefill_work_seconds'] += times['prefill_s'] * observed / duration
        c['decode_work_seconds'] += times['decode_s'] * observed / duration
        replica.phase = {'start': now, 'end': end, 'items': selected}
        if trace and len(batch_trace) < 300:
            batch_trace.append({'model': replica.model, 'replica': replica.number,
                                'start': now, 'end': end, 'observed_end': min(end, cutoff),
                                'decode_batch': len(contexts), 'scheduled_batch': len(selected),
                                'prefill_tokens': sum(n for n, _ in prefills),
                                'step_tokens': max_num_batched_tokens - remaining,
                                'state_bytes_per_rank': replica.kv_used,
                                'preemptions': replica.counters['preemptions'] - preemptions_before,
                                'requests': [{'id': row['id'], 'kind': kind, 'tokens': amount}
                                             for row, kind, amount in selected]})
        serial += 1; heapq.heappush(events, (end, serial, replica))

    def advance(now):
        while events and events[0][0] <= now:
            end, _, replica = heapq.heappop(events); phase = replica.phase
            assert phase is not None and phase['end'] == end
            successors = []
            for row, kind, amount in phase['items']:
                if kind == 'prefill':
                    before = row['prefilled']
                    row['prefilled'] += amount; replica.counters['prefill_tokens'] += amount
                    # A rebuilt prefix can include positions that were never
                    # computed before eviction. Only its overlap with the
                    # historical computed prefix is repeated computation.
                    repeated = max(0, min(row['prefilled'], row['computed_context_high_water']) - before)
                    row['recompute_tokens'] += repeated
                    replica.counters['recompute_tokens'] += repeated
                    row['computed_context_high_water'] = max(row['computed_context_high_water'], row['prefilled'])
                    if row['recomputing']:
                        row['post_preemption_prefill_tokens'] += amount
                        replica.counters['post_preemption_prefill_tokens'] += amount
                    if row['prefilled'] == row['prefill_target']:
                        row['recomputing'] = False
                        if row['generated'] == 0:
                            row['generated'] = 1; row['first_token'] = end
                            replica.counters['output_tokens'] += 1
                else:
                    # The decode query consumes the previously sampled token.
                    # The newly sampled last token has not yet been processed,
                    # although the capacity proxy conservatively reserves it.
                    row['computed_context_high_water'] = max(
                        row['computed_context_high_water'], row['input_tokens'] + row['generated'])
                    row['generated'] += 1; replica.counters['output_tokens'] += 1
                if row['generated'] == row['_actual_output']:
                    row['completion'] = end; row['status'] = 'complete'; row['resident'] = False
                    record(end, 'complete', row)
                    replica.active.remove(row); resize(replica, row, 0)
                    if on_complete is not None:
                        successor = on_complete(row['id'])
                        if successor is not None:
                            child = dict(successor, arrival=end)
                            validate_request(child)
                            if child['model'] != row['model'] or child['id'] in submitted_ids:
                                raise ValueError('Follow-up calls require a unique ID and the same model')
                            submitted_ids.add(child['id'])
                            if session_affinity:
                                child['_replica'] = replica.number
                            if prefix_slot_bytes and child.get('shared_prefix', 0) > 0:
                                length = min(child['shared_prefix'], row['input_tokens'], child['input_tokens'] - 1)
                                length -= length % block_size
                                if length and state_bytes(replica.profile, length, block_size) <= prefix_slot_bytes:
                                    replica.prefix_entry = (child['id'], length, end)
                            successors.append(child)
            # Complete the entire iteration before dispatching dependent calls.
            for child in successors:
                submit(child)
            replica.phase = None; schedule(replica, end)
            sample(end)

    def submit(request):
        nonlocal decision_count, h_count, quota_forced, quota_infeasible
        now = request['arrival']
        reservations = {m: state_bytes(profiles[m], request['input_tokens'] + request['output_budget'], block_size) for m in models}
        eligible = [m for m in models if pools[m] and reservations[m] <= profiles[m]['kv_budget_bytes'] and
                    request['input_tokens'] + request['output_budget'] <= profiles[m].get('max_context_tokens', float('inf'))]
        if policy == 'locked': eligible = [m for m in eligible if m == request['model']]
        if policy == 'all_h': eligible = [m for m in eligible if m == 'H']
        if policy == 'all_l': eligible = [m for m in eligible if m == 'L']
        row = {'id': request['id'], 'task': request['task'], 'arrival': now,
               'input_tokens': request['input_tokens'], 'output_budget': request['output_budget'],
               'deadline_s': request['deadline_s'], '_actual_output': request['output_tokens'],
               'model': None, 'replica': None, 'status': 'pending', 'resident': False,
               'prefilled': 0, 'prefill_target': request['input_tokens'], 'generated': 0,
               'admitted': None, 'start_prefill': None, 'first_token': None, 'completion': None,
               'kv_bytes': 0, 'full_state_bytes': None, 'queued_since': now,
               'queue_wait': 0.0, 'preemptions': 0, 'recompute_tokens': 0,
               'post_preemption_prefill_tokens': 0, 'computed_context_high_water': 0, 'recomputing': False}
        rows.append(row)
        if not eligible:
            row['status'] = 'rejected'; row['rejection_reason'] = 'visible_context_budget_cannot_fit'; return
        if '_replica' in request and session_affinity:
            candidates = {request['model']: pools[request['model']][request['_replica']]}
        else:
            candidates = {m: min(pools[m], key=lambda replica: (_predicted_work(replica), replica.number)) for m in eligible}
        if policy == 'locked': model = request['model']
        elif policy == 'all_h': model = 'H'
        elif policy == 'all_l': model = 'L'
        elif policy == 'random_free':
            model = rng.choice(eligible)
            row['route_reason'] = '随机选择可用模型'
        elif policy == 'difficulty' and 'M' in profiles:
            model, row['route_reason'] = select_tier(request, candidates, max_num_seqs, rng)
        elif policy == 'difficulty':
            row['difficulty'] = request.get('difficulty', 'easy')
            if len(eligible) == 1:
                model = eligible[0]
                row['route_reason'] = '仅此模型池可用'
            elif row['difficulty'] == 'hard':
                model = 'H'
                row['route_reason'] = '困难请求优先H'
            else:
                h = candidates['H']
                idle = not h.waiting and len(h.active) < max(1, max_num_seqs // 4)
                model = 'H' if idle and rng.random() < .3 else 'L'
                row['route_reason'] = 'H无等待且有空闲，接收简单请求' if model == 'H' else '简单请求交给L'
        elif policy == 'random': model = 'H' if rng.random() < strong_share else 'L'
        elif policy == 'length': model = 'H' if request['input_tokens'] >= length_threshold else 'L'
        else: model = min(eligible, key=lambda m: (_predicted_work(candidates[m]), m))
        if model not in eligible: model = eligible[0]
        if policy in ('random', 'length', 'queue_balanced'):
            target = strong_share * (decision_count + 1)
            forced = 'H' if h_count < target - 2 else 'L' if h_count + 1 > target + 2 else None
            if forced is not None and forced != model:
                if forced in eligible: model = forced; quota_forced += 1
                else: quota_infeasible += 1
        decision_count += 1; h_count += model == 'H'
        replica = candidates[model]
        row.update(model=model, replica=replica.number, full_state_bytes=reservations[model])
        record(now, 'route', row)
        replica.waiting.append(row)
        replica.counters['max_waiting'] = max(replica.counters['max_waiting'], len(replica.waiting))
        schedule(replica, now)
        sample(now)
    for request in arrivals:
        advance(request['arrival'])
        submit(request)
    advance(horizon)
    complete_at_horizon = sum(r['status'] == 'complete' for r in rows)
    running = sum(r['status'] == 'pending' and r['resident'] for r in rows)
    waiting = sum(r['status'] == 'pending' and not r['resident'] for r in rows)
    advance(cutoff)
    next_snapshot = cutoff
    sample(cutoff)
    completed = [r for r in rows if r['status'] == 'complete']
    rejected = [r for r in rows if r['status'] == 'rejected']
    unfinished = [r for r in rows if r['status'] == 'pending']
    n = len(rows); all_resolved = not rejected and not unfinished
    e2e = [r['completion'] - r['arrival'] for r in completed]
    waits = [r['start_prefill'] - r['arrival'] for r in completed]
    admissions = [r['admitted'] - r['arrival'] for r in completed]
    ttft = [r['first_token'] - r['arrival'] for r in completed]
    tpot = [(r['completion'] - r['first_token']) / (r['_actual_output'] - 1) for r in completed if r['_actual_output'] > 1]
    within = [r for r in completed if r['completion'] <= r['arrival'] + r['deadline_s']]
    last_finish = max((r['completion'] for r in completed), default=None)
    busy = sum(sum(replica.counters['busy'] for replica in pools[m]) * profiles[m]['gpus'] for m in models)
    metrics = {'n': n, 'completed': len(completed), 'rejected': len(rejected), 'unfinished': len(unfinished),
               'throughput_rps': complete_at_horizon / horizon if horizon > 0 else None,
               'completion_throughput_rps': n / (last_finish - arrivals[0]['arrival']) if all_resolved and last_finish is not None and last_finish > arrivals[0]['arrival'] else None,
               'mean_wait_s': sum(waits) / n if all_resolved else None,
               'mean_admission_wait_s': sum(admissions) / n if all_resolved else None,
               'mean_queue_wait_s': sum(r['queue_wait'] for r in completed) / n if all_resolved else None,
               'p95_e2e_s': percentile(e2e, .95) if all_resolved else None,
               'p95_ttft_s': percentile(ttft, .95) if all_resolved else None,
               'p95_tpot_s': percentile(tpot, .95) if all_resolved else None,
               'completed_p95_e2e_s': percentile(e2e, .95),
               'deadline_hit_rate': len(within) / n, 'deadline_miss_rate': 1 - len(within) / n,
               'rejected_rate': len(rejected) / n, 'unfinished_rate': len(unfinished) / n,
               'backlog_at_horizon': running + waiting, 'waiting_at_horizon': waiting, 'running_at_horizon': running,
               'clearance_s': max(0, last_finish - horizon) if all_resolved and last_finish is not None else None,
               'strong_fraction': h_count / decision_count if decision_count else None,
               'strong_fraction_all_arrivals': h_count / n, 'allocated_gpus': cards,
               'gpu_busy_seconds': busy, 'gpu_busy_seconds_per_request': busy / n,
               'quota_forced_decisions': quota_forced, 'quota_infeasible_decisions': quota_infeasible,
               'quota_override_rate': quota_forced / decision_count if decision_count else None,
               'horizon_s': horizon, 'cutoff_s': cutoff, 'last_completion_s': last_finish,
               'completed_at_horizon': complete_at_horizon,
               'generated_output_tokens': sum(r['generated'] for r in rows),
               'preemptions': sum(r['preemptions'] for r in rows),
               'recompute_tokens': sum(r['recompute_tokens'] for r in rows),
               'post_preemption_prefill_tokens': sum(r['post_preemption_prefill_tokens'] for r in rows)}
    if censor_at_horizon:
        pending_deadline = sum(r['arrival'] + r['deadline_s'] > cutoff for r in unfinished)
        missed = len(rejected) + sum(r['completion'] > r['arrival'] + r['deadline_s'] for r in completed) + len(unfinished) - pending_deadline
        metrics.update(deadline_pending=pending_deadline, deadline_met=len(within), deadline_missed=missed,
                       deadline_hit_rate=None if pending_deadline else len(within)/n,
                       deadline_miss_rate=None if pending_deadline else missed/n)
    for m in models:
        if 'M' in profiles:
            metrics[f'routed_{m}'] = sum(row['model'] == m for row in rows)
        replicas = pools[m]; total_busy = sum(r.counters['busy'] for r in replicas)
        metrics[f'kv_peak_{m}_bytes_per_rank'] = max((r.kv_peak for r in replicas), default=0)
        metrics[f'utilization_{m}'] = sum(r.counters['busy_window'] for r in replicas) / (len(replicas) * horizon) if replicas and horizon > 0 else None
        metrics[f'busy_{m}_gpu_seconds'] = total_busy * profiles[m]['gpus']
        metrics[f'mean_decode_batch_{m}'] = sum(r.counters['decode_batch_time'] for r in replicas) / total_busy if total_busy else None
        metrics[f'mean_scheduled_batch_{m}'] = sum(r.counters['scheduled_batch_time'] for r in replicas) / total_busy if total_busy else None
        window_busy = sum(r.counters['busy_window'] for r in replicas)
        metrics[f'mean_decode_batch_window_{m}'] = sum(r.counters['decode_batch_window_time'] for r in replicas) / window_busy if window_busy else None
        metrics[f'mean_scheduled_batch_window_{m}'] = sum(r.counters['scheduled_batch_window_time'] for r in replicas) / window_busy if window_busy else None
        for key in ('step_count', 'mixed_step_count', 'preemptions', 'recompute_tokens', 'post_preemption_prefill_tokens', 'prefill_tokens', 'output_tokens', 'idle_admission_blocks'):
            metrics[f'{key}_{m}'] = sum(r.counters[key] for r in replicas)
        for key in ('max_decode_batch', 'max_scheduled_batch', 'max_step_tokens', 'max_active', 'max_waiting'):
            metrics[f'{key}_{m}'] = max((r.counters[key] for r in replicas), default=0)
        metrics[f'prefill_{m}_seconds'] = sum(r.counters['prefill_work_seconds'] for r in replicas)
        metrics[f'decode_{m}_seconds'] = sum(r.counters['decode_work_seconds'] for r in replicas)
    assert len(completed) + len(rejected) + len(unfinished) == n
    assert all(0 <= r.kv_used <= r.profile['kv_budget_bytes'] for pool in pools.values() for r in pool)
    assert all(r['completion'] >= r['first_token'] >= r['start_prefill'] >= r['arrival'] for r in completed)
    output = []
    if trace:
        for row in rows:
            item = {k: v for k, v in row.items() if not k.startswith('_')}
            item['output_tokens'] = row['_actual_output']
            item['e2e_s'] = row['completion'] - row['arrival'] if row['completion'] is not None else None
            item['wait_s'] = row['start_prefill'] - row['arrival'] if row['start_prefill'] is not None else None
            output.append(item)
    return {'metrics': metrics, 'trace': output, 'batch_trace': batch_trace, 'lifecycle': lifecycle, 'snapshots': snapshots}

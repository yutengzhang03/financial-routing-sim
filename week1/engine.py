"""Shared-clock, batch-aware effective replica simulation.

Each replica serializes prefill chunks and decode quanta. This is an explicit
approximation to continuous batching, not a reproduction of vLLM scheduling.
Routing uses observable input/budget/progress only; future EOS remains private.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import heapq
import math
import random

from .profiles import reserve_bytes, prefill_seconds, decode_tps

MODELS = ('H', 'L')
POLICIES = ('all_h', 'all_l', 'random', 'length', 'queue_balanced')


def percentile(values, q):
    return sorted(values)[max(0, math.ceil(len(values)*q)-1)] if values else None


@dataclass
class Replica:
    model: str
    number: int
    profile: dict
    waiting: deque = field(default_factory=deque)
    active: list = field(default_factory=list)
    kv_used: float = 0.0
    kv_peak: float = 0.0
    phase: dict | None = None
    last_phase: str = 'decode'
    intervals: list = field(default_factory=list)
    max_active_observed: int = 0
    max_waiting_observed: int = 0


def _predicted_work(replica):
    """No actual output length, sampled EOS or true completion time is read here."""
    work = 0.0
    concurrent = max(1, len(replica.active))
    for row in list(replica.active)+list(replica.waiting):
        remaining_prefill = row['input_tokens']-row['prefilled']
        remaining_output = max(1.0, row['output_budget']/2-row['generated'])
        context = row['input_tokens']+row['generated']
        work += prefill_seconds(replica.profile, remaining_prefill, row['prefilled'])
        # Aggregate token work is shared, not multiplied per concurrent request.
        work += remaining_output/max(1e-12, decode_tps(replica.profile, concurrent, context))
    return work


def simulate(requests, profiles, layout, policy, *, max_active=16,
             prefill_chunk=2048, decode_quantum=32, drain_s=1800,
             seed=0, trace=False, strong_share=.5, length_threshold=4096):
    if policy not in POLICIES: raise ValueError('Unknown policy')
    if set(layout)!=set(MODELS) or set(profiles)!=set(MODELS): raise ValueError('Exactly H/L profiles and layout required')
    if any(type(layout[m]) is not int or layout[m]<0 for m in MODELS): raise ValueError('Invalid replica count')
    cards=sum(layout[m]*profiles[m]['gpus'] for m in MODELS)
    if not 0<cards<=48: raise ValueError('Allocation exceeds 48 physical H100 budget')
    if policy=='all_h' and not layout['H'] or policy=='all_l' and not layout['L']:
        raise ValueError('Fixed policy has no corresponding replica')
    if any(type(v) is not int or v<=0 for v in (max_active,prefill_chunk,decode_quantum)):
        raise ValueError('Scheduler bounds must be positive integers')
    if not 0<=strong_share<=1 or not math.isfinite(drain_s) or drain_s<0: raise ValueError('Invalid share/drain')
    if not requests: raise ValueError('Empty request stream')
    identifiers=[r['id'] for r in requests]
    if len(set(identifiers))!=len(identifiers): raise ValueError('Duplicate request IDs')
    for r in requests:
        if not math.isfinite(r['arrival']) or r['arrival']<0: raise ValueError('Invalid arrival')
        for k in ('input_tokens','output_tokens','output_budget'):
            if type(r[k]) is not int or r[k]<=0: raise ValueError('Token counts must be positive integers')
        if r['output_tokens']>r['output_budget']: raise ValueError('Hidden output exceeds visible request budget')
        if not math.isfinite(r['deadline_s']) or r['deadline_s']<=0: raise ValueError('Invalid deadline')
    if drain_s<max(r['deadline_s'] for r in requests):
        raise ValueError('Drain must extend beyond all request deadlines')
    arrivals=sorted(requests,key=lambda r:(r['arrival'],str(r['id'])))
    horizon=max(r['arrival'] for r in arrivals); cutoff=horizon+drain_s
    pools={m:[Replica(m,i,profiles[m]) for i in range(layout[m])] for m in MODELS}
    events=[]; serial=0; rows=[]; rng=random.Random(seed)
    h_count=0; decision_count=0; quota_forced=0; quota_infeasible=0

    def schedule(replica, now):
        nonlocal serial
        if replica.phase is not None: return
        # FIFO admission, full visible-budget state reservation, no backfilling.
        while replica.waiting and len(replica.active)<max_active:
            row=replica.waiting[0]
            if replica.kv_used+row['reserved_kv_bytes_per_rank']>replica.profile['kv_budget_bytes']+1e-7: break
            replica.waiting.popleft();replica.active.append(row)
            replica.kv_used+=row['reserved_kv_bytes_per_rank']
            replica.kv_peak=max(replica.kv_peak,replica.kv_used)
            replica.max_active_observed=max(replica.max_active_observed,len(replica.active))
            row['admitted']=now
        pending=[r for r in replica.active if r['prefilled']<r['input_tokens']]
        ready=[r for r in replica.active if r['prefilled']==r['input_tokens']]
        if pending and (replica.last_phase=='decode' or not ready):
            row=pending[0];amount=min(prefill_chunk,row['input_tokens']-row['prefilled'])
            duration=prefill_seconds(replica.profile,amount,row['prefilled'])
            if row['start_prefill'] is None:row['start_prefill']=now
            phase={'kind':'prefill','rows':[row],'amount':amount,'start':now,'end':now+duration}
        elif ready:
            amount=min(decode_quantum,min(r['_actual_output']-r['generated'] for r in ready))
            context=sum(r['input_tokens']+r['generated'] for r in ready)/len(ready)
            aggregate=decode_tps(replica.profile,len(ready),context)
            if not math.isfinite(aggregate) or aggregate<=0: raise ValueError('Invalid aggregate decode throughput')
            per_sequence=aggregate/len(ready);duration=amount/per_sequence
            phase={'kind':'decode','rows':list(ready),'amount':amount,'rate_per_sequence':per_sequence,'start':now,'end':now+duration}
            # Timestamp the first token within this phase, not at quantum completion.
            for row in ready:
                if row['first_token'] is None:row['first_token']=now+1/per_sequence
        else:
            if replica.active: raise AssertionError('Unserviceable active request')
            return
        if not math.isfinite(duration) or duration<=0:raise ValueError('Invalid phase duration')
        replica.phase=phase;replica.intervals.append((now,phase['end'],phase['kind']))
        serial+=1;heapq.heappush(events,(phase['end'],serial,replica))

    def advance(now):
        while events and events[0][0]<=now:
            end,_,replica=heapq.heappop(events);phase=replica.phase
            if phase is None or abs(phase['end']-end)>1e-7:raise AssertionError('Stale phase event')
            if phase['kind']=='prefill':phase['rows'][0]['prefilled']+=phase['amount']
            else:
                for row in phase['rows']:
                    row['generated']+=phase['amount']
                    if row['generated']==row['_actual_output']:
                        row['completion']=end;row['status']='complete'
                        replica.active.remove(row);replica.kv_used-=row['reserved_kv_bytes_per_rank']
                if abs(replica.kv_used)<1e-6:replica.kv_used=0.0
            replica.last_phase=phase['kind'];replica.phase=None
            schedule(replica,end)

    for request in arrivals:
        now=request['arrival'];advance(now)
        reservations={m:reserve_bytes(profiles[m],request['input_tokens'],request['output_budget']) for m in MODELS}
        eligible=[m for m in MODELS if pools[m] and reservations[m]<=profiles[m]['kv_budget_bytes']+1e-7 and
                  request['input_tokens']+request['output_budget']<=profiles[m].get('max_context_tokens',float('inf'))]
        if policy=='all_h':eligible=[m for m in eligible if m=='H']
        elif policy=='all_l':eligible=[m for m in eligible if m=='L']
        row={'id':request['id'],'arrival':now,'task':request['task'],'input_tokens':request['input_tokens'],
             'output_budget':request['output_budget'],'deadline_s':request['deadline_s'],
             'status':'pending','model':None,'replica':None,'prefilled':0,'generated':0,'admitted':None,
             'start_prefill':None,'first_token':None,'completion':None,'reserved_kv_bytes_per_rank':None,
             '_actual_output':request['output_tokens']}
        rows.append(row)
        if not eligible:
            row['status']='rejected';row['rejection_reason']='request_cannot_fit_available_backend';continue
        candidate_replicas={m:min(pools[m],key=lambda r:(_predicted_work(r),r.number)) for m in eligible}
        if policy=='all_h':model='H'
        elif policy=='all_l':model='L'
        elif policy=='random':model='H' if rng.random()<strong_share else 'L'
        elif policy=='length':model='H' if request['input_tokens']>=length_threshold else 'L'
        else:model=min(eligible,key=lambda m:(_predicted_work(candidate_replicas[m]),m))
        if model not in eligible:model=eligible[0]
        if policy in ('random','length','queue_balanced'):
            next_n=decision_count+1;target=strong_share*next_n
            forced='H' if h_count<target-2 else 'L' if h_count+1>target+2 else None
            if forced is not None and forced!=model:
                if forced in eligible:model=forced;quota_forced+=1
                else:quota_infeasible+=1
        decision_count+=1;h_count+=model=='H'
        replica=candidate_replicas[model]
        row.update(model=model,replica=replica.number,reserved_kv_bytes_per_rank=reservations[model])
        replica.waiting.append(row);replica.max_waiting_observed=max(replica.max_waiting_observed,len(replica.waiting))
        schedule(replica,now)
    advance(horizon)
    complete_at_horizon=sum(r['status']=='complete' for r in rows)
    backlog=sum(r['status']=='pending' for r in rows)
    advance(cutoff)
    completed=[r for r in rows if r['status']=='complete'];rejected=[r for r in rows if r['status']=='rejected'];unfinished=[r for r in rows if r['status']=='pending']
    n=len(rows);all_resolved=not rejected and not unfinished
    e2e=[r['completion']-r['arrival'] for r in completed]
    waits=[r['start_prefill']-r['arrival'] for r in completed]
    ttft=[r['first_token']-r['arrival'] for r in completed]
    tpot=[(r['completion']-r['first_token'])/(r['_actual_output']-1) for r in completed if r['_actual_output']>1]
    within=[r for r in completed if r['completion']<=r['arrival']+r['deadline_s']]
    last_finish=max((r['completion'] for r in completed),default=None)
    busy_by_model={};busy_to_horizon={};phase_times={}
    for m in MODELS:
        intervals=[v for replica in pools[m] for v in replica.intervals]
        busy_by_model[m]=sum(max(0,min(cutoff,end)-start) for start,end,_ in intervals)
        busy_to_horizon[m]=sum(max(0,min(horizon,end)-start) for start,end,_ in intervals if start<horizon)
        phase_times[m]={kind:sum(max(0,min(cutoff,end)-start) for start,end,k in intervals if k==kind) for kind in ('prefill','decode')}
    gpu_busy=sum(busy_by_model[m]*profiles[m]['gpus'] for m in MODELS)
    metrics={'n':n,'completed':len(completed),'rejected':len(rejected),'unfinished':len(unfinished),
             'throughput_rps':complete_at_horizon/horizon if horizon>0 else None,
             'completion_throughput_rps':len(completed)/(last_finish-arrivals[0]['arrival']) if all_resolved and last_finish is not None and last_finish>arrivals[0]['arrival'] else None,
             'mean_wait_s':sum(waits)/n if all_resolved else None,
             'p95_e2e_s':percentile(e2e,.95) if all_resolved else None,
             'p95_ttft_s':percentile(ttft,.95) if all_resolved else None,
             'p95_tpot_s':percentile(tpot,.95) if all_resolved else None,
             'completed_p95_e2e_s':percentile(e2e,.95),
             'deadline_hit_rate':len(within)/n,'deadline_miss_rate':1-len(within)/n,
             'rejected_rate':len(rejected)/n,'unfinished_rate':len(unfinished)/n,
             'backlog_at_horizon':backlog,'clearance_s':max(0,last_finish-horizon) if all_resolved and last_finish is not None else None,
             'strong_fraction':h_count/decision_count if decision_count else None,
             'strong_fraction_all_arrivals':h_count/n,'allocated_gpus':cards,
             'gpu_busy_seconds':gpu_busy,'gpu_busy_seconds_per_request':gpu_busy/n,
             'quota_forced_decisions':quota_forced,'quota_infeasible_decisions':quota_infeasible,
             'horizon_s':horizon,'cutoff_s':cutoff,'last_completion_s':last_finish,'completed_at_horizon':complete_at_horizon}
    for m in MODELS:
        replicas=pools[m]
        metrics[f'kv_peak_{m}_bytes_per_rank']=max((r.kv_peak for r in replicas),default=0.0)
        metrics[f'utilization_{m}']=busy_to_horizon[m]/(len(replicas)*horizon) if replicas and horizon>0 else None
        metrics[f'busy_{m}_gpu_seconds']=busy_by_model[m]*profiles[m]['gpus']
        metrics[f'prefill_{m}_seconds']=phase_times[m]['prefill']
        metrics[f'decode_{m}_seconds']=phase_times[m]['decode']
        metrics[f'max_active_{m}']=max((r.max_active_observed for r in replicas),default=0)
        metrics[f'max_waiting_{m}']=max((r.max_waiting_observed for r in replicas),default=0)
    assert len(completed)+len(rejected)+len(unfinished)==n
    assert all(r.kv_used>=-1e-6 and r.kv_peak<=r.profile['kv_budget_bytes']+1e-6 for pool in pools.values() for r in pool)
    assert all(v is None or -1e-9<=v<=1+1e-9 for k,v in metrics.items() if k.startswith('utilization_'))
    assert all(r['completion']>=r['first_token']>=r['start_prefill']>=r['arrival'] for r in completed)
    output=[]
    if trace:
        for r in rows:
            clean={k:v for k,v in r.items() if not k.startswith('_')}
            clean['output_tokens']=r['_actual_output']
            # Expose observed progress at cutoff, not a future phase boundary.
            if r['status']=='pending':
                replica=pools[r['model']][r['replica']];phase=replica.phase
                if phase is not None and r in phase['rows']:
                    elapsed=max(0.0,min(cutoff,phase['end'])-phase['start'])
                    if phase['kind']=='decode':
                        clean['generated']+=min(phase['amount'],int(elapsed*phase['rate_per_sequence']+1e-9))
                    else:
                        clean['prefilled']+=min(phase['amount'],int(elapsed/(phase['end']-phase['start'])*phase['amount']+1e-9))
                if clean['first_token'] is not None and clean['first_token']>cutoff:clean['first_token']=None
            clean['wait_s']=r['start_prefill']-r['arrival'] if r['start_prefill'] is not None else None
            clean['e2e_s']=r['completion']-r['arrival'] if r['completion'] is not None else None
            output.append(clean)
    return {'metrics':metrics,'trace':output}

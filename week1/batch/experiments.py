"""Paired fixed-rate continuous-batching experiments; entirely CPU simulation."""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from copy import deepcopy
import csv
import hashlib
import itertools
import json
import math
import platform
from pathlib import Path
import statistics
import time

from week1.engine import simulate as legacy_simulate
from week1.experiments import confidence_interval, digest, request_statistics, write_json
from week1.profiles import validate_memory
from week1.workload import generate, MIXES, TASKS, OUTPUT_MEANS, median_input
from .service import default_profiles

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
POLICIES=('all_h','all_l','random','length','queue_balanced')
MIXED=('random','length','queue_balanced')
RATES=(2.,6.,10.)
MAIN_SEEDS=(1101,1102,1103)
SENS_SEEDS=(1201,1202,1203)
DEFAULT_LAYOUT={'H':8,'L':16}


def source_hashes():
    names=('week1/profiles.py','week1/workload.py','week1/engine.py','week1/experiments.py',
           'week1/batch/service.py','week1/batch/engine.py','week1/batch/experiments.py')
    return {name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in names}


def specifications():
    specs=[]
    def add(section,axis,value,mix,rate,**kw):
        s=dict(section=section,axis=axis,value=str(value),mix=mix,rate_rps=float(rate),
               window_s=120. if section in ('main','comparison') else 60.,
               max_num_seqs=16,max_num_batched_tokens=2048,kv_policy='incremental',
               overlap=0.,block_size=16,drain_s=1800.,strong_share=.5,output_budget=8192,
               output_scale=1.,tail_sigma=.7,deadline_s=120.,profile_changes={},
               engine='continuous',policies=POLICIES if section in ('main','comparison') else MIXED)
        s.update(kw)
        s['scenario']=f'{section}__{axis}={value}__{mix}__rps={rate:g}'
        specs.append(s)
    for mix,rate in itertools.product(MIXES,RATES):add('main','baseline','continuous',mix,rate)
    for cap,rate in itertools.product((8,16,32),(6.,10.)):add('sensitivity','max_num_seqs',cap,'production',rate,max_num_seqs=cap)
    for budget,rate in itertools.product((512,2048,8192),(6.,10.)):add('sensitivity','max_num_batched_tokens',budget,'production',rate,max_num_batched_tokens=budget)
    for kv,rate in itertools.product(('reserved','incremental'),(6.,10.)):add('sensitivity','kv_policy',kv,'production',rate,kv_policy=kv)
    for overlap,rate in itertools.product((0.,.5,1.),(6.,10.)):add('sensitivity','overlap',overlap,'production',rate,overlap=overlap)
    for model,phase,scale in itertools.product(('H','L'),('prefill','decode'),(.5,2.)):
        add('sensitivity','stage_speed',f'{model}_{phase}_{scale:g}','production',10.,
            policies=('random','queue_balanced'),profile_changes={model:{phase+'_scale':scale}})
    for mix,rate in itertools.product(('production','doc_heavy'),(6.,10.)):
        add('comparison','legacy','legacy_reserved',mix,rate,engine='legacy',kv_policy='reserved')
        add('comparison','legacy','continuous_reserved',mix,rate,kv_policy='reserved')
    assert len({s['scenario'] for s in specs})==len(specs)
    return specs


def requests_for(spec, seed):
    """Poisson arrivals over a fixed wall-clock window, without a request-count cap."""
    n=max(64,math.ceil(spec['rate_rps']*spec['window_s']*1.6+64))
    while True:
        requests=generate(spec['mix'],seed,spec['rate_rps'],n=n,
            output_scale=spec['output_scale'],tail_sigma=spec['tail_sigma'],
            output_budget=spec['output_budget'],deadline_s=spec['deadline_s'])
        if requests[-1]['arrival']>spec['window_s']:break
        n*=2
    requests=[r for r in requests if r['arrival']<=spec['window_s']]
    if not requests:raise ValueError('Window has zero arrivals; choose a longer test window')
    return requests


def actual_specs(quick=False):
    specs=specifications()
    if quick:
        for s in specs:s['window_s']=min(s['window_s'],6.)
    return specs


def paired_seed(spec, seed, base):
    from .engine import simulate
    profiles=deepcopy(base)
    for model,changes in spec['profile_changes'].items():profiles[model].update(changes)
    for p in profiles.values():validate_memory(p)
    requests=requests_for(spec,seed)
    stats=request_statistics(requests)
    content_hash=digest(requests)
    rows=[];traces={}
    for policy in spec['policies']:
        layout={'H':12,'L':0} if policy=='all_h' else {'H':0,'L':48} if policy=='all_l' else DEFAULT_LAYOUT
        assert sum(layout[m]*profiles[m]['gpus'] for m in layout)==48
        keep=(spec['section']=='main' and spec['mix']=='production' and spec['rate_rps']==10 and seed==MAIN_SEEDS[0])
        if spec['engine']=='legacy':
            # Legacy stops arrivals at the last arrival. Extend drain to the SAME
            # absolute cutoff, then reconstruct requested-window cohort metrics.
            extra=spec['window_s']-requests[-1]['arrival']
            result=legacy_simulate(requests,profiles,layout,policy,max_active=spec['max_num_seqs'],
                prefill_chunk=spec['max_num_batched_tokens'],decode_quantum=32,
                drain_s=spec['drain_s']+extra,seed=seed+10000,trace=True,
                strong_share=spec['strong_share'],length_threshold=median_input(spec['mix'],spec['tail_sigma']))
            metrics=result['metrics'];trace=result['trace'];window=spec['window_s']
            done=sum(r['completion'] is not None and r['completion']<=window for r in trace)
            remaining=[r for r in trace if r['status']!='rejected' and (r['completion'] is None or r['completion']>window)]
            metrics.update(throughput_rps=done/window,completed_at_horizon=done,
                backlog_at_horizon=len(remaining),horizon_s=window,cutoff_s=window+spec['drain_s'],
                waiting_at_horizon=sum(r['admitted'] is None or r['admitted']>window for r in remaining),
                running_at_horizon=sum(r['admitted'] is not None and r['admitted']<=window for r in remaining))
            if not metrics['rejected'] and not metrics['unfinished']:
                metrics['clearance_s']=max(0,metrics['last_completion_s']-window)
            # Legacy utilization was over the original arrival horizon; do not
            # relabel it as a window-aligned measurement.
            metrics['utilization_H']=None;metrics['utilization_L']=None
        else:
            result=simulate(requests,profiles,layout,policy,max_num_seqs=spec['max_num_seqs'],
                max_num_batched_tokens=spec['max_num_batched_tokens'],kv_policy=spec['kv_policy'],
                block_size=spec['block_size'],overlap=spec['overlap'],drain_s=spec['drain_s'],
                seed=seed+10000,trace=keep,strong_share=spec['strong_share'],
                length_threshold=median_input(spec['mix'],spec['tail_sigma']),observation_s=spec['window_s'])
            metrics=result['metrics']
        settings={k:v for k,v in spec.items() if k!='policies'}
        rows.append({**settings,'seed':seed,'policy':policy,'layout':layout,
                     'request_trace_sha256':content_hash,'request_stats':stats,'metrics':metrics})
        if keep:traces[policy]={'requests':requests,'trace':result['trace'],'batch_trace':result.get('batch_trace',[])}
    return rows,traces


def aggregate(runs):
    groups={}
    for r in runs:groups.setdefault((r['scenario'],r['policy']),[]).append(r)
    out=[]
    for _,group in sorted(groups.items()):
        first=group[0]
        settings=lambda r:{k:v for k,v in r.items() if k not in ('seed','metrics','request_trace_sha256','request_stats')}
        if any(settings(r)!=settings(first) for r in group):
            raise ValueError('Cannot aggregate different settings under one scenario/policy')
        if len({r['seed'] for r in group})!=len(group):
            raise ValueError('Duplicate seed in one scenario/policy')
        row={k:v for k,v in first.items() if k not in ('seed','metrics','request_trace_sha256','request_stats')}
        row['replicates']=len(group);row['metrics']={};row['request_stats']={}
        for key in sorted(set().union(*(r['metrics'] for r in group))):
            values=[r['metrics'].get(key) for r in group]
            valid=[v for v in values if isinstance(v,(int,float)) and not isinstance(v,bool)]
            # Never replace a missing/censored group by its successful subset.
            complete=len(valid)==len(group)
            row['metrics'][key]={'mean':statistics.mean(valid) if complete else None,
                'ci95':confidence_interval(valid) if complete else None,'valid_replicates':len(valid)}
        for key in first['request_stats']:
            v=[r['request_stats'][key] for r in group]
            row['request_stats'][key]={'mean':statistics.mean(v),'ci95':confidence_interval(v)}
        out.append(row)
    return out


def validate(runs):
    paired={}
    for r in runs:
        m=r['metrics'];n=m['n']
        assert m['completed']+m['rejected']+m['unfinished']==n
        assert m['allocated_gpus']==48
        assert m['horizon_s']==r['window_s']
        assert 0<=m['deadline_hit_rate']<=1
        if m['strong_fraction'] is None:
            assert m['rejected']==n
        else:
            assert 0<=m['strong_fraction']<=1
        if m['rejected'] or m['unfinished']:assert m['p95_e2e_s'] is None
        paired.setdefault((r['mix'],r['rate_rps'],r['window_s'],r['seed'],r['output_budget'],r['output_scale'],r['tail_sigma'],r['deadline_s']),set()).add(r['request_trace_sha256'])
        if r['engine']=='continuous':
            for model in ('H','L'):
                assert m[f'max_scheduled_batch_{model}']<=r['max_num_seqs']
                assert m[f'max_step_tokens_{model}']<=r['max_num_batched_tokens']
    assert all(len(h)==1 for h in paired.values()),'Shared controls must reuse identical request content and arrival times'


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--workers',type=int,default=2)
    parser.add_argument('--quick',action='store_true')
    parser.add_argument('--resume',action='store_true')
    args=parser.parse_args()
    if args.workers<1:parser.error('workers must be positive')
    output=args.output or HERE/('results-quick' if args.quick else 'results')
    output.mkdir(parents=True,exist_ok=True)
    specs=actual_specs(args.quick);base=default_profiles()
    seeds_main=MAIN_SEEDS[:1] if args.quick else MAIN_SEEDS
    seeds_sens=SENS_SEEDS[:1] if args.quick else SENS_SEEDS
    tasklist=[(spec,seed,base) for spec in specs for seed in (seeds_sens if spec['section']=='sensitivity' else seeds_main)]
    code=source_hashes()
    snapshot={'source':'vllm_style_simulation_not_hardware_measurement','schema_version':1,
        'quick':args.quick,'gpu_budget':48,'hardware':'H100 SXM80GB','profiles':base,
        'layouts':{'mixed':DEFAULT_LAYOUT,'all_h':{'H':12,'L':0},'all_l':{'H':0,'L':48}},
        'specifications':specs,'main_seeds':seeds_main,'sensitivity_seeds':seeds_sens,
        'task_input_means':TASKS,'task_output_means':OUTPUT_MEANS,'mixes':MIXES,
        'arrival_mode':'fixed-rate Poisson within fixed window; no request-count truncation',
        'model_quality':None,'api_calls':0,'execution':{'workers':args.workers,'python':platform.python_version()},'planned_policy_runs':sum(len(t[0]['policies']) for t in tasklist)}
    fingerprint=digest({'config':snapshot,'code':code})
    checkpoint=output/'checkpoint.jsonl';records={}
    if args.resume and checkpoint.exists():
        for line in checkpoint.read_text().splitlines():
            item=json.loads(line)
            if item['fingerprint']!=fingerprint:raise SystemExit('Cannot resume: code/config changed; use a fresh output directory')
            records[(item['scenario'],item['seed'])]=item['rows']
    elif checkpoint.exists():
        raise SystemExit('Output contains checkpoint; use --resume or --output with a fresh directory')
    write_json(output/'config_snapshot.json',snapshot)
    pending=[t for t in tasklist if (t[0]['scenario'],t[1]) not in records]
    print(f"{snapshot['planned_policy_runs']} policy-runs; {len(tasklist)} seed-scenarios; remaining={len(pending)}; no GPU/API calls",flush=True)
    started=time.time()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures={pool.submit(paired_seed,*task):task for task in pending}
        for future in as_completed(futures):
            spec,seed,_=futures[future];rows,traces=future.result()
            key=(spec['scenario'],seed);records[key]=rows
            with checkpoint.open('a') as f:
                f.write(json.dumps({'fingerprint':fingerprint,'scenario':spec['scenario'],'seed':seed,'rows':rows},ensure_ascii=False,allow_nan=False)+'\n');f.flush()
            for policy,trace in traces.items():write_json(output/'traces'/f'production_rps10_seed{seed}_{policy}.json',trace)
            write_json(output/'progress.json',{'seed_scenarios_completed':len(records),'seed_scenarios_total':len(tasklist),
                'policy_runs_completed':sum(len(v) for v in records.values()),'policy_runs_total':snapshot['planned_policy_runs'],
                'elapsed_seconds_this_invocation':round(time.time()-started,2),'last_scenario':spec['scenario'],'last_seed':seed})
            if len(records)%5==0 or len(records)==len(tasklist):
                print(f'{len(records)}/{len(tasklist)} seed-scenarios; {sum(len(v) for v in records.values())} policy-runs; {time.time()-started:.1f}s',flush=True)
    runs=[r for spec,seed,_ in tasklist for r in records[(spec['scenario'],seed)]]
    validate(runs)
    summary={'source':snapshot['source'],'quick':args.quick,'rows':aggregate(runs),
        'main_policy_runs':sum(r['section']=='main' for r in runs),
        'sensitivity_policy_runs':sum(r['section']=='sensitivity' for r in runs),
        'comparison_policy_runs':sum(r['section']=='comparison' for r in runs),
        'policy_runs':len(runs),'simulated_request_executions':sum(r['metrics']['n'] for r in runs),
        'notes':['Same request content and arrivals per controlled case; requested observation windows fixed across rates.',
                 'Every model pool allocation uses exactly48H100; TP4 replicas each share a single scheduler.',
                 'Main uses incremental state with counted recomputation; reserved state is a conservative control.',
                 'No quality labels; prescribed Hshare is a diagnostic constraint, not equal quality. Quota overrides remain observable.',
                 'Mixed-step time remains an inherited performance proxy; overlap and separate stage-speed variations are hypotheses.',
                 'Legacy/version comparison includes first-token accounting and scheduler changes; reserved-to-reserved controls isolate KV policy.',
                 'P95 means and confidence intervals average per-seed percentiles; missing/censored seeds remain missing, not successful-only.']}
    write_json(output/'runs.json',runs);write_json(output/'summary.json',summary)
    scalar_settings=('section','axis','value','scenario','mix','rate_rps','window_s','engine','policy','max_num_seqs','max_num_batched_tokens','kv_policy','overlap','replicates')
    metrics=sorted(set().union(*(r['metrics'] for r in summary['rows'])))
    with (output/'summary.csv').open('w',newline='',encoding='utf-8-sig') as f:
        fields=list(scalar_settings)+[k+suffix for k in metrics for suffix in ('_mean','_ci95','_valid_replicates')]
        writer=csv.DictWriter(f,fields,lineterminator='\n');writer.writeheader()
        for r in summary['rows']:
            flat={k:r[k] for k in scalar_settings}
            for k in metrics:
                v=r['metrics'].get(k,{})
                for suffix in ('mean','ci95','valid_replicates'):flat[k+'_'+suffix]=json.dumps(v[suffix]) if suffix=='ci95' and v.get(suffix) is not None else v.get(suffix)
            writer.writerow(flat)
    manifest={'schema_version':1,'source':snapshot['source'],'quick':args.quick,'code_sha256':code,
        'config_fingerprint':fingerprint,'api_calls':0,'policy_runs':len(runs),
        'elapsed_seconds_this_invocation':round(time.time()-started,2),
        'data_sha256':{str(p.relative_to(output)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in [output/'config_snapshot.json',output/'runs.json',output/'summary.json',output/'summary.csv',*sorted((output/'traces').glob('*.json'))]}}
    write_json(output/'manifest.json',manifest)
    print(f'Finished {len(runs)} runs; results={output}',flush=True)

if __name__=='__main__':main()

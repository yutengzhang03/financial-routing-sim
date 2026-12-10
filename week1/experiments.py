"""Week-1 finite-cohort H100 experiments; no LLM/API/GPU execution.

C_ref is derived once from the *modeled* strong replica and kept fixed for every
scenario. It is not a hardware specification or a measured production capacity.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
import csv
import hashlib
import itertools
import json
import math
from pathlib import Path
import statistics
import time

from .engine import simulate, percentile
from .profiles import default_profiles, memory_fit_options, validate_memory
from .workload import TASKS, MIXES, OUTPUT_MEANS, generate, make_reference_jobs, median_input

HERE = Path(__file__).resolve().parent
MAIN_LOADS = (.3, .6, .9, 1.2, 1.5)
SENS_LOADS = (.6, 1.0, 1.4)
MAIN_SEEDS = tuple(range(100,105))
SENS_SEEDS = tuple(range(200,203))
POLICIES = ('all_h','all_l','random','length','queue_balanced')
MIXED_POLICIES = ('random','length','queue_balanced')
LAYOUTS = {'H6L24':{'H':6,'L':24},'H8L16':{'H':8,'L':16},'H10L8':{'H':10,'L':8}}
REFERENCE_SEEDS = (9000,9002,9003)


def write_json(path, value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix(path.suffix+'.part')
    temporary.write_text(json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+'\n')
    temporary.replace(path)


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


def derive_reference(profiles):
    """Middle60% completion slope of a saturated finite single-H cohort."""
    samples=[]
    for seed in REFERENCE_SEEDS:
        requests=make_reference_jobs(seed=seed,n=384,mix='production')
        result=simulate(requests,profiles,{'H':1,'L':0},'all_h',max_active=16,
                        prefill_chunk=2048,decode_quantum=32,drain_s=1e6,
                        seed=seed+10000,trace=True)
        if result['metrics']['completed']!=len(requests):
            raise ValueError('Reference workload failed to complete; cannot derive capacity')
        times=sorted(row['completion'] for row in result['trace'])
        low=math.floor(.2*len(times));high=math.ceil(.8*len(times))-1
        duration=times[high]-times[low]
        if duration<=0:raise ValueError('Invalid reference completion interval')
        rate=(high-low)/duration
        samples.append({'seed':seed,'n':len(requests),'middle_start_index':low,'middle_end_index':high,
                        'middle_start_s':times[low],'middle_end_s':times[high],
                        'single_H_rps':rate,'request_trace_sha256':digest(requests),
                        'rejected':result['metrics']['rejected'],'unfinished':result['metrics']['unfinished']})
    single=statistics.mean(s['single_H_rps'] for s in samples)
    return {'single_H_rps':single,'full_H_rps':single*12,'full_H_replicas':12,
            'samples':samples,'seeds':list(REFERENCE_SEEDS),
            'method':'Mean of middle20%-80% completion slopes from three modeled single-H saturated384-request production cohorts; multiplied by12 for48H100 reference.',
            'status':'derived from estimated service model, NOT observed hardware/production throughput',
            'fixed_across_scenarios':True}


def specifications():
    result=[]
    def add(section,axis,value,mix,load,**changes):
        spec={'section':section,'axis':axis,'value':value,'mix':mix,'load':load,
              'layout_id':'H8L16','max_active':16,'prefill_chunk':2048,'decode_quantum':32,
              'output_scale':1.0,'output_budget':8192,'tail_sigma':.7,'strong_share':.5,
              'deadline_s':120.0,'drain_s':1800.0,'profile_changes':{},'n_override':None}
        spec.update(changes)
        spec['scenario']=f'{section}__{axis}={value}__{mix}__load={load:g}'
        result.append(spec)
    for mix,load in itertools.product(MIXES,MAIN_LOADS):add('main','baseline','base',mix,load)
    for layout,load in itertools.product(LAYOUTS,SENS_LOADS):add('sensitivity','allocation',layout,'production',load,layout_id=layout)
    for active,load in itertools.product((8,16,32),SENS_LOADS):add('sensitivity','concurrency',active,'production',load,max_active=active)
    for scale,mix,load in itertools.product((.25,1.,4.),MIXES,SENS_LOADS):
        add('sensitivity','output_scale',scale,mix,load,output_scale=scale,output_budget=32768 if scale==4 else 8192)
    variants={
        'H_speed_0.5':{'H':{'speed_scale':.5}},'H_speed_2':{'H':{'speed_scale':2.0}},
        'L_speed_0.5':{'L':{'speed_scale':.5}},'L_speed_2':{'L':{'speed_scale':2.0}},
        'KV_state_0.5':{'H':{'kv_scale':.5},'L':{'kv_scale':.5}},
        'KV_state_2':{'H':{'kv_scale':2.0},'L':{'kv_scale':2.0}},
    }
    for variant,load in itertools.product(variants,SENS_LOADS):
        add('sensitivity','profile_uncertainty',variant,'production',load,profile_changes=variants[variant])
    for share,load in itertools.product((.25,.5,.75),SENS_LOADS):add('sensitivity','strong_share',share,'production',load,strong_share=share)
    for sigma,load in itertools.product((0.,.7,1.1),SENS_LOADS):add('sensitivity','input_sigma',sigma,'production',load,tail_sigma=sigma)
    for chunk,load in itertools.product((512,2048,8192),SENS_LOADS):
        add('sensitivity','prefill_chunk',chunk,'production',load,prefill_chunk=chunk)
    for quantum,load in itertools.product((8,32,128),SENS_LOADS):
        add('sensitivity','decode_quantum',quantum,'production',load,decode_quantum=quantum)
    for cohort_n,load in itertools.product((800,3200),(1.2,1.5)):
        add('sensitivity','cohort_n',cohort_n,'production',load,n_override=cohort_n)
    assert len({s['scenario'] for s in result})==len(result)
    return result


def policies_for(spec):
    return POLICIES if spec['section']=='main' or spec['axis']=='cohort_n' else MIXED_POLICIES


def cohort_size(spec, quick=False):
    """Quick mode preserves the 4x cohort contrast at one fifth the arrivals."""
    if spec['n_override'] is not None:
        return max(1,round(spec['n_override']*(.2 if quick else 1)))
    return (160 if quick else 800) if spec['section']=='main' else (120 if quick else 400)


def profiles_for(spec, base):
    profiles=deepcopy(base)
    for model,changes in spec['profile_changes'].items():profiles[model].update(changes)
    for p in profiles.values():validate_memory(p)
    return profiles


def request_statistics(requests):
    inputs=[r['input_tokens'] for r in requests];outputs=[r['output_tokens'] for r in requests]
    return {'input_mean_tokens':statistics.mean(inputs),'input_p50_tokens':statistics.median(inputs),
            'input_p95_tokens':percentile(inputs,.95),'output_mean_tokens':statistics.mean(outputs),
            'output_p50_tokens':statistics.median(outputs),'output_p95_tokens':percentile(outputs,.95),
            'input_cap_count':sum(r['truncated_input'] for r in requests),
            'output_cap_count':sum(r['capped_output'] for r in requests),
            'input_cap_rate':sum(r['truncated_input'] for r in requests)/len(requests),
            'output_cap_rate':sum(r['capped_output'] for r in requests)/len(requests),
            'total_demanded_input_tokens':sum(inputs),'total_demanded_output_tokens':sum(outputs)}


def one_scenario_seed(arguments):
    spec,seed,n,capacity,base=arguments
    profiles=profiles_for(spec,base)
    rate=capacity*spec['load']
    requests=generate(spec['mix'],seed,rate,n=n,output_scale=spec['output_scale'],
                      tail_sigma=spec['tail_sigma'],output_budget=spec['output_budget'],deadline_s=spec['deadline_s'])
    request_hash=digest(requests);stats=request_statistics(requests)
    rows=[];traces={}
    policies=policies_for(spec)
    for policy in policies:
        layout=({'H':12,'L':0} if policy=='all_h' else {'H':0,'L':48} if policy=='all_l' else LAYOUTS[spec['layout_id']])
        assert sum(layout[m]*profiles[m]['gpus'] for m in ('H','L'))==48
        keep=spec['section']=='main' and spec['mix']=='production' and spec['load']==1.2 and seed==100
        result=simulate(requests,profiles,layout,policy,max_active=spec['max_active'],
                        prefill_chunk=spec['prefill_chunk'],decode_quantum=spec['decode_quantum'],
                        drain_s=spec['drain_s'],seed=seed+10000,trace=keep,
                        strong_share=spec['strong_share'],length_threshold=median_input(spec['mix'],spec['tail_sigma']))
        rows.append({**{k:spec[k] for k in ('section','scenario','axis','value','mix','load','layout_id','max_active','prefill_chunk','decode_quantum','output_scale','output_budget','tail_sigma','strong_share','deadline_s','drain_s','n_override')},
                     'seed':seed,'policy':policy,'layout':layout,'rate_rps':rate,'cohort_n':n,
                     'length_threshold_tokens':median_input(spec['mix'],spec['tail_sigma']),
                     'request_trace_sha256':request_hash,'request_stats':stats,
                     **result['metrics']})
        if keep:traces[policy]=result['trace']
    return rows,traces


def confidence_interval(values):
    n=len(values);mean=statistics.mean(values)
    if n<2:return None
    critical={2:12.706,3:4.303,4:3.182,5:2.776,6:2.571,7:2.447,8:2.365,9:2.306,10:2.262}.get(n,1.96 if n>=30 else 2.262)
    margin=critical*statistics.stdev(values)/math.sqrt(n)
    return [mean-margin,mean+margin]


def aggregate(runs):
    groups={}
    excluded={'section','scenario','axis','value','mix','load','layout_id','max_active','prefill_chunk','decode_quantum','output_scale','output_budget','tail_sigma','strong_share','deadline_s','drain_s','n_override','cohort_n','seed','policy','layout','rate_rps','length_threshold_tokens','request_trace_sha256','request_stats'}
    for row in runs:groups.setdefault((row['section'],row['scenario'],row['policy'],row['cohort_n']),[]).append(row)
    result=[]
    for identity,group in groups.items():
        row={k:group[0][k] for k in ('section','scenario','axis','value','mix','load','policy','layout','layout_id','max_active','prefill_chunk','decode_quantum','output_scale','output_budget','tail_sigma','strong_share','deadline_s','drain_s','n_override','cohort_n','rate_rps','length_threshold_tokens')}
        row['replicates']=len(group)
        metrics=[k for k in group[0] if k not in excluded]
        for key in metrics:
            values=[g[key] for g in group if g[key] is not None]
            row[key+'_valid_replicates']=len(values)
            # Do not average away censored runs or undefined endpoints.
            row[key+'_mean']=statistics.mean(values) if len(values)==len(group) else None
            row[key+'_ci95']=confidence_interval(values) if len(values)==len(group) else None
        row['request_stats']={}
        for key in group[0]['request_stats']:
            values=[g['request_stats'][key] for g in group]
            row['request_stats'][key]={'mean':statistics.mean(values),'ci95':confidence_interval(values)}
        result.append(row)
    return result


def validate_run_records(runs):
    groups={}
    for r in runs:
        assert r['completed']+r['rejected']+r['unfinished']==r['n']
        assert r['cohort_n']==r['n']
        assert r['allocated_gpus']==48
        assert 0<=r['deadline_hit_rate']<=1
        if r['rejected'] or r['unfinished']:assert r['p95_e2e_s'] is None
        groups.setdefault((r['scenario'],r['seed'],r['cohort_n']),set()).add(r['request_trace_sha256'])
    assert all(len(v)==1 for v in groups.values()),'Paired policies must use the same request trace'


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--workers',type=int,default=2)
    parser.add_argument('--quick',action='store_true')
    args=parser.parse_args()
    if args.workers<1:parser.error('workers must be positive')
    output=args.output or HERE/('results-quick' if args.quick else 'results')
    output.mkdir(parents=True,exist_ok=True)
    base=default_profiles();started=time.time()
    ref=derive_reference(base)
    write_json(output/'memory_fit.json',{'profiles':{k:validate_memory(v) for k,v in base.items()},'options':memory_fit_options(),
               'note':'Per-rank memory arithmetic; does not establish kernel support or real deployment performance.'})
    specs=specifications()
    main_seeds=MAIN_SEEDS[:2] if args.quick else MAIN_SEEDS
    sens_seeds=SENS_SEEDS[:1] if args.quick else SENS_SEEDS
    snapshot={'schema_version':1,'source':'evidence_bounded_simulation','quick':args.quick,
              'physical_gpu':'H100 SXM 80GB','gpu_budget':48,'profiles':base,'task_input_means':TASKS,
              'task_output_proxy_means':OUTPUT_MEANS,'mixes':MIXES,'layouts':LAYOUTS,
              'reference_capacity':ref,'main_seeds':list(main_seeds),'sensitivity_seeds':list(sens_seeds),
              'main_n':160 if args.quick else 800,'sensitivity_n':120 if args.quick else 400,
              'quick_n_override_scale':.2 if args.quick else 1.0,
              'case_settings':[{'scenario':s['scenario'],'cohort_n':cohort_size(s,args.quick),
                                'n_override':s['n_override'],'policies':list(policies_for(s))} for s in specs],
              'specifications':specs,'quality_model':None,'api_calls':0}
    write_json(output/'config_snapshot.json',snapshot)
    print(f"Modeled C_ref={ref['full_H_rps']:.6f} req/s; source is estimated service model, not measurement.",flush=True)
    tasks=[(spec,seed,cohort_size(spec,args.quick),ref['full_H_rps'],base)
           for spec in specs for seed in (main_seeds if spec['section']=='main' else sens_seeds)]
    runs=[]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for index,(rows,traces) in enumerate(pool.map(one_scenario_seed,tasks),1):
            runs.extend(rows)
            for policy,trace in traces.items():write_json(output/'traces'/f"production_load1.2_seed100_{policy}.json",trace)
            write_json(output/'progress.json',{'completed_seed_scenarios':index,'total_seed_scenarios':len(tasks),'policy_runs':len(runs),'elapsed_seconds':round(time.time()-started,2)})
            if index%10==0 or index==len(tasks):print(f'Experiment {index}/{len(tasks)} seed-scenarios; {len(runs)} policy-runs',flush=True)
    validate_run_records(runs)
    rows=aggregate(runs)
    main_rows=[r for r in rows if r['section']=='main'];sensitivity_rows=[r for r in rows if r['section']=='sensitivity']
    summary={'schema_version':1,'source':'evidence_bounded_simulation','quick':args.quick,'reference_capacity':ref,
             'main_rows':main_rows,'sensitivity_rows':sensitivity_rows,'main_policy_runs':sum(r['section']=='main' for r in runs),
             'sensitivity_policy_runs':sum(r['section']=='sensitivity' for r in runs),
             'notes':['No real GPU or model API execution; source values, fitted service functions and scenario hypotheses are distinguished in evidence documents.',
                      'C_ref is derived once from base modeled production demand and kept fixed under every load, mix and service uncertainty case.',
                      'Single-turn finite arrival cohorts; paired policies share identical arrivals, so observation horizon changes with arrival rate and cohort size. Drain is1800s.',
                      'Sustained-cohort sensitivity compares800 and3200requests at1.2/1.5C_ref using all5policies; quick mode uses160/640 solely for mechanics checks.',
                      'Strong model share is a prescribed routing constraint, not an inferred quality guarantee. No model correctness labels or accuracy claims.',
                      'Input/output length quantiles are generated proxies; means anchor public paper or historical outputs, but dispersion and long-context outputs remain hypotheses.',
                      'Capped/truncated workload lengths are explicitly counted; model memory admission rejection remains in all-arrival denominators.',
                      'P95 means average per-seed percentiles. If any seed is censored/rejected, full-cohort latency mean/CI stays null; completed-only percentile is auxiliary.',
                      '95% Student-t intervals describe conditional seed variability; main has5seeds and sensitivity3. Quickmode has insufficient replication for conclusions.',
                      'Allocation, batching concurrency, prefill chunk, decode quantum, cohort size, output demand, service speed, KV reservation, strong share and input dispersion are varied; this is not every possible joint condition.',
                      'All standalone policies have48physicalH100s; mixed policies share the specified layout. No added GPUs or paid inference is hidden.']}
    write_json(output/'runs.json',runs);write_json(output/'summary.json',summary)
    fields=[]
    for row in rows:
        for key in row:
            if key not in fields and key!='request_stats' and not key.endswith('_ci95'):fields.append(key)
    with (output/'summary.csv').open('w',newline='',encoding='utf-8-sig') as f:
        writer=csv.DictWriter(f,fields,extrasaction='ignore');writer.writeheader()
        for row in rows:writer.writerow({k:json.dumps(v,sort_keys=True) if isinstance(v,dict) else v for k,v in row.items()})
    manifest={'schema_version':1,'source':'evidence_bounded_simulation','quick':args.quick,'main_policy_runs':summary['main_policy_runs'],
              'sensitivity_policy_runs':summary['sensitivity_policy_runs'],'elapsed_seconds':round(time.time()-started,2),'api_calls':0,
              'config_snapshot_sha256':hashlib.sha256((output/'config_snapshot.json').read_bytes()).hexdigest(),
              'code_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in HERE.glob('*.py')},
              'data_sha256':{name:hashlib.sha256((output/name).read_bytes()).hexdigest() for name in ['runs.json','summary.json','summary.csv','memory_fit.json']}}
    write_json(output/'manifest.json',manifest)
    print(f"Completed {len(runs)} policy-runs in {manifest['elapsed_seconds']}s → {output}",flush=True)


if __name__=='__main__':main()

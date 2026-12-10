"""Independently regenerate input hashes and verify persisted simulation artifacts."""
import argparse
import hashlib
import json
from pathlib import Path

from .experiments import aggregate, digest, validate_run_records
from .workload import generate


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results',type=Path,default=Path(__file__).parent/'results')
    args=parser.parse_args();root=args.results;code=Path(__file__).parent
    load=lambda name:json.loads((root/name).read_text())
    manifest=load('manifest.json');config=load('config_snapshot.json');summary=load('summary.json');runs=load('runs.json')
    assert config['api_calls']==manifest['api_calls']==0
    assert config['quality_model'] is None
    assert not any(x['quick'] for x in (manifest,config,summary))
    assert len(runs)==1326
    assert sum(r['section']=='main' for r in runs)==375
    validate_run_records(runs)
    for name,expected in manifest['code_sha256'].items():
        assert hashlib.sha256((code/name).read_bytes()).hexdigest()==expected,('code hash',name)
    for name,expected in manifest['data_sha256'].items():
        assert hashlib.sha256((root/name).read_bytes()).hexdigest()==expected,('data hash',name)
    assert hashlib.sha256((root/'config_snapshot.json').read_bytes()).hexdigest()==manifest['config_snapshot_sha256']
    for name,expected in manifest.get('report_generation',{}).get('artifact_sha256',{}).items():
        assert hashlib.sha256((root/name).read_bytes()).hexdigest()==expected,('report hash',name)
    rows=aggregate(runs)
    assert [r for r in rows if r['section']=='main']==summary['main_rows']
    assert [r for r in rows if r['section']=='sensitivity']==summary['sensitivity_rows']
    unique={}
    for r in runs:
        key=(r['scenario'],r['seed']);unique.setdefault(key,r)
        assert r['allocated_gpus']==48
        for model in ('H','L'):
            assert r[f'kv_peak_{model}_bytes_per_rank']<=config['profiles'][model]['kv_budget_bytes']+1e-5
            assert r[f'max_active_{model}']<=r['max_active']
        assert r['quota_infeasible_decisions']==0,'Review any new quota exceptions explicitly'
        if r['policy'] in ('random','length','queue_balanced'):
            assert abs(r['strong_fraction']*(r['n']-r['rejected'])-r['strong_share']*(r['n']-r['rejected']))<=2.000001
        if r['unfinished'] or r['rejected']:
            assert r['completion_throughput_rps'] is None
    for r in unique.values():
        jobs=generate(r['mix'],r['seed'],r['rate_rps'],n=r['cohort_n'],output_scale=r['output_scale'],tail_sigma=r['tail_sigma'],output_budget=r['output_budget'],deadline_s=r['deadline_s'])
        assert digest(jobs)==r['request_trace_sha256'],('regenerated request hash',r['scenario'],r['seed'])
    result={'status':'passed','policy_runs':len(runs),'main_runs':375,'sensitivity_runs':951,
            'regenerated_seed_scenarios':len(unique),'simulated_request_executions':sum(r['n'] for r in runs),
            'censored_runs':sum(bool(r['rejected'] or r['unfinished']) for r in runs),
            'checks':['code/data/report hashes','regenerated every input stream','exact48GPU budget','request conservation',
                      'KV/admission bounds','actual H share and quota exceptions','all-arrival censor semantics','recomputed aggregates',
                      'no model API or accuracy labels'],
            'audit_code_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    (root/'validation_audit.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':main()

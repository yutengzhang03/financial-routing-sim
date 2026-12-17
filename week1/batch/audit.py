"""Regenerate all arrival streams and audit persisted continuous-batch results."""
from __future__ import annotations
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from week1.experiments import digest, write_json
from .experiments import aggregate, requests_for, source_hashes, validate


def audit(directory):
    root=Path(directory)
    load=lambda name:json.loads((root/name).read_text())
    config=load('config_snapshot.json');manifest=load('manifest.json')
    runs=load('runs.json');summary=load('summary.json')
    assert not config['quick'] and not manifest['quick'] and not summary['quick']
    assert config['api_calls']==manifest['api_calls']==0
    assert config['model_quality'] is None
    assert len(runs)==config['planned_policy_runs']==manifest['policy_runs']==501
    assert manifest['code_sha256']==source_hashes()
    assert manifest['config_fingerprint']==digest({'config':config,'code':manifest['code_sha256']})
    for name,expected in manifest['data_sha256'].items():
        assert hashlib.sha256((root/name).read_bytes()).hexdigest()==expected,('data',name)
    validate(runs)
    assert aggregate(runs)==summary['rows']
    requests_by_key={}
    for r in runs:
        m=r['metrics']
        key=(r['scenario'],r['seed'])
        if key not in requests_by_key:requests_by_key[key]=requests_for(r,r['seed'])
        jobs=requests_by_key[key]
        assert digest(jobs)==r['request_trace_sha256']
        assert len(jobs)==m['n']
        assert all(j['arrival']<=r['window_s'] for j in jobs)
        assert m['cutoff_s']==r['window_s']+r['drain_s']
        assert m['backlog_at_horizon']==m['waiting_at_horizon']+m['running_at_horizon']
        assert m['completed_at_horizon']+m['backlog_at_horizon']+m['rejected']==m['n']
        if m['quota_infeasible_decisions']==0 and r['policy'] in ('random','length','queue_balanced'):
            accepted=m['n']-m['rejected']
            if accepted:assert abs(m['strong_fraction']*accepted-r['strong_share']*accepted)<=2.000001
        if m['unfinished'] or m['rejected']:
            assert m['p95_e2e_s'] is None and m['completion_throughput_rps'] is None
        if r['engine']=='continuous':
            assert m['generated_output_tokens']==m['output_tokens_H']+m['output_tokens_L']
            assert m['generated_output_tokens']<=sum(j['output_tokens'] for j in jobs)
            assert m['preemptions']==m['preemptions_H']+m['preemptions_L']
            assert m['recompute_tokens']==m['recompute_tokens_H']+m['recompute_tokens_L']
            assert m['post_preemption_prefill_tokens']==m['post_preemption_prefill_tokens_H']+m['post_preemption_prefill_tokens_L']
            assert m['recompute_tokens']<=m['post_preemption_prefill_tokens']<=m['prefill_tokens_H']+m['prefill_tokens_L']
            if m['completed']==m['n']:
                assert m['generated_output_tokens']==sum(j['output_tokens'] for j in jobs)
                assert m['prefill_tokens_H']+m['prefill_tokens_L']>=sum(j['input_tokens'] for j in jobs)
            for model in ('H','L'):
                assert m[f'kv_peak_{model}_bytes_per_rank']<=config['profiles'][model]['kv_budget_bytes']
                assert m[f'max_scheduled_batch_{model}']<=r['max_num_seqs']
                assert m[f'max_step_tokens_{model}']<=r['max_num_batched_tokens']
                if m[f'mean_decode_batch_{model}'] is not None:
                    assert 0<=m[f'mean_decode_batch_{model}']<=m[f'max_decode_batch_{model}']+1e-8
                    assert m[f'mean_decode_batch_{model}']<=m[f'mean_scheduled_batch_{model}']+1e-8
                if m[f'mean_decode_batch_window_{model}'] is not None:
                    assert 0<=m[f'mean_decode_batch_window_{model}']<=m[f'max_decode_batch_{model}']+1e-8
                    assert m[f'mean_decode_batch_window_{model}']<=m[f'mean_scheduled_batch_window_{model}']+1e-8
                u=m[f'utilization_{model}']
                if u is not None:assert -1e-8<=u<=1+1e-8
            if r['kv_policy']=='reserved':assert m['preemptions']==m['recompute_tokens']==0
    trace_count=0
    for path in sorted((root/'traces').glob('*.json')):
        item=json.loads(path.read_text());jobs={r['id']:r for r in item['requests']}
        trace=item['trace'];trace_count+=len(trace)
        for r in trace:
            assert r['generated']<=jobs[r['id']]['output_tokens']
            if r['completion'] is not None:
                assert r['completion']>=r['first_token']>=r['start_prefill']>=r['arrival']
                assert r['generated']==jobs[r['id']]['output_tokens']
        for s in item['batch_trace']:
            assert s['step_tokens']==sum(v['tokens'] for v in s['requests'])
            assert s['scheduled_batch']==len(s['requests'])
            assert len({v['id'] for v in s['requests']})==len(s['requests'])
            assert all(v['tokens']==1 for v in s['requests'] if v['kind']=='decode')
    report_checks=None
    if (root/'report_manifest.json').exists():
        report_checks=load('report_manifest.json')
        assert report_checks['report_source_sha256']==hashlib.sha256((Path(__file__).parent/'report.py').read_bytes()).hexdigest()
        for name,h in report_checks['input_sha256'].items():
            assert hashlib.sha256((root/name).read_bytes()).hexdigest()==h
        # Format owned by renderer; verify every declared digest whose path exists.
        for key in ('artifact_sha256','files','artifacts'):
            entries=report_checks.get(key,{})
            if isinstance(entries,dict):
                for name,h in entries.items():
                    if isinstance(h,str) and len(h)==64 and (root/name).is_file():
                        assert hashlib.sha256((root/name).read_bytes()).hexdigest()==h
    result={'status':'passed','policy_runs':len(runs),'seed_scenarios_regenerated':len(requests_by_key),
            'simulated_request_executions':sum(r['metrics']['n'] for r in runs),
            'traced_requests_checked':trace_count,
            'censored_policy_runs':sum(bool(r['metrics']['unfinished'] or r['metrics']['rejected']) for r in runs),
            'incremental_runs_with_preemption':sum(r['engine']=='continuous' and r['metrics']['preemptions']>0 for r in runs),
            'checks':['simulation source hashes','data hashes','all arrival streams regenerated','fixed observation/cutoff windows',
                      'aggregate regeneration','48GPU budget','sequence/token budget bounds','per-rank state bounds',
                      'output-token conservation','preemption/recompute accounting','censor and deadline denominators',
                      'Hshare quota exceptions','per-request timestamps','one token per decode step'],
            'audit_code_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    write_json(root/'validation_audit.json',result)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--results',type=Path,default=Path(__file__).parent/'results')
    args=p.parse_args();print(json.dumps(audit(args.results),ensure_ascii=False,indent=2))

if __name__=='__main__':main()

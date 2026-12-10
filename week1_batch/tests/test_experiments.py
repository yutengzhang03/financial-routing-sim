"""Experiment integrity checks independent of the fitted service curves."""
from copy import deepcopy
import statistics
import unittest
from unittest.mock import patch

from week1.experiments import digest
from week1_batch.experiments import (
    MAIN_SEEDS, SENS_SEEDS, DEFAULT_LAYOUT, actual_specs, aggregate,
    paired_seed, requests_for, specifications, validate,
)
from week1_batch.service import default_profiles


def specification():
    return deepcopy(next(s for s in specifications()
                         if s['section']=='main' and s['mix']=='production' and s['rate_rps']==6.))


def fake_metrics(requests, layout, window, **extra):
    n=len(requests)
    metrics=dict(n=n,completed=n,rejected=0,unfinished=0,allocated_gpus=layout['H']*4+layout['L'],
                 horizon_s=window,deadline_hit_rate=1.0,strong_fraction=.5,p95_e2e_s=1.,
                 max_scheduled_batch_H=1,max_scheduled_batch_L=1,max_step_tokens_H=1,max_step_tokens_L=1)
    metrics.update(extra)
    return metrics


def row(spec,seed=1101,policy='random',**extra):
    jobs=requests_for(spec,seed)
    settings={k:deepcopy(v) for k,v in spec.items() if k!='policies'}
    return {**settings,'seed':seed,'policy':policy,'layout':deepcopy(DEFAULT_LAYOUT),
            'request_trace_sha256':digest(jobs),'request_stats':{'input_mean_tokens':12.},
            'metrics':fake_metrics(jobs,DEFAULT_LAYOUT,spec['window_s'],**extra)}


class ExperimentTests(unittest.TestCase):
    def test_frozen_matrix_has_501_policy_runs_and_disjoint_seed_sets(self):
        specs=specifications()
        self.assertEqual(len(specs),47)
        counts={section:sum(len(s['policies'])*3 for s in specs if s['section']==section)
                for section in ('main','sensitivity','comparison')}
        self.assertEqual(counts,{'main':135,'sensitivity':246,'comparison':120})
        self.assertEqual(sum(counts.values()),501)
        self.assertFalse(set(MAIN_SEEDS)&set(SENS_SEEDS))
        self.assertEqual(len({s['scenario'] for s in specs}),len(specs))

    def test_quick_settings_and_profile_changes_cannot_mutate_full_configuration(self):
        before=specifications();quick=actual_specs(True)
        self.assertTrue(all(s['window_s']==6 for s in quick))
        quick[0]['profile_changes']['H']={'decode_scale':9}
        quick[0]['policies']=('all_l',)
        self.assertEqual(specifications(),before)
        self.assertTrue(all(s['window_s']>=60 for s in before))

    def test_fixed_window_has_no_count_cap_and_does_not_drop_boundary_arrival(self):
        s=specification();s.update(rate_rps=1.,window_s=1.)
        draws=[]
        def many_arrivals(mix,seed,rate,n,**kwargs):
            draws.append(n)
            return [{'arrival':(i+1)/1000} for i in range(n)]
        with patch('week1_batch.experiments.generate',side_effect=many_arrivals):
            requests=requests_for(s,11)
        self.assertGreater(len(draws),1)
        self.assertEqual(len(requests),1000)
        self.assertEqual(requests[-1]['arrival'],1.)
        self.assertGreater(draws[-1],len(requests))

    def test_window_generation_reproducibility_prefix_and_poisson_count(self):
        s=specification();s.update(rate_rps=2.,window_s=30.)
        a=requests_for(s,112)
        self.assertEqual(a,requests_for(s,112))
        self.assertTrue(all(0<r['arrival']<=30 for r in a))
        long=deepcopy(s);long['window_s']=60
        self.assertEqual(a,[r for r in requests_for(long,112) if r['arrival']<=30])
        counts=[len(requests_for(s,seed)) for seed in range(50,100)]
        # A deterministic broad sanity check: expected lambda*T=60, rather than
        # forcing every realization to have exactly60 arrivals.
        self.assertGreater(len(set(counts)),5)
        self.assertAlmostEqual(statistics.mean(counts),60,delta=6)

    def test_all_policies_receive_same_requests_and_48_gpu_budget_without_mutating_inputs(self):
        spec=specification();spec['window_s']=3.
        spec['profile_changes']={'H':{'prefill_scale':.5},'L':{'decode_scale':2.}}
        base=default_profiles();saved_base=deepcopy(base);saved_spec=deepcopy(spec)
        calls=[]
        def fake(requests,profiles,layout,policy,**kwargs):
            calls.append((deepcopy(requests),deepcopy(profiles),deepcopy(layout),policy,deepcopy(kwargs)))
            return {'metrics':fake_metrics(requests,layout,kwargs['observation_s']),'trace':[]}
        with patch('week1_batch.engine.simulate',side_effect=fake):
            runs,traces=paired_seed(spec,1102,base)
        self.assertEqual(base,saved_base);self.assertEqual(spec,saved_spec)
        self.assertEqual(len(calls),5);self.assertEqual(len(runs),5)
        self.assertEqual(len({digest(c[0]) for c in calls}),1)
        self.assertEqual(len({r['request_trace_sha256'] for r in runs}),1)
        for requests,profiles,layout,policy,kwargs in calls:
            self.assertEqual(layout['H']*4+layout['L'],48)
            self.assertEqual(profiles['H']['prefill_scale'],.5)
            self.assertEqual(profiles['L']['decode_scale'],2.)
            self.assertEqual(kwargs['observation_s'],3.)
        validate(runs)

    def test_legacy_and_continuous_reserved_controls_share_input_and_window(self):
        pairs={}
        for s in specifications():
            if s['section']=='comparison':pairs.setdefault((s['mix'],s['rate_rps']),[]).append(s)
        self.assertEqual(len(pairs),4)
        for pair in pairs.values():
            self.assertEqual(len(pair),2)
            self.assertEqual({s['engine'] for s in pair},{'legacy','continuous'})
            self.assertEqual({s['kv_policy'] for s in pair},{'reserved'})
            self.assertEqual(requests_for(pair[0],1101),requests_for(pair[1],1101))

    def test_censored_seed_remains_missing_in_full_cohort_summary(self):
        spec=specification();spec['window_s']=3
        a=row(spec,seed=1101);b=row(spec,seed=1102)
        b['metrics'].update(p95_e2e_s=None,unfinished=1,completed=b['metrics']['n']-1)
        result=aggregate([a,b])[0]
        self.assertIsNone(result['metrics']['p95_e2e_s']['mean'])
        self.assertIsNone(result['metrics']['p95_e2e_s']['ci95'])
        self.assertEqual(result['metrics']['p95_e2e_s']['valid_replicates'],1)
        self.assertEqual(result['replicates'],2)
        self.assertEqual(result['metrics']['unfinished']['mean'],.5)

    def test_validation_rejects_budget_count_or_pairing_corruption(self):
        s=specification();s['window_s']=3
        a=row(s);b=row(s,policy='length')
        validate([a,b])
        for key,value in [('allocated_gpus',49),('completed',a['metrics']['n']+1),
                          ('max_scheduled_batch_H',s['max_num_seqs']+1),
                          ('max_step_tokens_L',s['max_num_batched_tokens']+1)]:
            bad=deepcopy(a);bad['metrics'][key]=value
            with self.subTest(key=key),self.assertRaises(AssertionError):validate([bad])
        b['request_trace_sha256']='corrupt'
        with self.assertRaises(AssertionError):validate([a,b])

    def test_aggregation_rejects_different_settings_or_duplicate_seed(self):
        s=specification();s['window_s']=3
        a=row(s,seed=1101);b=row(s,seed=1102)
        b['window_s']=4
        with self.assertRaises(ValueError):aggregate([a,b])
        b=deepcopy(a)
        with self.assertRaises(ValueError):aggregate([a,b])

    def test_all_rejected_runs_allow_undefined_h_share_but_not_silent_missing_values(self):
        s=specification();s['window_s']=3
        a=row(s);n=a['metrics']['n']
        a['metrics'].update(completed=0,rejected=n,unfinished=0,strong_fraction=None,p95_e2e_s=None,deadline_hit_rate=0.)
        validate([a])
        a['metrics'].update(completed=1,rejected=n-1)
        with self.assertRaises(AssertionError):validate([a])

    def test_pairing_distinguishes_intentionally_different_output_distributions(self):
        s=specification();s['window_s']=3
        a=row(s);altered=deepcopy(s);altered['output_scale']=2.
        b=row(altered,policy='length')
        self.assertNotEqual(a['request_trace_sha256'],b['request_trace_sha256'])
        validate([a,b])

    def test_aggregation_does_not_hide_a_missing_engine_metric(self):
        s=specification();s['window_s']=3
        a=row(s,seed=1101);b=row(s,seed=1102)
        a['metrics']['recompute_tokens']=8
        r=aggregate([a,b])[0]
        self.assertEqual(r['metrics']['recompute_tokens'],{'mean':None,'ci95':None,'valid_replicates':1})


if __name__=='__main__':unittest.main()

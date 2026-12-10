"""Hand-computed phase timelines and invariant checks independent of fitted profiles."""
import copy
import unittest
from unittest.mock import patch

from week1.engine import simulate, _predicted_work, Replica


def profile(memory=1000):
    return {'H':{'gpus':4,'kv_budget_bytes':memory},'L':{'gpus':1,'kv_budget_bytes':memory}}


def job(identifier,arrival=0,inp=2,out=2,budget=2,deadline=20):
    return {'id':str(identifier),'arrival':float(arrival),'task':'financial_computation',
            'input_tokens':inp,'output_tokens':out,'output_budget':budget,'deadline_s':deadline}


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.stack=[]
        for name,fn in [('reserve_bytes',lambda p,i,o:i+o),
                        ('prefill_seconds',lambda p,n,c:float(n)),
                        ('decode_tps',lambda p,b,c:float(b))]:
            mock=patch('week1.engine.'+name,side_effect=fn);mock.start();self.addCleanup(mock.stop)

    def run_sim(self,jobs,**kwargs):
        defaults={'max_active':2,'prefill_chunk':2,'decode_quantum':1,'drain_s':1000,'trace':True}
        defaults.update(kwargs)
        return simulate(jobs,defaults.pop('profiles',profile()),defaults.pop('layout',{'H':1,'L':0}),defaults.pop('policy','all_h'),**defaults)

    def test_single_request_prefill_and_decode_are_serial(self):
        r=self.run_sim([job('a')]);x=r['trace'][0];m=r['metrics']
        self.assertEqual(x['start_prefill'],0);self.assertEqual(x['first_token'],3)
        self.assertEqual(x['completion'],4);self.assertEqual(m['gpu_busy_seconds'],16)
        self.assertEqual(m['prefill_H_seconds'],2);self.assertEqual(m['decode_H_seconds'],2)
        self.assertEqual(m['p95_tpot_s'],1)

    def test_prefill_of_new_sequence_pauses_existing_decode(self):
        r=self.run_sim([job('a'),job('b')]);a,b=r['trace']
        # A prefill0..2, A decode2..3, B prefill3..5, both decode5..6, B decode6..7.
        self.assertEqual([a['first_token'],a['completion'],b['start_prefill'],b['first_token'],b['completion']],[3,6,3,6,7])
        self.assertEqual(r['metrics']['gpu_busy_seconds'],28)
        self.assertEqual(r['metrics']['max_active_H'],2)

    def test_aggregate_decode_rate_is_shared_not_replicated(self):
        with patch('week1.engine.decode_tps',return_value=1.0):
            r=self.run_sim([job('a'),job('b')]);a,b=r['trace']
        # Two-stream phase5..7, each receives0.5token/s, then B7..8.
        self.assertEqual(a['completion'],7);self.assertEqual(b['first_token'],7);self.assertEqual(b['completion'],8)

    def test_fifo_when_active_slot_limit_is_one(self):
        r=self.run_sim([job('a'),job('b',arrival=.5)],max_active=1)
        a,b=r['trace'];self.assertEqual(a['completion'],4);self.assertEqual(b['start_prefill'],4)
        self.assertEqual(b['wait_s'],3.5);self.assertEqual(b['completion'],8)

    def test_kv_capacity_limits_admission_and_releases_on_completion(self):
        r=self.run_sim([job('a'),job('b')],profiles=profile(4),max_active=16)
        self.assertEqual(r['metrics']['max_active_H'],1)
        self.assertEqual(r['metrics']['kv_peak_H_bytes_per_rank'],4)
        self.assertEqual([x['completion'] for x in r['trace']],[4,8])

    def test_oversize_rejected_not_queued_forever(self):
        r=self.run_sim([job('a',inp=5,budget=2),job('b')],profiles=profile(4))
        self.assertEqual(r['metrics']['rejected'],1);self.assertEqual(r['metrics']['unfinished'],0)
        self.assertEqual(r['metrics']['completed'],1);self.assertEqual(r['metrics']['deadline_hit_rate'],.5)
        self.assertIsNone(r['metrics']['p95_e2e_s'])
        self.assertEqual(r['metrics']['completed_p95_e2e_s'],4)
        self.assertIsNone(r['metrics']['completion_throughput_rps'])

    def test_equal_time_completion_releases_replica_before_arrival(self):
        r=self.run_sim([job('a',inp=1,out=1,budget=1),job('b',arrival=2,inp=1,out=1,budget=1)],max_active=1)
        self.assertEqual(r['trace'][0]['completion'],2)
        self.assertEqual(r['trace'][1]['start_prefill'],2)
        self.assertEqual(r['trace'][1]['wait_s'],0)

    def test_finished_late_and_unfinished_remain_in_denominator(self):
        r=self.run_sim([job('a',out=100,budget=100,deadline=5)],drain_s=20)
        self.assertEqual(r['metrics']['unfinished'],1)
        self.assertEqual(r['metrics']['deadline_hit_rate'],0)
        self.assertEqual(r['metrics']['deadline_miss_rate'],1)
        self.assertIsNone(r['metrics']['p95_e2e_s'])
        self.assertEqual(r['metrics']['gpu_busy_seconds'],80)
        self.assertEqual(r['metrics']['backlog_at_horizon'],1)

    def test_completed_subset_cannot_publish_full_cohort_throughput(self):
        jobs=[job('a',inp=1,out=1,budget=1,deadline=5),
              job('b',arrival=1,inp=1,out=100,budget=100,deadline=5)]
        result=self.run_sim(jobs,max_active=1,drain_s=20)
        self.assertEqual(result['metrics']['completed'],1)
        self.assertEqual(result['metrics']['unfinished'],1)
        self.assertEqual(result['metrics']['last_completion_s'],2)
        self.assertIsNone(result['metrics']['completion_throughput_rps'])
        complete=self.run_sim(jobs,max_active=1,drain_s=200)
        self.assertEqual(complete['metrics']['completed'],2)
        self.assertAlmostEqual(complete['metrics']['completion_throughput_rps'],2/103)

    def test_censored_trace_reports_only_progress_before_cutoff(self):
        r=self.run_sim([job('a',out=100,budget=100,deadline=5)],decode_quantum=32,drain_s=20)
        self.assertEqual(r['trace'][0]['generated'],18)
        self.assertEqual(r['trace'][0]['first_token'],3)
        self.assertIsNone(r['trace'][0]['completion'])

    def test_first_token_single_output_has_no_tpot(self):
        r=self.run_sim([job('a',out=1,budget=1)])
        self.assertIsNone(r['metrics']['p95_tpot_s'])
        self.assertEqual(r['trace'][0]['first_token'],r['trace'][0]['completion'])

    def test_hidden_future_output_does_not_change_early_routing(self):
        a=[job(str(i),arrival=i*.1,inp=2,out=1,budget=100) for i in range(4)]
        b=copy.deepcopy(a);b[0]['output_tokens']=100
        left=self.run_sim(a,policy='queue_balanced',layout={'H':1,'L':1})
        right=self.run_sim(b,policy='queue_balanced',layout={'H':1,'L':1})
        self.assertEqual([r['model'] for r in left['trace']],[r['model'] for r in right['trace']])

    def test_online_quota_is_bounded_and_random_seed_reproducible(self):
        jobs=[job(str(i),inp=2,out=1,budget=1) for i in range(100)]
        a=self.run_sim(jobs,layout={'H':1,'L':1},policy='length',strong_share=.5,length_threshold=1)
        h=0
        for n,r in enumerate(a['trace'],1):
            h+=r['model']=='H';self.assertLessEqual(abs(h-.5*n),2)
        x=self.run_sim(jobs,layout={'H':1,'L':1},policy='random',seed=12)
        y=self.run_sim(jobs,layout={'H':1,'L':1},policy='random',seed=12)
        self.assertEqual(x,y)

    def test_utilization_clips_to_arrival_window(self):
        r=self.run_sim([job('a',out=4,budget=4),job('b',arrival=3)],max_active=1)
        self.assertEqual(r['metrics']['utilization_H'],1)
        self.assertGreater(r['metrics']['gpu_busy_seconds'],3*4)

    def test_invalid_budget_and_duplicate_ids_fail(self):
        with self.assertRaises(ValueError):self.run_sim([job('a')],layout={'H':13,'L':0})
        with self.assertRaises(ValueError):self.run_sim([job('a'),job('a')])
        with self.assertRaises(ValueError):self.run_sim([job('a',out=3,budget=2)])

if __name__=='__main__':unittest.main()

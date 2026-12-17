import unittest
from week1.demo.server import validate,run
from week1.demo.replay_engine import simulate
from week1.batch.engine import simulate as original
from week1.batch.service import default_profiles
from week1.workload import generate
class Tests(unittest.TestCase):
 def test_replay_preserves_all_original_metrics(self):
  jobs=generate('production',5,4,n=24)
  kw=dict(kv_policy='incremental',observation_s=jobs[-1]['arrival'],trace=True)
  a=simulate(jobs,default_profiles(),{'H':8,'L':16},'random',**kw)
  b=original(jobs,default_profiles(),{'H':8,'L':16},'random',**kw)
  self.assertEqual(a['metrics'],b['metrics']);self.assertEqual(a['trace'],b['trace'])
  self.assertEqual(len([e for e in a['lifecycle'] if e['event']=='route']),24)
  self.assertEqual(len([e for e in a['lifecycle'] if e['event']=='complete']),24)
  self.assertEqual([e['time'] for e in a['lifecycle']],sorted(e['time'] for e in a['lifecycle']))
 def test_endpoints(self):
  for cards,middle,model in [(0,0,'L'),(0,48,'M'),(48,0,'H')]:
   r=run(dict(hcards=cards,mcards=middle,rate=1,window=10))
   self.assertEqual(r['layout']['H']*4+r['layout']['M']+r['layout']['L'],48)
   selected=r['runs'][0]
   self.assertTrue(all(j['model']==model for j in selected['trace']))
 def test_difficulty_routes_hard_and_preserves_headroom(self):
  jobs=[dict(id=str(i),task='FQC',arrival=i*.001,input_tokens=100,output_tokens=100,output_budget=200,deadline_s=120,difficulty='hard' if i==0 else 'easy') for i in range(8)]
  r=simulate(jobs,default_profiles(),{'H':1,'L':4},'difficulty',max_num_seqs=1,trace=True,seed=5)
  self.assertEqual(r['trace'][0]['model'],'H')
  self.assertTrue(all(j['model']=='L' for j in r['trace'][1:]))
  self.assertEqual(r['metrics']['quota_forced_decisions'],0)
 def test_idle_h_can_accept_easy_requests(self):
  jobs=[dict(id=str(i),task='FQC',arrival=float(i),input_tokens=100,output_tokens=1,output_budget=100,deadline_s=120,difficulty='easy') for i in range(30)]
  r=simulate(jobs,default_profiles(),{'H':1,'L':4},'difficulty',trace=True,seed=5)
  h=[j for j in r['trace'] if j['model']=='H'];self.assertGreater(len(h),0);self.assertLess(len(h),len(jobs))
  self.assertTrue(all('空闲' in j['route_reason'] for j in h))
 def test_demo_has_two_policies_and_rounded_lengths(self):
  r=run(dict(rate=1,window=10,input_tokens=5000,output_tokens=1000))
  self.assertEqual({v['policy'] for v in r['runs']},{'difficulty','random'})
  self.assertTrue(all(j['input_tokens']%100==0 and j['output_tokens']%100==0 for j in r['jobs']))
  self.assertEqual(r['runs'][0]['metrics']['quota_forced_decisions'],0)
 def test_difficulty_labels_do_not_follow_token_length(self):
  a=run(dict(rate=1,window=10,input_tokens=1000,output_tokens=500))
  b=run(dict(rate=1,window=10,input_tokens=10000,output_tokens=3000))
  self.assertEqual([j['difficulty'] for j in a['jobs']],[j['difficulty'] for j in b['jobs']])
  self.assertNotEqual([j['input_tokens'] for j in a['jobs']],[j['input_tokens'] for j in b['jobs']])
 def test_hard_share_endpoints_and_paired_requests(self):
  a=run(dict(rate=1,window=10,hard_share=0))
  b=run(dict(rate=1,window=10,hard_share=1))
  self.assertEqual(a['difficulty_counts'],{'hard':0,'easy':len(a['jobs'])})
  self.assertEqual(b['difficulty_counts'],{'hard':len(b['jobs']),'easy':0})
  self.assertEqual([{k:v for k,v in j.items() if k!='difficulty'} for j in a['jobs']],[{k:v for k,v in j.items() if k!='difficulty'} for j in b['jobs']])
  self.assertTrue(all(j['model']=='H' for j in b['runs'][0]['trace']))
 def test_hard_share_validation(self):
  for v in [-.1,1.1,float('nan'),True,'35']:
   with self.assertRaises(ValueError):validate({'hard_share':v})
 def test_continuous_observation_does_not_drain_or_mark_young_jobs_failed(self):
  jobs=[dict(id=str(i),task='FQC',arrival=float(i),input_tokens=1000,output_tokens=2000,output_budget=4000,deadline_s=120) for i in range(10)]
  r=simulate(jobs,default_profiles(),{'H':1,'L':0},'all_h',observation_s=10,drain_s=0,censor_at_horizon=True,trace=True)
  m=r['metrics']
  self.assertEqual(m['cutoff_s'],10);self.assertGreater(m['unfinished'],0)
  self.assertIsNone(m['p95_e2e_s']);self.assertIsNone(m['deadline_miss_rate'])
  self.assertEqual(m['deadline_pending']+m['deadline_met']+m['deadline_missed'],len(jobs))
  self.assertTrue(all(e['time']<=10 for e in r['lifecycle']))
  self.assertEqual(r['snapshots'][-1]['time'],10)
 def test_api_observation_and_workload_prefix(self):
  a=run(dict(rate=2,window=20));b=run(dict(rate=2,window=60))
  self.assertEqual(a['end'],20);self.assertEqual(b['end'],60)
  self.assertEqual(a['jobs'],[j for j in b['jobs'] if j['arrival']<=20])
  self.assertTrue(any(j['arrival']>50 for j in b['jobs']))
  for r in b['runs']:
   m=r['metrics'];self.assertEqual(m['cutoff_s'],60)
   self.assertEqual(m['completed']+m['rejected']+m['unfinished'],m['n'])
   self.assertEqual(m['unfinished'],m['backlog_at_horizon'])
 def test_overdue_requests_are_distinct_from_pending_deadlines(self):
  jobs=[dict(id=str(i),task='FQC',arrival=float(i),input_tokens=1000,output_tokens=1000,output_budget=4000,deadline_s=1) for i in range(3)]
  r=simulate(jobs,default_profiles(),{'H':1,'L':0},'all_h',observation_s=3,drain_s=0,censor_at_horizon=True)
  self.assertEqual(r['metrics']['deadline_pending'],0)
  self.assertEqual(r['metrics']['deadline_missed'],3)
 def test_three_pools_and_anchor(self):
  from week1.demo.three_tier import profiles,step_time
  profile=profiles()['L']
  self.assertAlmostEqual(step_time(profile,[],[2048])['decode_s'],.00412)
  self.assertAlmostEqual(step_time(profile,[(2048,0)],[])['prefill_s'],.03488)
  result=run(dict(rate=6,window=10))
  self.assertEqual(result['layout'],dict(H=8,M=12,L=4))
  for row in result['runs']:
   m=row['metrics']
   self.assertTrue(all(m['routed_'+k]>0 for k in 'HML'))
   self.assertEqual(sum(m['routed_'+k] for k in 'HML')+m['rejected'],m['n'])
  with self.assertRaises(ValueError):validate(dict(hcards=32,mcards=17))
 def test_invalid_config(self):
  for c in [dict(hcards=3),dict(rate=999),dict(kv='ssd'),dict(seed=1.5),dict(output_scale=float('nan'))]:
   with self.assertRaises(ValueError):validate(c)
if __name__=='__main__':unittest.main()

import unittest
from demo.server import validate,run
from demo.replay_engine import simulate
from week1_batch.engine import simulate as original
from week1_batch.service import default_profiles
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
  for cards,model in [(0,'L'),(48,'H')]:
   r=run(dict(hcards=cards,rate=1,window=10))
   self.assertEqual(r['layout']['H']*4+r['layout']['L'],48)
   selected=r['runs'][0]
   self.assertTrue(all(j['model']==model for j in selected['trace']))
 def test_invalid_config(self):
  for c in [dict(hcards=3),dict(rate=999),dict(kv='ssd'),dict(seed=1.5),dict(output_scale=float('nan'))]:
   with self.assertRaises(ValueError):validate(c)
if __name__=='__main__':unittest.main()

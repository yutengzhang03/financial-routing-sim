"""Check live counts against released events, including a zero-retry stream."""
from collections import Counter
import gzip
import json
import unittest
from week2.demo.distribution import assumptions
from week2.predict.web import generate as predict
from week2.switch.web import generate as rule
from week2.switch.policy import BANK


class DistributionTests(unittest.TestCase):
    def test_labels_and_coverage(self):
        actions=assumptions()
        self.assertEqual(len(actions),10)
        by_model={}
        for a in actions:
            p=a["success"]
            self.assertTrue(1>=p[0]>=p[1]>=p[2]>=0)
            self.assertTrue(all(x<=y for x,y in zip(by_model.get(a["model"],()),p)))
            by_model[a["model"]]=p

    def test_counts_match_events(self):
        args=dict(cards=[36,9,3], horizon=90, users=60, gap=1, input=None,visible=None,cache=True)
        for api,override in [(predict,dict(policy="predict",target=95)),
                             (rule,dict(policy="joint",regenerate=0)),
                             (rule,dict(policy="H"))]:
            run=json.loads(gzip.decompress(api(dict(args,**override))))
            counts=Counter()
            for c in run["calls"]:
                d=BANK[run["cases"][c[0]]][c[1]-1]["difficulty"]
                counts[c[2]+"/"+c[13], c[10], d]+=1
            for name,groups in run['distribution'].items():
                for j,group in enumerate(groups):
                    self.assertEqual(group,[counts[name,j,d] for d in range(3)])
            self.assertEqual(sum(sum(x) for a in run['distribution'].values() for x in a),len(run['calls']))

"""Independent unit/phase-accounting checks for the service proxy."""
import copy
import math
import unittest
from unittest.mock import patch

from week1.profiles import default_profiles as old_profiles
from week1_batch.service import default_profiles, state_bytes, step_time


class ServiceTests(unittest.TestCase):
    def test_profiles_preserve_frozen_deployment_and_service_parameters(self):
        old = old_profiles(); new = default_profiles()
        for name in old:
            for key, value in old[name].items():
                self.assertEqual(new[name][key], value, (name,key))
            self.assertEqual(new[name]['prefill_scale'], 1)
            self.assertEqual(new[name]['decode_scale'], 1)
        new['H']['sources'].append('not a source')
        self.assertNotIn('not a source', default_profiles()['H']['sources'])

    def test_one_decode_step_shares_aggregate_rate_across_sequences(self):
        profile = default_profiles()['H']
        with patch('week1_batch.service.decode_tps', return_value=400.0) as rate:
            result = step_time(profile, [], [100, 200, 300, 400])
        self.assertEqual(result, {'duration_s': .01, 'prefill_s': 0.0, 'decode_s': .01})
        self.assertEqual(rate.call_args.args[1:], (4,250.0))

    def test_prefill_tokens_from_multiple_requests_share_one_budgeted_service(self):
        profile = default_profiles()['H'];profile['prefill_tokens_per_second']=1000.0
        result=step_time(profile, [(20,0),(30,200)], [])
        self.assertAlmostEqual(result['duration_s'], .05)
        self.assertEqual(result['decode_s'],0)

    def test_mixed_step_accounting_and_overlap_are_explicit(self):
        profile = default_profiles()['H'];profile['prefill_tokens_per_second']=1000.0
        with patch('week1_batch.service.decode_tps', return_value=200.0):
            serial=step_time(profile, [(100,0)], [50,60])
            partial=step_time(profile, [(100,0)], [50,60], overlap=.5)
            full=step_time(profile, [(100,0)], [50,60], overlap=1)
        self.assertAlmostEqual(serial['duration_s'],.11)
        self.assertAlmostEqual(partial['duration_s'],.105)
        self.assertAlmostEqual(full['duration_s'],.1)
        self.assertEqual(serial['prefill_s'],partial['prefill_s'])
        self.assertEqual(serial['decode_s'],partial['decode_s'])

    def test_phase_scales_are_independent_and_global_scale_multiplies_both(self):
        profile = default_profiles()['L']
        baseline=step_time(profile, [(6500,0)], [1000,1500])
        pre=copy.deepcopy(profile);pre['prefill_scale']=2
        dec=copy.deepcopy(profile);dec['decode_scale']=.5
        glob=copy.deepcopy(profile);glob['speed_scale']=2
        p=step_time(pre,[(6500,0)],[1000,1500])
        d=step_time(dec,[(6500,0)],[1000,1500])
        g=step_time(glob,[(6500,0)],[1000,1500])
        self.assertAlmostEqual(p['prefill_s'],baseline['prefill_s']/2)
        self.assertEqual(p['decode_s'],baseline['decode_s'])
        self.assertEqual(d['prefill_s'],baseline['prefill_s'])
        self.assertAlmostEqual(d['decode_s'],baseline['decode_s']*2)
        self.assertAlmostEqual(g['duration_s'],baseline['duration_s']/2)

    def test_state_rounding_fixed_cost_growth_and_per_rank_units(self):
        p={'state_fixed_bytes_per_request':100,'state_bytes_per_context_token':2.5,'kv_scale':1,'gpus':4}
        self.assertEqual(state_bytes(p,0),100)
        self.assertEqual(state_bytes(p,1),140)
        self.assertEqual(state_bytes(p,16),140)
        self.assertEqual(state_bytes(p,17),180)
        self.assertEqual(state_bytes(p,17,block_size=1),143)
        p['kv_scale']=2
        self.assertEqual(state_bytes(p,17),360)

    def test_empty_step_has_zero_cost_without_spurious_decode_forward(self):
        with patch('week1_batch.service.decode_tps') as decode:
            self.assertEqual(step_time(default_profiles()['H'],[],[]),{'duration_s':0.0,'prefill_s':0.0,'decode_s':0.0})
            decode.assert_not_called()

    def test_invalid_step_and_state_inputs_are_rejected(self):
        profile=default_profiles()['H']
        for overlap in (-.1,1.1,float('nan'),True):
            with self.subTest(overlap=overlap),self.assertRaises(ValueError):step_time(profile,[],[],overlap)
        for items in ([0],[(1,)],[(0,0)],[(1,-1)],[(1,1.5)],[(True,0)]):
            with self.subTest(items=items),self.assertRaises(ValueError):step_time(profile,items,[])
        for contexts in ([-1],[float('inf')],[True]):
            with self.subTest(contexts=contexts),self.assertRaises(ValueError):step_time(profile,[],contexts)
        for key in ('prefill_scale','decode_scale','speed_scale','prefill_tokens_per_second'):
            p=copy.deepcopy(profile);p[key]=0
            with self.subTest(key=key),self.assertRaises(ValueError):step_time(p,[(1,0)],[10])
        for tokens,block in ((-1,16),(1,0),(1,False),(1.2,16)):
            with self.subTest(tokens=tokens,block=block),self.assertRaises(ValueError):state_bytes(profile,tokens,block)
        p=copy.deepcopy(profile);p['kv_scale']=float('nan')
        with self.assertRaises(ValueError):state_bytes(p,1)


if __name__=='__main__':unittest.main()

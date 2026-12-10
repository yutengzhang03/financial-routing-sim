"""Independent finite-cohort pairing, resource and aggregation invariants."""
from copy import deepcopy
import unittest

from week1.experiments import (LAYOUTS, MAIN_SEEDS, SENS_SEEDS, REFERENCE_SEEDS,
                              aggregate, specifications, one_scenario_seed,
                              profiles_for, validate_run_records)
from week1.profiles import default_profiles


class ExperimentTests(unittest.TestCase):
    def setUp(self):
        self.spec=next(s for s in specifications() if s['section']=='main' and s['mix']=='production')
        self.base=default_profiles()

    def test_layouts_are_exactly_the_same_48_physical_cards(self):
        for layout in [*LAYOUTS.values(),{'H':12,'L':0},{'H':0,'L':48}]:
            self.assertEqual(sum(layout[m]*self.base[m]['gpus'] for m in ('H','L')),48)
        self.assertEqual(LAYOUTS['H8L16'],{'H':8,'L':16})

    def test_reference_main_and_sensitivity_seeds_are_disjoint(self):
        self.assertFalse(set(REFERENCE_SEEDS)&set(MAIN_SEEDS))
        self.assertFalse(set(REFERENCE_SEEDS)&set(SENS_SEEDS))
        self.assertFalse(set(MAIN_SEEDS)&set(SENS_SEEDS))

    def test_profile_sensitivity_does_not_mutate_base(self):
        original=deepcopy(self.base);spec=deepcopy(self.spec)
        spec['profile_changes']={'L':{'speed_scale':.5}}
        modified=profiles_for(spec,self.base)
        self.assertEqual(self.base,original)
        self.assertEqual(modified['L']['speed_scale'],.5)
        self.assertEqual(modified['H'],original['H'])

    def test_each_policy_receives_identical_cohort_and_exact_budget(self):
        rows,_=one_scenario_seed((self.spec,100,12,1.0,self.base))
        self.assertEqual(len(rows),5)
        self.assertEqual(len({r['request_trace_sha256'] for r in rows}),1)
        self.assertEqual({r['n'] for r in rows},{12})
        self.assertEqual({r['allocated_gpus'] for r in rows},{48})
        self.assertEqual(len({r['rate_rps'] for r in rows}),1)
        self.assertTrue(all(r['completed']+r['rejected']+r['unfinished']==12 for r in rows))
        validate_run_records(rows)
        for row in rows:
            if row['policy'] in ('random','length','queue_balanced') and not row['quota_infeasible_decisions']:
                routed=row['n']-row['rejected']
                self.assertLessEqual(abs(row['strong_fraction']-row['strong_share']),2/routed+1e-12)

    def test_corrupt_pairing_or_denominator_is_rejected(self):
        rows,_=one_scenario_seed((self.spec,101,6,1.0,self.base))
        altered=deepcopy(rows);altered[0]['request_trace_sha256']='different-requests'
        with self.assertRaises(AssertionError):validate_run_records(altered)
        altered=deepcopy(rows);altered[0]['completed']+=1
        with self.assertRaises(AssertionError):validate_run_records(altered)
        altered=deepcopy(rows);altered[0]['allocated_gpus']=49
        with self.assertRaises(AssertionError):validate_run_records(altered)

    def test_censored_seed_cannot_disappear_from_p95_mean(self):
        rows,_=one_scenario_seed((self.spec,102,6,1.0,self.base))
        a=deepcopy(rows[0]);b=deepcopy(a);b['seed']=103
        a['p95_e2e_s']=10.0;b['p95_e2e_s']=None
        a['deadline_hit_rate']=.5;b['deadline_hit_rate']=1.0
        grouped=aggregate([a,b])[0]
        self.assertIsNone(grouped['p95_e2e_s_mean'])
        self.assertIsNone(grouped['p95_e2e_s_ci95'])
        self.assertEqual(grouped['p95_e2e_s_valid_replicates'],1)
        self.assertEqual(grouped['deadline_hit_rate_mean'],.75)
        self.assertEqual(grouped['replicates'],2)

    def test_same_scenario_is_reproducible(self):
        a=one_scenario_seed((self.spec,103,6,1.0,self.base))
        b=one_scenario_seed((self.spec,103,6,1.0,self.base))
        self.assertEqual(a,b)


if __name__=='__main__':unittest.main()

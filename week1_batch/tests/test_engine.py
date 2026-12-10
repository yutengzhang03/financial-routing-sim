"""Hand-checkable scheduler/state transitions, independent of H100 curve fitting."""
import copy
import unittest
from unittest.mock import patch

from week1_batch.engine import simulate


def profiles(memory=1000):
    return {m: {'gpus': 4 if m == 'H' else 1, 'kv_budget_bytes': memory,
                'state_fixed_bytes_per_request': 0, 'state_bytes_per_context_token': 1,
                'kv_scale': 1} for m in ('H', 'L')}


def job(name, arrival=0, inp=2, out=3, budget=None, deadline=20):
    return {'id': str(name), 'arrival': float(arrival), 'task': 'FQC',
            'input_tokens': inp, 'output_tokens': out,
            'output_budget': out if budget is None else budget, 'deadline_s': deadline}


def duration(profile, prefills, contexts, overlap=0):
    # Prefill costs one second/token; any nonempty decode batch costs one second.
    p = sum(amount for amount, _ in prefills); d = float(bool(contexts))
    return {'duration_s': p + d - overlap * min(p, d), 'prefill_s': p, 'decode_s': d}


class ContinuousBatchTests(unittest.TestCase):
    def setUp(self):
        x = patch('week1_batch.engine.step_time', side_effect=duration)
        x.start(); self.addCleanup(x.stop)

    def run_sim(self, jobs, **kwargs):
        options = dict(max_num_seqs=4, max_num_batched_tokens=8,
                       block_size=1, drain_s=1000, trace=True)
        options.update(kwargs)
        return simulate(jobs, options.pop('profiles', profiles()),
                        options.pop('layout', {'H': 1, 'L': 0}),
                        options.pop('policy', 'all_h'), **options)

    def test_prefill_produces_first_token_and_single_token_finishes(self):
        r = self.run_sim([job('a', inp=2, out=1)])
        a = r['trace'][0]
        self.assertEqual(a['first_token'], 2)
        self.assertEqual(a['completion'], 2)
        self.assertEqual(r['metrics']['step_count_H'], 1)
        self.assertEqual(r['metrics']['gpu_busy_seconds'], 8)
        self.assertIsNone(r['metrics']['p95_tpot_s'])

    def test_multiple_requests_decode_together_in_one_step(self):
        # a prefill0..2; a decode+b prefill2..5; a,b decode5..6.
        r = self.run_sim([job('a'), job('b', arrival=.1)])
        a, b = r['trace']
        self.assertEqual(a['first_token'], 2)
        self.assertEqual(b['first_token'], 5)
        self.assertEqual(a['completion'], 6)
        self.assertEqual(b['completion'], 7)
        self.assertEqual(r['metrics']['max_decode_batch_H'], 2)
        self.assertEqual(r['metrics']['mixed_step_count_H'], 1)
        step = next(s for s in r['batch_trace'] if s['decode_batch'] == 2)
        self.assertEqual(step['end'] - step['start'], 1)

    def test_prefill_can_fill_remaining_budget_for_multiple_waiters(self):
        r = self.run_sim([job('a', out=6), job('b', arrival=.1), job('c', arrival=.2)])
        mixed = next(s for s in r['batch_trace'] if s['prefill_tokens'] and s['decode_batch'])
        self.assertEqual(mixed['scheduled_batch'], 3)
        self.assertEqual(mixed['prefill_tokens'], 4)
        self.assertEqual(mixed['step_tokens'], 5)
        self.assertEqual(mixed['end'] - mixed['start'], 5)

    def test_token_budget_chunks_prefill_and_bounds_active_sequences(self):
        r = self.run_sim([job('a', inp=5, out=4), job('b', arrival=.1, inp=5)],
                         max_num_seqs=2, max_num_batched_tokens=3)
        self.assertTrue(all(s['step_tokens'] <= 3 for s in r['batch_trace']))
        self.assertTrue(all(s['scheduled_batch'] <= 2 for s in r['batch_trace']))
        self.assertEqual(r['metrics']['max_step_tokens_H'], 3)
        self.assertEqual(r['metrics']['completed'], 2)
        self.assertTrue(any(s['decode_batch'] == 1 and s['prefill_tokens'] == 2 for s in r['batch_trace']))

    def test_new_request_joins_after_slot_freed_without_whole_batch_barrier(self):
        r = self.run_sim([job('a', out=8), job('b', arrival=.1, out=1), job('c', arrival=.2)],
                         max_num_seqs=2)
        a, b, c = r['trace']
        self.assertEqual(b['completion'], 5)
        self.assertEqual(c['start_prefill'], 5)
        self.assertLess(c['first_token'], a['completion'])
        self.assertEqual(r['metrics']['max_active_H'], 2)

    def test_reserved_state_waits_then_releases(self):
        r = self.run_sim([job('a', out=3), job('b', arrival=.1, out=3)],
                         profiles=profiles(5), kv_policy='reserved')
        a, b = r['trace']
        self.assertEqual(a['completion'], 4)
        self.assertEqual(b['start_prefill'], 4)
        self.assertEqual(r['metrics']['max_active_H'], 1)
        self.assertEqual(r['metrics']['kv_peak_H_bytes_per_rank'], 5)
        self.assertEqual(r['metrics']['preemptions'], 0)

    def test_incremental_growth_increases_concurrency_with_same_visible_budget(self):
        jobs = [job('a', out=3, budget=8), job('b', arrival=.1, out=3, budget=8)]
        reserved = self.run_sim(jobs, profiles=profiles(11), kv_policy='reserved')
        growing = self.run_sim(jobs, profiles=profiles(11), kv_policy='incremental')
        self.assertEqual(reserved['metrics']['max_active_H'], 1)
        self.assertEqual(growing['metrics']['max_active_H'], 2)
        self.assertLess(growing['trace'][1]['completion'], reserved['trace'][1]['completion'])

    def test_growth_pressure_recomputes_and_charges_visible_history(self):
        r = self.run_sim([job('a', inp=2, out=5), job('b', arrival=.1, inp=2, out=5)],
                         profiles=profiles(8), kv_policy='incremental')
        self.assertEqual(r['metrics']['completed'], 2)
        self.assertGreater(r['metrics']['preemptions'], 0)
        self.assertGreater(r['metrics']['recompute_tokens'], 0)
        self.assertGreater(r['metrics']['prefill_tokens_H'], 4)
        self.assertEqual(r['metrics']['generated_output_tokens'], 10)
        self.assertLessEqual(r['metrics']['kv_peak_H_bytes_per_rank'], 8)
        b = r['trace'][1]
        self.assertEqual(b['first_token'], 5)
        self.assertGreater(b['completion'], b['first_token'])

    def test_preemption_does_not_readmit_waiters_in_the_same_step(self):
        r = self.run_sim([job('a', inp=2, out=5), job('b', arrival=.1, inp=2, out=5)],
                         profiles=profiles(8), kv_policy='incremental')
        pressured = [s for s in r['batch_trace'] if s['preemptions']]
        self.assertTrue(pressured)
        self.assertTrue(all(s['prefill_tokens'] == 0 for s in pressured))
        self.assertEqual(r['metrics']['completed'], 2)

    def test_recompute_counts_only_previously_computed_partial_prefix(self):
        r = self.run_sim([job('a', inp=9, out=4), job('b', arrival=.00001, inp=9, out=4)],
                         profiles=profiles(14), kv_policy='incremental', max_num_batched_tokens=3)
        self.assertEqual(r['metrics']['prefill_tokens_H'], 20)
        self.assertEqual(r['metrics']['recompute_tokens'], 2)
        self.assertEqual(r['metrics']['post_preemption_prefill_tokens'], 9)
        self.assertEqual(r['metrics']['recompute_tokens_H'], 2)
        self.assertEqual(r['metrics']['post_preemption_prefill_tokens_H'], 9)

    def test_recompute_high_water_includes_processed_generated_history(self):
        r = self.run_sim([job('a', inp=2, out=7), job('b', arrival=.1, inp=2, out=7)],
                         profiles=profiles(13), kv_policy='incremental')
        b = r['trace'][1]
        self.assertEqual(b['preemptions'], 1)
        # Rebuild2 input+4 emitted tokens. Three emitted tokens had already
        # been decoded into state; the final sampled token is newly processed.
        self.assertEqual(b['post_preemption_prefill_tokens'], 6)
        self.assertEqual(b['recompute_tokens'], 5)
        self.assertEqual(r['metrics']['generated_output_tokens'], 14)

    def test_window_batch_means_clip_mixed_step_at_observation_boundary(self):
        r = self.run_sim([job('a'), job('b', arrival=.1)], observation_s=3)
        m = r['metrics']
        # Prefill0..2 has D=0,S=1; mixed2..5 has D=1,S=2.
        self.assertAlmostEqual(m['mean_decode_batch_window_H'], 1/3)
        self.assertAlmostEqual(m['mean_scheduled_batch_window_H'], 4/3)
        self.assertAlmostEqual(m['mean_decode_batch_H'], 6/7)
        self.assertAlmostEqual(m['mean_scheduled_batch_H'], 11/7)

    def test_partial_prefill_memory_pressure_makes_progress(self):
        r = self.run_sim([job('a', inp=9, out=4), job('b', arrival=.1, inp=9, out=4)],
                         profiles=profiles(14), kv_policy='incremental', max_num_batched_tokens=3)
        self.assertEqual(r['metrics']['completed'], 2)
        self.assertLessEqual(r['metrics']['kv_peak_H_bytes_per_rank'], 14)

    def test_oversize_is_rejected_and_not_removed_from_deadline_denominator(self):
        r = self.run_sim([job('a', budget=20), job('b', out=1)], profiles=profiles(8))
        self.assertEqual(r['metrics']['rejected'], 1)
        self.assertEqual(r['metrics']['deadline_hit_rate'], .5)
        self.assertIsNone(r['metrics']['p95_e2e_s'])
        self.assertIsNone(r['metrics']['completion_throughput_rps'])

    def test_censor_does_not_commit_future_step_tokens_or_timestamps(self):
        r = self.run_sim([job('a', inp=100, out=4, deadline=5)], drain_s=20,
                         max_num_batched_tokens=80)
        a = r['trace'][0]
        self.assertEqual(a['generated'], 0)
        self.assertEqual(a['prefilled'], 0)
        self.assertIsNone(a['first_token'])
        self.assertIsNone(a['completion'])
        self.assertEqual(r['metrics']['unfinished'], 1)
        self.assertEqual(r['metrics']['gpu_busy_seconds'], 80)
        self.assertIsNone(r['metrics']['p95_e2e_s'])

    def test_observation_horizon_not_last_arrival_controls_throughput(self):
        r = self.run_sim([job('a', out=1)], observation_s=10)
        self.assertEqual(r['metrics']['throughput_rps'], .1)
        self.assertEqual(r['metrics']['horizon_s'], 10)
        self.assertEqual(r['metrics']['backlog_at_horizon'], 0)
        self.assertEqual(r['metrics']['utilization_H'], .2)

    def test_future_output_not_visible_to_initial_routing(self):
        jobs = [job(str(i), arrival=i*.01, inp=10, out=2, budget=20) for i in range(5)]
        changed = copy.deepcopy(jobs); changed[0]['output_tokens'] = 20
        kwargs = dict(policy='queue_balanced', layout={'H': 1, 'L': 1})
        a = self.run_sim(jobs, **kwargs); b = self.run_sim(changed, **kwargs)
        self.assertEqual([r['model'] for r in a['trace']], [r['model'] for r in b['trace']])

    def test_same_seed_replays_and_quota_stays_within_two_requests(self):
        jobs = [job(str(i), arrival=i*.2, out=1) for i in range(20)]
        kwargs = dict(policy='random', layout={'H': 1, 'L': 1}, seed=42)
        a = self.run_sim(jobs, **kwargs); b = self.run_sim(jobs, **kwargs)
        self.assertEqual(a, b)
        h = 0
        for i, row in enumerate(a['trace'], 1):
            h += row['model'] == 'H'
            self.assertLessEqual(abs(h - .5*i), 2)

    def test_invalid_hardware_and_observation_parameters_fail(self):
        with self.assertRaises(ValueError): self.run_sim([job('a')], layout={'H': 13, 'L': 0})
        with self.assertRaises(ValueError): self.run_sim([job('a', arrival=2)], observation_s=1)
        with self.assertRaises(ValueError): self.run_sim([job('a')], kv_policy='free')
        with self.assertRaises(ValueError): self.run_sim([job('a')], max_num_batched_tokens=0)


if __name__ == '__main__': unittest.main()

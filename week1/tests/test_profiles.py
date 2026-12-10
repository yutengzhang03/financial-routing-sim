"""Independent dimensional, capacity and information-boundary checks for profiles."""
from __future__ import annotations

import copy
import unittest

from week1.profiles import (
    GIB, default_profiles, validate_memory, reserve_bytes,
    prefill_seconds, decode_tps, memory_fit_options,
)


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.profiles = default_profiles()

    def test_checkpoint_storage_is_not_gpu_resident_or_active_parameter_memory(self):
        h, l = self.profiles['H'], self.profiles['L']
        self.assertEqual(h['weight_storage_bytes'], 159_609_485_896)
        self.assertEqual(l['weight_storage_bytes'], 60_156_564_986)
        self.assertEqual(l['weight_bytes_per_rank'], 39_700_000_000)
        self.assertEqual(l['host_weight_bytes'], 20_500_000_000)
        self.assertLess(l['weight_bytes_per_rank'], l['weight_storage_bytes'])
        # Rounded deployment residency plus host placement explains the index's
        # scale; an exact equality would incorrectly hide source rounding/layout.
        self.assertLess(abs(l['weight_bytes_per_rank']+l['host_weight_bytes']-l['weight_storage_bytes'])/l['weight_storage_bytes'], .01)
        self.assertGreater(h['weight_bytes_per_rank']*h['gpus'], h['weight_storage_bytes'])

    def test_h_two_cards_fail_four_fit_and_qwen_one_fits(self):
        rows = {(r['model'],r['gpus']):r for r in memory_fit_options()}
        self.assertFalse(rows['H',2]['fits'])
        self.assertTrue(rows['H',4]['fits'])
        self.assertTrue(rows['L',1]['fits'])
        self.assertTrue(rows['H',4]['active_week1_profile'])
        self.assertFalse(rows['H',8]['active_week1_profile'])
        for name in ('H','L'):
            result=validate_memory(self.profiles[name])
            self.assertEqual(result['per_rank_limit_bytes'],72_000_000_000)
            self.assertGreater(result['per_rank_headroom_bytes'],0)
        oversized=copy.deepcopy(self.profiles['L'])
        oversized['kv_budget_bytes']=60*GIB
        with self.assertRaises(ValueError):validate_memory(oversized)

    def test_reservation_depends_on_visible_budget_not_hidden_completion(self):
        for profile in self.profiles.values():
            short=reserve_bytes(profile,2048,256)
            long=reserve_bytes(profile,2048,8192)
            self.assertGreater(long,short)
            self.assertEqual(reserve_bytes(profile,2048,1024),reserve_bytes(profile,1024,2048))
            self.assertGreater(reserve_bytes(profile,0,0),0)
            with self.assertRaises(TypeError):
                reserve_bytes(profile,2048,256,actual_output_tokens=5)
        # Qwen's conservative capacity proxy, independent of its sparse traffic:
        self.assertEqual(reserve_bytes(self.profiles['L'],32768,8192),448*2**20)

    def test_kv_scale_only_changes_dynamic_capacity_reservation(self):
        for profile in self.profiles.values():
            scaled={**profile,'kv_scale':2}
            original=reserve_bytes(profile,1024,512)
            self.assertLessEqual(abs(reserve_bytes(scaled,1024,512)-2*original),1)
            self.assertEqual(validate_memory(profile),validate_memory(scaled))
            self.assertEqual(decode_tps(profile,16,4096),decode_tps(scaled,16,4096))

    def test_batch_throughput_is_aggregate_but_not_linear_single_sequence_scaling(self):
        for profile in self.profiles.values():
            single=decode_tps(profile,1,4096)
            batch=decode_tps(profile,16,4096)
            self.assertGreater(batch,single)
            self.assertLess(batch,16*single)
            self.assertLess(batch/16,single)
            self.assertEqual(decode_tps(profile,0,4096),0)

    def test_speed_scale_preserves_units_and_memory(self):
        for profile in self.profiles.values():
            scaled={**profile,'speed_scale':2}
            self.assertAlmostEqual(prefill_seconds(scaled,4096),prefill_seconds(profile,4096)/2)
            self.assertAlmostEqual(decode_tps(scaled,16,4096),2*decode_tps(profile,16,4096))
            self.assertEqual(reserve_bytes(scaled,4096,1024),reserve_bytes(profile,4096,1024))
            self.assertEqual(prefill_seconds(profile,0),0)

    def test_qwen_after_sparse_budget_only_index_reads_grow_with_context(self):
        p=self.profiles['L'];batch=8
        bandwidth=p['hbm_bandwidth_bytes_per_second']*p['bandwidth_efficiency']
        # Invert aggregate throughput to implied bytes/step. Beyond2048selected
        # positions, additional context grows only the compressed index scan.
        implied=lambda context:batch*bandwidth/decode_tps(p,batch,context)
        extra=implied(12288)-implied(4096)
        self.assertAlmostEqual(extra,batch*(12288-4096)*320,delta=1e-4)
        self.assertLess(extra,batch*(12288-4096)*8192)
        # Before sparse-budget saturation, both selected K/V and index grow.
        earlier=implied(2048)-implied(1024)
        self.assertGreater(earlier,batch*1024*320)

    def test_metadata_is_concrete_and_does_not_claim_measured_qwen_speed(self):
        self.assertEqual(self.profiles['H']['model_id'],'deepseek-ai/DeepSeek-V4-Flash')
        self.assertEqual(self.profiles['L']['model_id'],'Qwen/Qwen4-35B-A3B-FP8')
        for profile in self.profiles.values():
            self.assertRegex(profile['revision'],r'^[a-f0-9]{40}$')
            self.assertEqual(profile['hardware'],'NVIDIA H100 SXM 80GB')
            self.assertIn('estimated',profile['service_status'])
            self.assertFalse(profile['mtp_enabled'])
            self.assertTrue(all(url.startswith('https://') for url in profile['sources']))
        self.assertEqual(self.profiles['L']['service_model'],'qwen_h100_bandwidth_proxy')

    def test_invalid_counts_scales_and_memory_are_rejected(self):
        p=self.profiles['L']
        for value in (-1,True,float('nan'),float('inf')):
            with self.assertRaises(ValueError):reserve_bytes(p,value,10)
        for batch in (-1,1.5,True):
            with self.assertRaises(ValueError):decode_tps(p,batch,2048)
        with self.assertRaises(ValueError):prefill_seconds({**p,'speed_scale':0},2048)
        with self.assertRaises(ValueError):validate_memory({**p,'memory_fraction':1.1})


if __name__=='__main__':unittest.main()

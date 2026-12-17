import unittest
from unittest.mock import patch

from week1.demo.replay_engine import simulate
from week2.baseline.day4 import PREFIX_SLOT, PREFIXES, REPAIR_OUTPUT, Scenario, bills, cohort, execute
from week2.baseline.day3 import CASES
from week2.baseline.replay import EXAMPLE, Task, profiles, replay


class MixedSensitivityTests(unittest.TestCase):
    def test_frozen_lengths_and_binding(self):
        self.assertEqual(len(PREFIXES), sum(map(len, CASES.values())))
        for (case, model), turns in CASES.items():
            for i, t in enumerate(turns):
                bound = min(int(t["input"]), int(turns[i - 1]["input"])) if i else 0
                self.assertTrue(0 <= PREFIXES[model, case, i + 1] <= bound)
        self.assertEqual(cohort("near", 101), cohort("near", 101))
        self.assertEqual({t.model for t in cohort("near", 101)}, set("HML"))

    def test_card_split_changes_replica_capacity_and_only_rebinds_offline_tasks(self):
        from week2.demo.custom import allocation, bind_available

        tasks = cohort("near", 101, horizon=3)
        self.assertEqual(allocation([24, 16, 8]), dict(H=6, M=16, L=8))
        self.assertEqual(bind_available(tasks, allocation([24, 16, 8])), tasks)
        for invalid in ([30, 12, 6], [32, 16, 1], [48, -1, 1], [48, 0]):
            with self.assertRaises(ValueError):
                allocation(invalid)
        layout = allocation([0, 47, 1])
        bound = bind_available(tasks, layout)
        self.assertEqual(bound, bind_available(tasks, layout))
        for original, assigned in zip(tasks, bound):
            self.assertIn(assigned.model, "ML")
            if original.model != "H":
                self.assertEqual(assigned, original)
        result = execute(bound, 101, Scenario("step"), horizon=10, layout=layout, keep_trace=True)
        self.assertTrue(all(c["replica"] < layout[c["model"]] for c in result["trace"]))

    def test_free_cold_reproduces_d2_mixed_clock(self):
        tasks = [Task(m, EXAMPLE, m, 0) for m in "HML"]
        d2 = replay(tasks, CASES, "step", 90)
        d4 = execute(tasks, 5, Scenario("step"), 90, keep_trace=True)
        self.assertEqual(d2["summary"]["generated"], d4["generated"])
        self.assertEqual(d2["summary"]["input_processed"], d4["prefill"])
        for task in d2["tasks"]:
            ends = [t["done"] for t in d4["trace"] if t["model"] == task["model"]]
            self.assertEqual(ends, [t["completed_s"] for t in task["turns"]])

    def test_repair_trigger_precedes_successor_and_may_be_censored(self):
        task = [Task("a", EXAMPLE, "M", 0)]
        with patch("week2.baseline.day4.draws", return_value=(0.10, 0.1)):
            full = execute(task, 1, Scenario("light", True), 120, keep_trace=True)
            step = execute(task, 1, Scenario("step", True, 0.40), 120)
            rows = full["trace"]
            self.assertEqual(rows[1]["parent"], rows[0]["id"])
            self.assertEqual(rows[2]["parent"], rows[1]["id"])
            self.assertEqual((full["repair_submitted"], step["repair_submitted"]), (1, 0))
            self.assertEqual(rows[1]["output"], REPAIR_OUTPUT)
            partial = execute(
                task, 1, Scenario("light", True), rows[0]["done"], deadline=0.1, keep_trace=True
            )
            self.assertEqual([r["id"] for r in partial["trace"]], ["a/1", "a/1r"])
            self.assertEqual((partial["complete"], partial["repair_generated"], partial["ontime"]), (0, 0, 0))
        with patch("week2.baseline.day4.draws", return_value=(0.10, 0.99)):
            missed = execute(task, 1, Scenario("light", True), 120)
            self.assertEqual((missed["undetected"], missed["repair_submitted"]), (1, 0))

    def test_warm_cache_same_model_level_keeps_decode_and_logical_context(self):
        t = [Task("a", EXAMPLE, "M", 0)]
        cold = execute(t, 1, Scenario("step", cache="sticky_cold"), 90)
        warm = execute(t, 1, Scenario("step", cache="sticky_warm"), 90, keep_trace=True)
        self.assertEqual(cold["generated"], warm["generated"])
        self.assertEqual(cold["prefill"], warm["prefill"] + warm["cache_saved"])
        self.assertGreater(warm["cache_hits"], 0)
        for prev, child in zip(warm["trace"], warm["trace"][1:]):
            expected = PREFIXES["M", EXAMPLE, int(child["id"].split("/")[1])] // 16 * 16
            self.assertEqual(child["cached"], expected if prev["level"] == child["level"] else 0)
            self.assertEqual(child["replica"], prev["replica"])

    def test_task_policy_uses_only_the_first_question(self):
        for case, level in ((EXAMPLE, "high"), ("Single_MRO/2009/page_139.pdf-1", "low")):
            self.assertEqual({r[0] for r in bills(case, "M", "task", 1)}, {level})
            self.assertEqual({r[0] for r in bills(case, "M", "step", 1)}, {"low", "high"})

    def test_cascade_charges_both_attempts_and_only_repairs_persistent_errors(self):
        task = [Task("a", EXAMPLE, "M", 0)]
        for error, detection, expected in (
            (0.30, 1.0, ["a/1", "a/1u", "a/2"]),
            (0.10, 1.0, ["a/1", "a/1u", "a/1r", "a/2"]),
            (0.10, 0.0, ["a/1", "a/2"]),
        ):
            with patch("week2.baseline.day4.draws", return_value=(error, 0.1)):
                replayed = execute(
                    task,
                    1,
                    Scenario("cascade", True, 0.2),
                    120,
                    keep_trace=True,
                    input_tokens=1400,
                    visible_tokens=80,
                    concurrency=4,
                    batch_tokens=1024,
                    detection=detection,
                )
            calls = replayed["trace"]
            self.assertEqual([c["id"] for c in calls[: len(expected)]], expected)
            self.assertEqual(calls[0]["input"], 1400)
            self.assertEqual(calls[0]["output"], 180)
            self.assertEqual(replayed["offered_tokens"], replayed["generated"])
            if detection:
                self.assertEqual(calls[1]["level"], "high")
                self.assertEqual(calls[1]["output"], 480)
                self.assertEqual(calls[0]["done"], calls[1]["arrival"])

    def test_expired_evicted_or_oversized_prefix_stays_cold(self):
        def request(key):
            return dict(
                id=key,
                task=key,
                model="M",
                input_tokens=512,
                output_tokens=100,
                output_budget=100,
                deadline_s=60,
                arrival=0,
            )

        def run(slot, ttl, max_seqs):
            def follow(key):
                if len(key) == 1:
                    return dict(request(key + "2"), shared_prefix=400)

            return simulate(
                [request(k) for k in "abc"],
                profiles(),
                dict(H=0, M=1, L=0),
                "locked",
                max_num_seqs=max_seqs,
                on_complete=follow,
                session_affinity=True,
                prefix_slot_bytes=slot,
                prefix_ttl_s=ttl,
                kv_policy="incremental",
                drain_s=0,
                censor_at_horizon=True,
                observation_s=60,
                trace=True,
            )["trace"]

        self.assertFalse(any(r.get("cached_input") for r in run(1024, 30, 1)))
        serial = run(PREFIX_SLOT, 1e-9, 1)
        self.assertFalse(any(r.get("cached_input") for r in serial))
        replace = run(PREFIX_SLOT, 30, 1)
        self.assertGreater(sum(bool(r.get("cached_input")) for r in replace), 0)
        self.assertLess(sum(bool(r.get("cached_input")) for r in replace), 3)

    def test_increment_changes_only_upgraded_thinking(self):
        for model in "HML":
            light = bills(EXAMPLE, model, "light", 1)
            for scale in (0.5, 1.5):
                steps = bills(EXAMPLE, model, "step", scale)
                nominal = bills(EXAMPLE, model, "step", 1)
                for low, step, nom in zip(light, steps, nominal):
                    self.assertEqual(step[2:], low[2:])
                    self.assertEqual(step[1] - low[1], (nom[1] - low[1]) * scale)

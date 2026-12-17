import json
import unittest
from unittest.mock import patch

from week2.ledger import CONFIG, benchmark_account
from week2.baseline.replay import EXAMPLE, Task, load_turns, replay


class ConversationReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = load_turns()
        cls.config = json.loads(CONFIG.read_text())

    def test_w2_prefill_is_used_for_first_token_and_kept_separate_from_demo(self):
        from week1.demo.three_tier import profiles as demo_profiles

        for model, rate in (("H", 30000), ("M", 25000), ("L", 2048 / .03488)):
            result = replay([Task("a", EXAMPLE, model, 0)], self.cases, "step", 90)
            first = result["tasks"][0]["turns"][0]
            self.assertAlmostEqual(first["first_generated_token_s"], first["planned_input"] / rate)
        self.assertEqual(demo_profiles()["M"]["prefill_tokens_per_second"], 6500)

    def test_qwen_chain_matches_d1_turn_by_turn(self):
        for policy in ("low", "step"):
            result = replay([Task("a", EXAMPLE, "M", 0)], self.cases, policy, 120)
            expected = benchmark_account(self.config, EXAMPLE, "M", policy)
            calls = result["tasks"][0]["turns"]
            self.assertEqual(len(calls), 5)
            for actual, bill in zip(calls, expected["steps"], strict=True):
                for field, key in (("input_processed","input"), ("generated_visible","visible"),
                                   ("generated_thinking","thinking"), ("generated","generated"),
                                   ("level","level")):
                    self.assertEqual(actual[field], bill[key])
                self.assertEqual(actual["model"], "M")
                self.assertLessEqual(actual["enqueued_s"], actual["start_s"])
                self.assertLessEqual(actual["start_s"], actual["completed_s"])
            self.assertEqual([r["completed_s"] for r in calls[:-1]], [r["enqueued_s"] for r in calls[1:]])
            self.assertEqual(result["summary"]["complete"], 1)

    def test_shared_clock_batches_distinct_tasks_and_preserves_binding(self):
        tasks = [Task(str(i), EXAMPLE, "M", 0) for i in range(25)]
        tasks.extend([Task("big", EXAMPLE, "H", 0), Task("small", EXAMPLE, "L", 0)])
        result = replay(tasks, self.cases, "step", 120)
        self.assertGreater(result["summary"]["max_decode_batch"]["M"], 1)
        self.assertEqual(result["summary"]["complete"], len(tasks))
        self.assertEqual(result["summary"]["calls_complete"], 5*len(tasks))
        for task in result["tasks"]:
            self.assertTrue(all(r["model"] == task["model"] for r in task["turns"]))

    def test_cutoff_blocks_unreleased_children_and_counts_only_committed_tokens(self):
        result = replay([Task("a", EXAMPLE, "M", 0)], self.cases, "step", .5, task_deadline=.4)
        summary = result["summary"]
        self.assertEqual((summary["complete"],summary["in_progress"],summary["unreleased_turns"]), (0,1,4))
        self.assertEqual(summary["calls_submitted"], 1)
        self.assertEqual(summary["deadline_missed"], 1)
        self.assertIsNone(summary["full_task_p95_s"])
        self.assertGreater(summary["generated_thinking"], 0)
        self.assertEqual(summary["generated_visible"], 0)

    def test_locked_model_rejection_terminates_task(self):
        from week2.baseline.replay import profiles
        deployments = profiles()
        deployments["M"]["max_context_tokens"] = 1
        with patch("week2.baseline.replay.profiles",return_value=deployments):
            result = replay([Task("a", EXAMPLE, "M", 0)], self.cases, "step", 20)
        self.assertEqual(result["summary"]["rejected"], 1)
        self.assertEqual(result["summary"]["calls_submitted"], 1)
        self.assertEqual(result["summary"]["generated"], 0)

    def test_boundary_exactly_on_predecessor_completion(self):
        task = Task("a", EXAMPLE, "M", 0)
        full = replay([task], self.cases, "low", 30)
        boundary = full["tasks"][0]["turns"][0]["completed_s"]
        result = replay([task], self.cases, "low", boundary)
        summary = result["summary"]
        self.assertEqual((summary["calls_complete"],summary["calls_waiting"],summary["unreleased_turns"]), (1,1,3))
        self.assertEqual(summary["deadline_pending"], 1)

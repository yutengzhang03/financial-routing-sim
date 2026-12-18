"""Mechanism checks against frozen inputs and both earlier experiments."""

import unittest
from week3.cross.why.replay import single
from week3.cross.why.summarize import get, paired
from week3.cross.why.turns import verify


class WhyTests(unittest.TestCase):
    def test_matches_original_multiturn(self):
        for rate, name in [(450, "turns_450"), (800, "turns_800"), (900, "turns")]:
            rows = get(name)
            self.assertEqual(sum(r["mode"] == "chain" for r in rows), 80)
            for r in rows:
                for k in ("seed", "steps", "calls"):
                    r[k] = int(r[k])
                r["total_per_source"] = float(r["total_per_source"])
                if r["mode"] != "chain":
                    self.assertEqual(float(r["cached"]), 0)
            verify(rows, rate)

    def test_component_accounting(self):
        total = 0
        for names in [
            ("single", "components"),
            ("turns", "turns_450", "turns_800", "cache_price"),
        ]:
            rows = [r for name in names for r in get(name)]
            total += len(rows)
            self.assertEqual(
                len(list(paired(rows))), sum(r["policy"] == "cluster" for r in rows)
            )
            for r in rows:
                self.assertAlmostEqual(
                    float(r["seconds"]),
                    sum(
                        float(r[k])
                        for k in ("dispatch", "wait", "head", "pure", "mixed")
                    ),
                )
                if r["mode"] == "block_mh":
                    self.assertEqual(float(r["from_mh"]), 0)
        self.assertEqual(total, 1690)

    def test_replay_intervention(self):
        row = next(r for r in get("single") if r["mode"] == "block_mh")
        job = single(
            (
                row["dataset"],
                row["router"],
                int(row["seed"]),
                row["policy"],
                row["mode"],
                int(row["rate"]),
            )
        )
        for k in ("seconds", "tokens", "M_width", "pure", "mixed"):
            self.assertAlmostEqual(job[k], float(row[k]))

    def test_published_counts(self):
        rows = get("turn_effects")
        for mode, expected in [
            ("chain", 120),
            ("cold", 104),
            ("flat", 98),
            ("spread", 56),
        ]:
            self.assertEqual(
                sum(
                    int(r["wins"])
                    for r in rows
                    if r["mode"] == mode and r["routers"] == "all"
                ),
                expected,
            )
        self.assertEqual(
            sum(int(r["wins"]) for r in get("load") if r["routers"] == "all"), 277
        )

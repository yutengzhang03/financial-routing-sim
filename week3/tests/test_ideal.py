from unittest import skipUnless
from pathlib import Path
from unittest import TestCase
from week2.predict.engine import simulate, ACTIONS
from week3.lab.ideal import IdealClock, workload, DEFAULT_MIX, SEEDS, RATES, METHODS
from week3.lab.ideal_bounds import feasible
from week3.lab.ideal_summary import read
from week3.lab.branch import trial, SAMPLE


class IdealTests(TestCase):
    def test_same_as_unchanged_engine(self):
        tasks = workload(800, 301, 8, DEFAULT_MIX)
        for method in ("expected", "cluster"):
            c = IdealClock(method, 301, 8)
            _, _, calls = simulate(tasks, 301, c.opt, c.cfg)
            c.run([(t, [t]) for t in tasks])
            self.assertEqual(
                [(x.action_id, x.end, x.correct) for x in c.released],
                [(x.action_id, x.end, x.correct) for x in calls],
            )

    def test_checkpoint_vs_full_rerun(self):
        # Force every alternate choice at one follow-up from time zero.
        tasks = workload(800, 302, 3, DEFAULT_MIX)
        rows = trial(("cluster", 800, 302, 7, 3))
        row = next(r for r in rows if r["turn"] > 0)
        for i in feasible(row["difficulty"]):

            class Check(IdealClock):
                def select(self, state, prev, viable, first, retry, detail):
                    if (state.task.id, len(state.status)) == (row["task"], row["turn"]):
                        return next(p for p in viable if p.first == i)
                    return super().select(state, prev, viable, first, retry, detail)

            clock = Check("cluster", 302, 3)
            clock.run([(t, [t]) for t in tasks])
            last = [
                c for c in clock.sessions[row["task"]].history if c.turn == row["turn"]
            ][-1]
            self.assertAlmostEqual(last.end - row["start"], row[ACTIONS[i].name])

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/lab/results/ideal_branches.csv").is_file(),
                "Requires local week3/lab/results/ideal_branches.csv")
    def test_counterfactuals(self):
        rows = read("branches")
        self.assertEqual(len(rows), 2 * len(SEEDS) * len(RATES) * SAMPLE)
        keys = set()
        for r in rows:
            keys.add((r["rate"], r["seed"], r["task"], r["turn"]))
            outcomes = [
                float(r[ACTIONS[i].name]) for i in feasible(int(r["difficulty"]))
            ]
            self.assertEqual(len(outcomes), int(r["choices"]))
            waits = [
                float(r["wait_" + ACTIONS[i].name])
                for i in feasible(int(r["difficulty"]))
            ]
            self.assertAlmostEqual(min(waits), float(r["minimum_wait"]))
            self.assertAlmostEqual(
                float(r["wait_" + r["chosen"]]) - min(waits), float(r["wait_gap"])
            )
            self.assertAlmostEqual(min(outcomes), float(r["oracle"]))
            self.assertAlmostEqual(
                float(r[r["chosen"]]) - min(outcomes), float(r["regret"])
            )
        self.assertEqual(len(keys) * 2, len(rows))

    @skipUnless((Path(__file__).resolve().parents[2] / "week3/lab/results/ideal_runs.csv").is_file(),
                "Requires local week3/lab/results/ideal_runs.csv")
    def test_bounds_and_pairs(self):
        runs = read("runs")
        self.assertEqual(len(runs), len(SEEDS) * len(RATES) * len(METHODS))
        for b in read("bounds"):
            g = [r for r in runs if (r["rate"], r["seed"]) == (b["rate"], b["seed"])]
            self.assertEqual({r["method"] for r in g}, set(METHODS))
            self.assertEqual(len({r["stream"] for r in g}), 1)
            self.assertTrue(
                all(
                    r["calls"] == b["calls"]
                    and float(r["seconds"]) >= float(b["lower"])
                    for r in g
                )
            )
        for r in read("tiny"):
            self.assertLessEqual(
                float(r["oracle"]),
                min(float(r[k]) for k in ["expected", "cluster"]) + 1e-8,
            )

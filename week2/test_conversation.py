import gzip
import json
import unittest
from collections import Counter

from week2.switch.conversation import MIX, RELIABILITY, incoming, parameters
from week2.switch.mix import CARDS
from week2.switch.policy import Config
from week2.predict.engine import simulate, Options
from week2.predict.web import generate as predict
from week2.switch.web import generate as rules
from week2.demo.review import controls, generate as review


class DialogueTests(unittest.TestCase):
    def test_randomness_order_and_reference_dependencies(self):
        tasks = incoming(800, 602, 180, MIX, True)
        self.assertEqual(tasks, incoming(800, 602, 180, MIX, True))
        self.assertNotEqual(tasks[0], incoming(800, 603, 180, MIX, True)[0])
        self.assertEqual(set(range(1, 9)), {len(t.turns) for t in tasks})
        self.assertEqual({0, 1, 2}, {t.turns[0]["difficulty"] for t in tasks})
        pairs = Counter()
        for t in tasks:
            self.assertEqual(t.turns[0]["kind"], "首问")
            for j, s in enumerate(t.turns):
                if j:
                    pairs[t.turns[j - 1]["difficulty"], s["difficulty"]] += 1
                if s["kind"] in ("首问", "换角度"):
                    self.assertFalse(s["parents"])
                    if j:
                        self.assertNotEqual(s["metric"], t.turns[j - 1]["metric"])
                else:
                    (i,) = s["parents"]
                    self.assertTrue(0 <= i < j)
                    self.assertEqual(t.turns[i]["metric"], s["metric"])
                    self.assertEqual(i == j - 1, s["kind"] == "追问")
        self.assertEqual(len(pairs), 9)

    def test_mix_controls_steps_not_length(self):
        original = incoming(100, 11, 90, MIX, True)
        for d in range(3):
            mix = [0, 0, 0]
            mix[d] = 100
            changed = incoming(100, 11, 90, mix, True)
            for t, x in zip(original, changed):
                self.assertEqual(
                    (t.id, t.case, t.topic, t.arrival, len(t.turns)),
                    (x.id, x.case, x.topic, x.arrival, len(x.turns)),
                )
                self.assertTrue(all(s["difficulty"] == d for s in x.turns))
                self.assertEqual(
                    [s["parents"] for s in t.turns], [s["parents"] for s in x.turns]
                )

    def test_sensor(self):
        cfg = Config(
            styles=True,
            synthetic=True,
            local=True,
            tuned=True,
            refined=True,
            revised=True,
            regenerate=0.03,
            cards=CARDS,
        )
        t = incoming(800, 502, 180, MIX, True)
        self.assertEqual(RELIABILITY, 0.90)
        _, _, calls = simulate(
            t, 502, Options(target=0.94, reliability=RELIABILITY), cfg
        )
        cm = Counter(
            (t[c.task].turns[c.turn]["difficulty"], c.observed)
            for c in calls
            if not c.retry
        )
        for i in range(3):
            n = sum(cm[i, j] for j in range(3))
            for j in range(3):
                self.assertAlmostEqual(
                    cm[i, j] / n, 0.90 if i == j else 0.05, delta=0.04
                )

    def test_both_modes_pair_case_prefix(self):
        for fixed in (True, False):
            q = dict(
                users=90,
                horizon=90,
                cards=list(CARDS),
                gap=1,
                input=None,
                visible=None,
                cache=True,
                fixed=fixed,
                synthetic=True,
                seed=981,
                mix=list(MIX),
            )
            a = json.loads(
                gzip.decompress(predict(dict(q, policy="predict", target=94)))
            )
            b = json.loads(gzip.decompress(rules(dict(q, policy="joint"))))
            n = min(len(a["cases"]), len(b["cases"]))
            self.assertEqual(a["dialogues"][:n], b["dialogues"][:n])
            self.assertEqual(len(a["cases"]), len(a["dialogues"]))
            self.assertEqual(a["reliability"], 0.90)
            if not fixed:
                self.assertEqual(a["arrivals"], b["arrivals"])
            else:
                self.assertEqual(a["stats"]["pending"], 90)
            c = json.loads(
                gzip.decompress(predict(dict(q, policy="predict", target=94, seed=982)))
            )
            self.assertNotEqual(a["dialogues"][0:5], c["dialogues"][0:5])

    def test_synthetic_walkthrough(self):
        q = dict(**controls(), seed=101, synthetic=True, styles=True, mix=list(MIX))
        rows = json.loads(gzip.decompress(review(q)))
        reference = incoming(800, 101, 180, MIX, True)
        self.assertEqual(len(rows), 6)
        for row in rows:
            actual = reference[row["sample"]].turns
            self.assertEqual(
                [s["question"] for s in actual], [t[2] for t in row["example"]["turns"]]
            )
            for scenario in row["scenarios"].values():
                self.assertEqual(
                    len(actual), sum(not c["retry"] for c in scenario["calls"])
                )
                self.assertTrue(all(c["done"] is not None for c in scenario["calls"]))

    def test_bad_input(self):
        for bad in (
            {"seed": 0},
            {"seed": True},
            {"synthetic": "0"},
            {"seed": 1000000},
            {"mix": [0, 10, 30]},
        ):
            with self.assertRaises(ValueError):
                parameters(bad)

"""The simulated material & response budgets are the same for every routing policy."""

import gzip
import json
import unittest
from dataclasses import replace
from statistics import mean
from week2.lengths import (
    expected_answer,
    style,
    sample,
    max_context,
    prompt_length,
    prefix_length,
    EXTENDED_STYLES,
    MATERIAL_TOKENS,
)
from week2.switch.policy import Config, chain
from week2.switch.mix import CARDS
from week2.switch.conversation import MIX, incoming
from week2.switch.web import generate as rule
from week2.predict.engine import check_capacity, simulate
from week2.predict.web import generate as predict


class TokenLoadTests(unittest.TestCase):
    def setUp(self):
        self.cfg = Config(
            cards=CARDS,
            local=True,
            refined=True,
            revised=True,
            tuned=True,
            synthetic=True,
            styles=True,
            extended=True,
            regenerate=0.03,
        )

    def test_material_history_and_manual_override(self):
        base = replace(self.cfg, extended=False)
        task = next(t for t in incoming(60, 27, 120, MIX, True) if len(t.turns) > 1)
        proc = chain(task, 27, self.cfg, self.cfg.layout)[0]
        a = prompt_length(self.cfg, task.case, proc.model, 1, proc.visible)
        b = prompt_length(base, task.case, proc.model, 1, proc.visible)
        self.assertEqual(a, b + MATERIAL_TOKENS)
        self.assertEqual(
            prompt_length(
                replace(self.cfg, prompt=1856), task.case, proc.model, 1, proc.visible
            ),
            1856,
        )
        self.assertEqual(
            prefix_length(self.cfg, proc, task.case, proc.model, 1, a, 32),
            MATERIAL_TOKENS + 32,
        )

    def test_answer_distribution(self):
        for i in range(100):
            group = EXTENDED_STYLES[style(101, i, 0)]
            self.assertEqual(expected_answer(self.cfg, 101, i, 0), mean(group))
            for retry in [True, False]:
                for difficulty in range(3):
                    a, b = sample(
                        101, i, 0, retry, "high", difficulty, None, True, True
                    )
                    self.assertIn(a, group)
                    self.assertEqual(
                        b, sample(101, i, 0, retry, "high", difficulty, None, True)[1]
                    )
                    self.assertEqual(
                        sample(101, i, 0, retry, "high", difficulty, 256, True, True)[
                            0
                        ],
                        256,
                    )
        for cfg in (
            self.cfg,
            replace(self.cfg, visible=1024),
            replace(self.cfg, prompt=8192),
        ):
            check_capacity(cfg)
            self.assertGreater(max_context(cfg), 8192)

    def test_api_consistency(self):
        p = dict(
            users=60,
            cards=list(CARDS),
            horizon=90,
            input=None,
            visible=None,
            gap=1,
            cache=True,
            synthetic=True,
            seed=650,
        )
        for api, opts in [
            (rule, dict(policy="joint")),
            (predict, dict(policy="predict", target=94)),
        ]:
            data = json.loads(gzip.decompress(api(dict(p, **opts))))
            self.assertTrue(
                all(
                    c[14] in EXTENDED_STYLES[style(p["seed"], c[0], c[1] - 1)]
                    for c in data["calls"]
                )
            )
            self.assertGreater(data["reference"]["input"], MATERIAL_TOKENS)
            fixed = json.loads(
                gzip.decompress(api(dict(p, input=2000, visible=256, **opts)))
            )
            self.assertEqual(fixed["reference"], dict(input=2000, visible=256))

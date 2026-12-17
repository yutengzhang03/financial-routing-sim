"""A static task-level mix of the two existing W2 policies, isolated from the Demo."""

from dataclasses import fields
from random import Random
from unittest.mock import patch
from week2.predict import engine
from week2.switch.policy import chain, Call, BANK, SETTINGS
from week2.predict.solver import PRIOR
from week2.lengths import forecast


def mixed(share):
    class SharedPool(engine.OnlineClock):
        def __init__(self, *args):
            super().__init__(*args)
            self.toss = Random(900000 + self.seed)

        def submit(self, t, replica, item):
            if not isinstance(item, engine.Routed) and self.toss.random() < share:
                calls = chain(item, self.seed, self.cfg, self.cfg.layout)
                seq = []
                for c in calls:
                    signal = BANK[item.case][c.turn]["signal"]
                    belief = tuple(x / sum(PRIOR[signal]) for x in PRIOR[signal])
                    level = SETTINGS["models"][c.model]["roles"][
                        "review" if c.high else "light"
                    ]
                    expected = sum(forecast(level, belief, self.cfg.visible))
                    r = engine.Routed(
                        **{
                            f.name: getattr(c, f.name)
                            for f in fields(Call)
                            if f.name != "next"
                        },
                        action_id=-1,
                        estimated_tokens=expected
                    )
                    if seq:
                        seq[-1].next = r
                    seq.append(r)
                self.sessions[item.id].history = seq
                item = seq[0]
            super().submit(t, replica, item)

        def successor(self, c, now):
            if c.action_id == -1:
                return c.next
            return super().successor(c, now)

    return patch.object(engine, "OnlineClock", SharedPool)

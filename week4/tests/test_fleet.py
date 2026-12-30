"""Per-device admission, continuous batching and configuration compatibility."""

import json
import unittest
from copy import deepcopy
from pathlib import Path
from week4.simulation.config import defaults, validate, replica_map
from week4.simulation.engine import environment, execute


def pair():
    c = defaults()
    c.update(total=1, flow="steady", duration=10, warmup=0, rate=4)
    for m, p in c["pools"].items():
        p["cards"] = int(m == "M")
    c["pools"]["M"].update(prefill=9000, decode=65, limit=2)
    other = deepcopy(c["pools"])
    other["M"].update(prefill=30000, decode=215, limit=5)
    c["extra"] = [dict(gpu="H200 SXM", memory=141, total=1, idle=0, pools=other)]
    return c


class Fleet(unittest.TestCase):
    def test_legacy_and_split_groups(self):
        folder = Path(__file__).parents[1] / "examples"
        old = json.loads((folder / "luna-36-10-2.json").read_text())
        self.assertEqual(validate(old).layout, dict(H=9, M=10, L=2))
        c = json.loads((folder / "mixed-gpu.json").read_text())
        self.assertEqual(validate(c).layout, dict(H=6, M=7, L=4))
        self.assertEqual(replica_map(c)["H"], [0] * 4 + [1] * 2)

    def test_validation_by_group(self):
        for key, value, error in [
            ("memory", 9, "显存"),
            ("idle", 1, "已分配"),
            ("total", 256, "已分配"),
        ]:
            c = pair()
            c["extra"][0][key] = value
            with self.assertRaisesRegex(ValueError, error):
                validate(c)
        c = pair()
        c["extra"][0]["pools"]["M"]["size"] = 2
        with self.assertRaisesRegex(ValueError, "整数倍"):
            validate(c)
        c = pair()
        c["extra"][0]["pools"]["M"]["kv"] = 0.2
        with self.assertRaisesRegex(ValueError, "KV"):
            validate(c)
        c = pair()
        c["extra"][0].update(total=256, idle=255)
        with self.assertRaisesRegex(ValueError, "总卡数"):
            validate(c)

    def test_dispatch_and_slot_limits(self):
        c = pair()
        for expected in (1, 0):
            cfg = validate(c)
            with environment(c):
                _, clock = execute(c, cfg)
            self.assertEqual(clock.released[0].replica, expected)
            self.assertEqual({x.replica for x in clock.released}, {0, 1})
            for r in clock.pools["M"]:
                self.assertEqual(r.pending, 0)
                calls = [x for x in clock.released if x.replica == r.index]
                events = [(x.start, 1) for x in calls] + [(x.end, -1) for x in calls]
                busy = 0
                for _, delta in sorted(events):
                    busy += delta
                    self.assertLessEqual(busy, r.profile["slots"])
                for x in calls:
                    if x.retry:
                        continue
                    opt = next(o for o in x.decision["options"] if o[0] == x.action_id)
                    self.assertEqual((opt[11], opt[15]), (r.index, r.device))
                    self.assertAlmostEqual(
                        opt[7],
                        (x.prompt - opt[10]) / r.profile["prefill_tokens_per_second"],
                        delta=0.0001,
                    )
            first = clock.released[0]
            self.assertAlmostEqual(first.first - first.start, first.prompt / 30000)
            a, b = c["pools"], c["extra"][0]["pools"]
            a["M"], b["M"] = b["M"], a["M"]

    def test_idle_primary(self):
        c = pair()
        c["pools"]["M"]["cards"] = 0
        c["idle"] = 1
        with environment(c):
            _, clock = execute(c, validate(c))
        self.assertEqual(clock.pools["M"][0].device, 1)

    def test_catalogue_and_memory_lock(self):
        from week4.simulation.config import metadata, GPUS

        profiles = metadata()["deviceProfiles"]
        self.assertEqual(profiles["H100 SXM"]["pools"], defaults()["pools"])
        for name, d in profiles.items():
            with self.subTest(gpu=name):
                c = defaults()
                c.update(gpu=name, memory=GPUS[name], pools=d["pools"])
                for p in c["pools"].values():
                    p["cards"] = p["size"]
                c["total"] = sum(p["cards"] for p in c["pools"].values())
                self.assertEqual(validate(c).layout, dict(H=1, M=1, L=1))
                c["memory"] += 1
                if name == "自定义":
                    validate(c)
                else:
                    with self.assertRaisesRegex(ValueError, "固定"):
                        validate(c)
        self.assertLess(
            profiles["A100 SXM"]["pools"]["H"]["decode"],
            profiles["H200 SXM"]["pools"]["H"]["decode"],
        )

    def test_screenshot(self):
        from week4.simulation.config import metadata

        c = json.loads(
            (Path(__file__).parents[1] / "examples" / "mixed-116.json").read_text()
        )
        cfg = validate(c)
        self.assertEqual((cfg.cards, cfg.replicas), ((84, 23, 9), (21, 23, 9)))
        for g in c["extra"]:
            for m, p in g["pools"].items():
                ref = metadata()["deviceProfiles"][g["gpu"]]["pools"][m]
                self.assertEqual(p, dict(ref, cards=p["cards"]))
        c["extra"][1]["memory"] = 80
        with self.assertRaisesRegex(ValueError, "第 3 组.*141"):
            validate(c)

    def test_prefill_vs_decode_in_replica_selection(self):
        from week4.simulation.engine import Record
        from types import SimpleNamespace

        def node(i, rate, decode):
            return SimpleNamespace(
                index=i,
                pending=0,
                load=lambda: 0,
                profile=dict(
                    slots=4,
                    prefill_tokens_per_second=rate,
                    step=lambda b, c: 1 / decode,
                ),
            )

        pool = [node(0, 30000, 100), node(1, 8000, 200)]
        self.assertEqual(Record.best_replica(pool, 12000, 32).index, 0)
        self.assertEqual(Record.best_replica(pool, 128, 512).index, 1)

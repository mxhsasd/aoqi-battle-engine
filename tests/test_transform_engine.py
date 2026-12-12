"""通用变身机制 engine/transform.py::transform_to 单测。"""
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine.models import Unit  # noqa: E402
from engine.transform import transform_to  # noqa: E402


def make_unit(**kw):
    base = dict(
        uid=kw.pop("uid", 1),
        race_id=kw.pop("race_id", 6295),
        name=kw.pop("name", "原形态"),
        team_id=kw.pop("team_id", 0),
        x=kw.pop("x", 0),
        y=kw.pop("y", 0),
        base_hp_max=kw.pop("base_hp_max", 694359.0),
        hp_max=kw.pop("hp_max", 694359.0),
        hp=kw.pop("hp", 685086.0),
    )
    base.update(kw)
    return Unit(**base)


def dummy_engine():
    return types.SimpleNamespace(log=types.SimpleNamespace(events=[]))


class TestTransformTo(unittest.TestCase):
    def test_basic_switch(self):
        u = make_unit()
        transform_to(u, 6296, name="新形态",
                     skill_ids={"normal": 106296, "super": 206296},
                     hp_max=u.hp_max, inherit_hp_ratio=False, engine=dummy_engine())
        self.assertEqual(u.race_id, 6296)
        self.assertEqual(u.name, "新形态")
        self.assertEqual(u.skill_ids["normal"], 106296)
        self.assertEqual(u.skill_ids["super"], 206296)
        self.assertEqual(getattr(u, "form_chain", None), [6296])

    def test_idempotent(self):
        u = make_unit(race_id=6296)
        before = (u.race_id, u.name)
        out = transform_to(u, 6296, engine=dummy_engine())
        self.assertIs(out, u)
        self.assertEqual((u.race_id, u.name), before)

    def test_hp_ratio_inherit(self):
        u = make_unit(hp=500000.0, hp_max=1000000.0)
        transform_to(u, 6296, hp_max=2000000.0, inherit_hp_ratio=True)
        self.assertAlmostEqual(u.hp_max, 2000000.0)
        self.assertAlmostEqual(u.hp, 1000000.0)  # 50% of new max

    def test_uid_preserved(self):
        u = make_unit(uid=3190)
        transform_to(u, 6296, engine=dummy_engine())
        self.assertEqual(u.uid, 3190)  # UID identity 是回放对齐锚点，必须不变


if __name__ == "__main__":
    unittest.main()

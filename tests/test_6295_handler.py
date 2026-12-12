"""6295/6296 堙灭·破坏圣龙 变身与技能单测。"""
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine.models import Unit  # noqa: E402
from engine.skills.registry import get_handler_for_unit  # noqa: E402


def make_unit(**kw):
    base = dict(
        uid=kw.pop("uid", 3190),
        race_id=kw.pop("race_id", 6295),
        name=kw.pop("name", "堙灭·破坏圣龙"),
        team_id=kw.pop("team_id", 0),
        x=kw.pop("x", 0),
        y=kw.pop("y", 0),
        base_hp_max=kw.pop("base_hp_max", 694359.0),
        hp_max=kw.pop("hp_max", 694359.0),
        hp=kw.pop("hp", 685086.0),
        skill_ids=kw.pop("skill_ids", {"normal": 106295, "super": 0}),
    )
    base.update(kw)
    return Unit(**base)


def dummy_engine():
    return types.SimpleNamespace(log=types.SimpleNamespace(events=[]))


class Test6295Handler(unittest.TestCase):
    def test_registered(self):
        h = get_handler_for_unit(6296)
        self.assertIs(h, get_handler_for_unit(6295))

    def test_no_transform_round1(self):
        u = make_unit()
        get_handler_for_unit(6295).on_big_round_start(dummy_engine(), u, 1)
        self.assertEqual(u.race_id, 6295)

    def test_transform_round2(self):
        u = make_unit()
        get_handler_for_unit(6295).on_big_round_start(dummy_engine(), u, 2)
        self.assertEqual(u.race_id, 6296)
        self.assertEqual(u.name, "堙灭·破坏圣龙")
        self.assertEqual(u.skill_ids["normal"], 106296)
        self.assertEqual(u.skill_ids["super"], 206296)
        self.assertAlmostEqual(u.hp, u.hp_max)  # 变身补满

    def test_passive_dmg_stack(self):
        # 天命技第②条：每个大回合开始 伤害提升10% / 受伤减少10%（永久叠加、封顶）
        u = make_unit()
        h = get_handler_for_unit(6295)
        h.on_big_round_start(dummy_engine(), u, 1)
        self.assertAlmostEqual(u.atk_boost, 0.10)
        self.assertAlmostEqual(u.dmg_red, 0.10)
        h.on_big_round_start(dummy_engine(), u, 2)  # 此轮同时变身
        self.assertAlmostEqual(u.atk_boost, 0.20)
        self.assertAlmostEqual(u.dmg_red, 0.20)
        # 封顶：增伤≤1.5、减伤≤0.6
        u.atk_boost, u.dmg_red = 1.45, 0.55
        h.on_big_round_start(dummy_engine(), u, 3)
        self.assertAlmostEqual(u.atk_boost, 1.50)
        self.assertAlmostEqual(u.dmg_red, 0.60)

    def test_spec_values(self):
        h = get_handler_for_unit(6295)
        u = make_unit()
        # 6295 普攻：单体 100% 物理
        s0 = h.get_skill_spec(dummy_engine(), u, False)
        self.assertAlmostEqual(s0.mult_pct, 100.0)
        self.assertEqual(s0.target_mode, "front")
        self.assertEqual(s0.attack_type, "physical")
        # 6295 超杀：450% 3 位合计
        s1 = h.get_skill_spec(dummy_engine(), u, True)
        self.assertAlmostEqual(s1.mult_pct, 450.0)
        self.assertTrue(s1.total_share)
        self.assertEqual(s1.target_mode, "multi")
        self.assertEqual(s1.target_count, 3)
        # 6296 普攻：450% 3 位合计
        u2 = make_unit(race_id=6296)
        s2 = h.get_skill_spec(dummy_engine(), u2, False)
        self.assertAlmostEqual(s2.mult_pct, 450.0)
        self.assertTrue(s2.total_share)


if __name__ == "__main__":
    unittest.main()

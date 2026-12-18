"""P3 第 655 批：5645 龙神、6281 黄金龙尊。"""

from __future__ import annotations

import unittest

from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.registry import get_handler_for_unit
from engine.soul import ResonanceRule, SoulState


def make_unit(uid: int, race_id: int, name: str, *, team=0, x=0, y=0,
              hp=10000, role="神攻", attr="神光") -> Unit:
    return Unit(
        uid=uid, race_id=race_id, name=name, team_id=team, x=x, y=y,
        hp=hp, hp_max=hp, base_hp_max=hp, atk=1000.0, patk=1000.0, matk=1000.0,
        pdef=0.0, mdef=0.0, attr=attr, role=role,
    )


def make_engine(*units: Unit) -> BattleEngine:
    rule = ResonanceRule(name="test", pbid=0, threshold=12)
    return BattleEngine(
        [u for u in units if u.team_id == 0],
        [u for u in units if u.team_id == 1],
        SoulState(team_id=0, rule=rule, points=0),
        SoulState(team_id=1, rule=rule, points=4),
    )


class ShenyunP35Tests(unittest.TestCase):
    def test_dragon_god_entry(self):
        unit = make_unit(1, 5645, "神剑万钧·龙神", role="神平衡")
        engine = make_engine(unit)
        handler = get_handler_for_unit(5645, unit.name)
        handler.on_battle_enter(engine, unit)
        self.assertIn("免疫控制", unit.flags)
        self.assertEqual(unit.skill_budgets["p35_revive_uses"], 3)
        self.assertEqual(len(unit.death_revives), 1)

    def test_dragon_god_transform_and_revive(self):
        unit = make_unit(1, 5645, "神剑万钧·龙神", role="神平衡")
        ally = make_unit(2, 2001, "友", y=1, hp=3000)
        engine = make_engine(unit, ally)
        handler = get_handler_for_unit(5645, unit.name)
        handler.on_battle_enter(engine, unit)
        handler.on_after_cast(engine, unit, False, [])
        self.assertEqual(unit.skill_budgets["p35_form"], 1)
        self.assertEqual(unit.vigour, 100.0)
        self.assertTrue(unit.combo_ready)
        self.assertEqual(len(ally.death_revives), 1)
        self.assertTrue(handler.get_skill_spec(engine, unit, False).support_only)

    def test_dragon_god_sword_buffs_ally(self):
        unit = make_unit(1, 5645, "神剑万钧·龙神", role="神平衡")
        ally = make_unit(2, 2001, "友", y=1)
        engine = make_engine(unit, ally)
        handler = get_handler_for_unit(5645, unit.name)
        handler.on_battle_enter(engine, unit)
        unit.skill_budgets["p35_form"] = 1
        unit.vigour = 0
        ally.vigour = 50
        ally.vigour_max = 200
        handler.on_after_cast(engine, unit, False, [])
        self.assertEqual(ally.vigour, 150.0)

    def test_golden_dragon_aura(self):
        unit = make_unit(1, 6281, "圣仪黄金·龙尊", role="神平衡")
        ally = make_unit(2, 2001, "友", y=1)
        engine = make_engine(unit, ally)
        handler = get_handler_for_unit(6281, unit.name)
        unit.flags.add("龙尊权能")
        handler.on_battle_enter(engine, unit)
        self.assertTrue(unit.has_status("受伤降低"))
        self.assertGreaterEqual(ally.shield_att, 10000.0)
        self.assertTrue(ally.has_status("防暴率提升"))

    def test_golden_dragon_after_cast(self):
        unit = make_unit(1, 6281, "圣仪黄金·龙尊", role="神平衡")
        attacker = make_unit(2, 2001, "友", y=1, role="神攻")
        engine = make_engine(unit, attacker)
        handler = get_handler_for_unit(6281, unit.name)
        handler.on_battle_enter(engine, unit)
        attacker.vigour = 0
        handler.on_after_cast(engine, unit, True, [])
        self.assertTrue(attacker.combo_ready)
        self.assertTrue(unit.has_status("集中·全体"))

    def test_golden_dragon_death_revive(self):
        unit = make_unit(1, 6281, "圣仪黄金·龙尊", role="神平衡")
        ally = make_unit(2, 2001, "友", y=1)
        engine = make_engine(unit, ally)
        handler = get_handler_for_unit(6281, unit.name)
        handler.on_battle_enter(engine, unit)
        unit.hp = 0
        handler.on_owner_death(engine, unit)
        self.assertGreater(unit.hp, 0)
        self.assertEqual(unit.skill_budgets["p35_shield"], 1)
        self.assertGreaterEqual(ally.shield_att, 10000.0)


if __name__ == "__main__":
    unittest.main()

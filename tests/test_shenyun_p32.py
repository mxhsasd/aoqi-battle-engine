"""P3 第 652 批：5773 伊桑 / 5623 超神龙。"""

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
    rule = ResonanceRule(name="test", pbid=0, threshold=8)
    return BattleEngine(
        [u for u in units if u.team_id == 0],
        [u for u in units if u.team_id == 1],
        SoulState(team_id=0, rule=rule, points=0),
        SoulState(team_id=1, rule=rule, points=0),
    )


class ShenyunP32Tests(unittest.TestCase):
    def test_isan_full_hp_pierce(self):
        unit = make_unit(1, 5773, "奇梦筑宇·伊桑")
        target = make_unit(2, 2001, "满血", team=1)
        engine = make_engine(unit, target)
        handler = get_handler_for_unit(5773, "奇梦筑宇·伊桑")
        handler.on_before_cast(engine, unit, False, [target])
        self.assertTrue(unit.has_status("伤害提升"))
        self.assertEqual(unit.pierce_rate, 1.2)

    def test_super_dragon_entry(self):
        unit = make_unit(1, 5623, "星瀚超神·龙尊")
        unit.flags.add("龙尊权能")
        engine = make_engine(unit)
        handler = get_handler_for_unit(5623, "星瀚超神·龙尊")
        handler.on_battle_enter(engine, unit)
        self.assertIn("免疫控制", unit.flags)
        self.assertEqual(unit.skill_budgets["p32_super_dragon_rounds"], 3)

    def test_super_dragon_big_round_soul_and_debuff(self):
        unit = make_unit(1, 5623, "星瀚超神·龙尊")
        front = make_unit(2, 2001, "前排", team=1, x=0, y=0)
        side = make_unit(3, 2002, "同排", team=1, x=1, y=0)
        engine = make_engine(unit, front, side)
        unit.flags.add("龙尊权能")
        unit.vigour = unit.vigour_max
        handler = get_handler_for_unit(5623, "星瀚超神·龙尊")
        handler.on_battle_enter(engine, unit)
        handler.on_big_round_start(engine, unit, 1)
        self.assertEqual(engine.souls[0].points, 2)
        self.assertTrue(front.has_status("超杀封印"))
        self.assertTrue(side.has_status("防暴率降低"))
        self.assertEqual(unit.skill_budgets["p32_super_dragon_rounds"], 2)

    def test_super_dragon_breath_and_immunity(self):
        unit = make_unit(1, 5623, "星瀚超神·龙尊")
        target = make_unit(2, 2001, "敌", team=1)
        engine = make_engine(unit, target)
        unit.flags.add("龙尊权能")
        unit.skill_budgets["p32_immunity"] = 0
        handler = get_handler_for_unit(5623, "星瀚超神·龙尊")
        handler.on_battle_enter(engine, unit)
        unit.skill_budgets["p32_immunity"] = 1
        handler.on_before_cast(engine, unit, True, [target])
        self.assertEqual(unit.skill_budgets["p32_breath"], 2)
        handler.on_after_cast(engine, unit, True, [])
        self.assertTrue(unit.has_status("免疫"))


if __name__ == "__main__":
    unittest.main()

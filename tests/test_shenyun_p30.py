"""P3 第 650 批：6001 封魔禁邪·黛安娜。"""

from __future__ import annotations

import unittest

from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.registry import get_handler_for_unit
from engine.soul import ResonanceRule, SoulState


def make_unit(uid: int, race_id: int, name: str, *, team=0, role="神速",
              vigour=0, hp=10000) -> Unit:
    return Unit(
        uid=uid, race_id=race_id, name=name, team_id=team, x=0, y=0,
        hp=hp, hp_max=hp, base_hp_max=hp, atk=1000.0, patk=1000.0, matk=1000.0,
        pdef=0.0, mdef=0.0, attr="神光", role=role, vigour=vigour,
    )


def make_engine(*units: Unit) -> BattleEngine:
    rule = ResonanceRule(name="test", pbid=0, threshold=8)
    return BattleEngine(
        [u for u in units if u.team_id == 0],
        [u for u in units if u.team_id == 1],
        SoulState(team_id=0, rule=rule, points=0),
        SoulState(team_id=1, rule=rule, points=0),
    )


class ShenyunP30Tests(unittest.TestCase):
    def test_entry_flags(self):
        unit = make_unit(1, 6001, "封魔禁邪·黛安娜")
        handler = get_handler_for_unit(6001, "封魔禁邪·黛安娜")
        handler.on_battle_enter(make_engine(unit), unit)
        self.assertIn("免疫控制", unit.flags)
        self.assertIn("非直接伤害归零", unit.flags)

    def test_after_cast_refills_and_combo(self):
        unit = make_unit(1, 6001, "封魔禁邪·黛安娜")
        enemy = make_unit(2, 2001, "敌军", team=1)
        engine = make_engine(unit, enemy)
        engine.souls[1].points = 5
        handler = get_handler_for_unit(6001, "封魔禁邪·黛安娜")
        handler.on_after_cast(engine, unit, True, [])
        self.assertEqual(unit.vigour, unit.vigour_max)
        self.assertEqual(engine.souls[1].points, 3)
        self.assertEqual(unit.combo_ready, ["p30_6001"])

    def test_resonance_four_and_eight(self):
        unit = make_unit(1, 6001, "封魔禁邪·黛安娜", role="神攻")
        speed1 = make_unit(2, 2001, "神速1", role="神速", vigour=10)
        speed2 = make_unit(3, 2002, "神速2", role="神速", vigour=30)
        master = make_unit(4, 2003, "敌通灵师", team=1, role="通灵师")
        engine = make_engine(unit, speed1, speed2, master)
        engine._last_soul_spent = 8
        handler = get_handler_for_unit(6001, "封魔禁邪·黛安娜")
        handler.on_resonance(engine, unit)
        self.assertEqual(speed1.vigour, 100)
        self.assertEqual(speed2.vigour, 100)
        self.assertTrue(master.has_status("强力迷惑"))

    def test_resonance_twelve_seals_next_enemy(self):
        unit = make_unit(1, 6001, "封魔禁邪·黛安娜")
        enemy = make_unit(2, 2001, "敌军", team=1)
        engine = make_engine(unit, enemy)
        engine._last_soul_spent = 12
        handler = get_handler_for_unit(6001, "封魔禁邪·黛安娜")
        handler.on_resonance(engine, unit)
        self.assertTrue(enemy.has_status("超杀封印"))


if __name__ == "__main__":
    unittest.main()

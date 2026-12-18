"""P3 第 648 批：6531 灵初弥梦离。"""

from __future__ import annotations

import unittest

from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.registry import get_handler_for_unit
from engine.soul import ResonanceRule, SoulState


def make_unit(uid: int, race_id: int, name: str, *, team=0, x=0, y=0,
              hp=10000, atk=1000.0, role="神攻", attr="神光") -> Unit:
    return Unit(
        uid=uid, race_id=race_id, name=name, team_id=team, x=x, y=y,
        hp=hp, hp_max=hp, base_hp_max=hp, atk=atk, patk=atk, matk=atk,
        pdef=500.0, mdef=500.0, attr=attr, role=role,
    )


def make_engine(*units: Unit) -> BattleEngine:
    rule = ResonanceRule(name="test", pbid=0, threshold=8)
    return BattleEngine(
        [unit for unit in units if unit.team_id == 0],
        [unit for unit in units if unit.team_id == 1],
        SoulState(team_id=0, rule=rule, points=0),
        SoulState(team_id=1, rule=rule, points=0),
    )


class ShenyunP28Tests(unittest.TestCase):
    def test_6531_entry_shield_and_flags(self):
        unit = make_unit(1, 6531, "灵初弥梦离")
        engine = make_engine(unit)
        handler = get_handler_for_unit(6531, "灵初弥梦离")
        handler.on_battle_enter(engine, unit)
        handler.on_big_round_start(engine, unit, 1)
        handler.on_big_round_start(engine, unit, 2)
        self.assertIn("灵初被动", unit.flags)
        self.assertEqual(unit.shield_att, int(unit.base_hp_max * 0.60))
        self.assertAlmostEqual(unit.dmg_red, 0.30)
        self.assertAlmostEqual(unit.dmg_amp, 0.30)

    def test_6531_before_cast_role_branches(self):
        unit = make_unit(1, 6531, "灵初弥梦离")
        atk = make_unit(2, 1001, "神攻", team=1, role="神攻")
        tank = make_unit(3, 1002, "神盾", team=1, role="神盾")
        atk.resist_point = 0
        tank.resist_point = 0
        engine = make_engine(unit, atk, tank)
        handler = get_handler_for_unit(6531, "灵初弥梦离")
        handler.on_before_cast(engine, unit, True, [atk])
        handler.on_before_cast(engine, unit, True, [tank])
        self.assertTrue(atk.has_status("灵力迷惑"))
        self.assertTrue(tank.has_status("受伤提升"))
        self.assertAlmostEqual(tank.get_total_dmg_amp() - tank.dmg_amp, 1.50)

    def test_6531_resist_cancels_status(self):
        unit = make_unit(1, 6531, "灵初弥梦离")
        target = make_unit(2, 1001, "神攻", team=1, role="神攻")
        target.resist_point = 264.0
        engine = make_engine(unit, target)
        handler = get_handler_for_unit(6531, "灵初弥梦离")
        handler.on_before_cast(engine, unit, True, [target])
        self.assertFalse(target.has_status("灵力迷惑"))
        self.assertEqual(target.resist_point, 0.0)

    def test_6531_column_seeds(self):
        unit = make_unit(1, 6538, "灵初弥梦离", x=3)
        ally = make_unit(2, 1001, "友军", team=0, x=3)
        enemy = make_unit(3, 1002, "敌军", team=1, x=3)
        engine = make_engine(unit, ally, enemy)
        handler = get_handler_for_unit(6538, "灵初弥梦离")
        handler.on_before_cast(engine, unit, True, [enemy])
        for target in (unit, ally, enemy):
            names = [s.name for s in target.statuses]
            self.assertGreaterEqual(names.count("气势之种"), 3)
            self.assertGreaterEqual(names.count("灵盾之种"), 3)

    def test_6531_periodic_boost(self):
        unit = make_unit(1, 6531, "灵初弥梦离")
        engine = make_engine(unit)
        handler = get_handler_for_unit(6531, "灵初弥梦离")
        handler.on_battle_enter(engine, unit)
        before = unit.dmg_red
        for _ in range(3):
            handler.on_full_turn_end(engine, unit, 0)
        self.assertAlmostEqual(unit.dmg_red - before, 0.15)


if __name__ == "__main__":
    unittest.main()
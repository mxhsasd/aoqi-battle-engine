"""P3 第 656 批：6025 秩序龙尊、6586 不休。"""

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


class ShenyunP36Tests(unittest.TestCase):
    def test_order_longzun_entry(self):
        unit = make_unit(1, 6025, "律则秩序·龙尊", role="神平衡")
        engine = make_engine(unit)
        handler = get_handler_for_unit(6025, unit.name)
        handler.on_battle_enter(engine, unit)
        self.assertEqual(len(unit.death_revives), 2)
        self.assertIn("龙尊权能", unit.flags)
        self.assertEqual(unit.skill_budgets["p36_soul"], 3)
        self.assertTrue(any(u.is_envoy for u in engine.sides[0].units))

    def test_order_longzun_super_triggers_pursuit(self):
        unit = make_unit(1, 6025, "律则秩序·龙尊", role="神平衡")
        engine = make_engine(unit)
        handler = get_handler_for_unit(6025, unit.name)
        handler.on_battle_enter(engine, unit)
        handler.on_after_cast(engine, unit, True, [])
        self.assertEqual(unit.skill_budgets["p36_soul"], 2)

    def test_order_longzun_envoy_absorbs_soul(self):
        unit = make_unit(1, 6025, "律则秩序·龙尊", role="神平衡")
        enemy = make_unit(2, 2001, "敌", team=1)
        engine = make_engine(unit, enemy)
        handler = get_handler_for_unit(6025, unit.name)
        handler.on_battle_enter(engine, unit)
        envoy = next(u for u in engine.sides[0].units if u.is_envoy)
        before = engine.souls[1].points
        handler.on_after_cast(engine, envoy, False, [])
        self.assertEqual(engine.souls[1].points, before - 1)

    def test_order_longzun_authority_converts_attr(self):
        unit = make_unit(1, 6025, "律则秩序·龙尊", role="神平衡")
        target = make_unit(2, 2001, "敌", team=1, attr="神光")
        engine = make_engine(unit, target)
        handler = get_handler_for_unit(6025, unit.name)
        handler.on_battle_enter(engine, unit)
        original = target.attr
        handler.on_before_cast(engine, unit, True, [target])
        self.assertNotEqual(target.attr, original)

if __name__ == "__main__":
    unittest.main()

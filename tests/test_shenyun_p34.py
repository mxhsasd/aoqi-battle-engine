"""P3 第 654 批：5944/5952 伏妖、6240/6248 吞天。"""

from __future__ import annotations

import unittest
from types import SimpleNamespace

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


class ShenyunP34Tests(unittest.TestCase):
    def test_fuyao_entry_and_uses(self):
        unit = make_unit(1, 5944, "焚焰虚无·伏妖")
        engine = make_engine(unit)
        handler = get_handler_for_unit(5944, "焚焰虚无·伏妖")
        handler.on_battle_enter(engine, unit)
        self.assertIn("免疫无法行动", unit.flags)
        self.assertEqual(unit.skill_budgets["p34_ghost_uses"], 3)
        high = make_unit(2, 5952, "焚灭虚无·伏妖")
        handler2 = get_handler_for_unit(5952, "焚灭虚无·伏妖")
        handler2.on_battle_enter(engine, high)
        self.assertEqual(high.skill_budgets["p34_ghost_uses"], 6)

    def test_fuyao_grip_and_immune_soul(self):
        unit = make_unit(1, 5944, "焚焰虚无·伏妖")
        target = make_unit(2, 2001, "敌", team=1)
        target.immunity = 0
        engine = make_engine(unit, target)
        handler = get_handler_for_unit(5944, "焚焰虚无·伏妖")
        handler.on_battle_enter(engine, unit)
        handler.on_after_cast(engine, unit, False, [SimpleNamespace(target=target)])
        self.assertTrue(target.has_status("强力枷锁"))
        self.assertEqual(unit.skill_budgets["p34_ghost_uses"], 2)

    def test_fuyao_first_hit_grip(self):
        unit = make_unit(1, 5944, "焚焰虚无·伏妖")
        attacker = make_unit(2, 2001, "敌", team=1)
        engine = make_engine(unit, attacker)
        handler = get_handler_for_unit(5944, "焚焰虚无·伏妖")
        handler.on_battle_enter(engine, unit)
        handler.on_being_hit(engine, unit, attacker, None, False)
        self.assertTrue(attacker.has_status("强力枷锁"))
        self.assertEqual(unit.skill_budgets["p34_ghost_first_hit"], 1)

    def test_tuntian_tide_transform(self):
        unit = make_unit(1, 6240, "怒潮倾宙·兰德斯")
        ally = make_unit(2, 2001, "友", y=1)
        engine = make_engine(unit, ally)
        handler = get_handler_for_unit(6240, "怒潮倾宙·兰德斯")
        handler.on_battle_enter(engine, unit)
        handler.on_ally_being_hit(engine, unit, None, ally, None, False)
        self.assertIn("变身", ally.flags)
        self.assertEqual(ally.shield_att, 800000.0)
        self.assertEqual(unit.skill_budgets["p34_tide"], 0)

    def test_tuntian_revives_dead_ally(self):
        unit = make_unit(1, 6240, "怒潮倾宙·兰德斯")
        dead = make_unit(2, 2001, "亡友")
        dead.hp = 0
        engine = make_engine(unit, dead)
        handler = get_handler_for_unit(6240, "怒潮倾宙·兰德斯")
        handler.on_battle_enter(engine, unit)
        handler.on_after_cast(engine, unit, False, [])
        self.assertTrue(dead.alive)
        self.assertEqual(dead.hp, dead.hp_max)

    def test_tuntian_resonance_tide(self):
        unit = make_unit(1, 6248, "怒海倾宙·兰德斯")
        engine = make_engine(unit)
        handler = get_handler_for_unit(6248, "怒海倾宙·兰德斯")
        handler.on_battle_enter(engine, unit)
        unit.skill_budgets["p34_tide"] = 0
        handler.on_resonance(engine, unit)
        self.assertEqual(unit.skill_budgets["p34_tide"], 1)


if __name__ == "__main__":
    unittest.main()
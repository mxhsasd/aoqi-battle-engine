"""P3 高条数批次：5732/5733 神运双生白龙/黑龙。"""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from engine.damage import HitResult
from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.registry import get_handler_for_unit
from engine.soul import ResonanceRule, SoulState


def make_unit(uid: int, race_id: int, name: str, *, team=0, x=0, y=0,
              hp=10000, atk=1000.0, pdef=0.0, mdef=0.0, role="神攻",
              attr="神光") -> Unit:
    return Unit(
        uid=uid, race_id=race_id, name=name, team_id=team, x=x, y=y,
        hp=hp, hp_max=hp, base_hp_max=hp, atk=atk, patk=atk, matk=atk,
        pdef=pdef, mdef=mdef, attr=attr, role=role,
    )


def make_engine(*units: Unit) -> BattleEngine:
    rule = ResonanceRule(name="test", pbid=0, threshold=8)
    return BattleEngine(
        [unit for unit in units if unit.team_id == 0],
        [unit for unit in units if unit.team_id == 1],
        SoulState(team_id=0, rule=rule, points=0),
        SoulState(team_id=1, rule=rule, points=0),
    )


class ShenyunP29Tests(unittest.TestCase):
    def test_white_entry_revives_and_shengcai(self):
        unit = make_unit(1, 5732, "神运双生白龙")
        ally = make_unit(2, 1001, "友军")
        unit.flags.add("龙尊权能")
        engine = make_engine(unit, ally)
        handler = get_handler_for_unit(5732, "神运双生白龙")
        handler.on_battle_enter(engine, unit)
        handler.on_big_round_start(engine, unit, 1)
        handler.on_big_round_start(engine, unit, 2)
        self.assertEqual(len(unit.death_revives), 2)
        self.assertEqual(unit.skill_budgets["shengcai"], 2)
        self.assertEqual(ally.skill_budgets["shengcai"], 2)

    def test_white_super_revives_dead(self):
        unit = make_unit(1, 5732, "神运双生白龙")
        dead1 = make_unit(2, 1001, "高战死亡")
        dead2 = make_unit(3, 1002, "低战死亡")
        dead1.atk = 3000.0
        dead1.hp = 0
        dead2.hp = 0
        engine = make_engine(unit, dead1, dead2)
        handler = get_handler_for_unit(5732, "神运双生白龙")
        handler.on_battle_enter(engine, unit)
        handler.on_after_cast(engine, unit, True, [])
        self.assertTrue(dead1.alive)
        self.assertTrue(dead2.alive)
        self.assertEqual(unit.skill_budgets["p29_white_revive_casts"], 2)

    def test_white_shengcai_consumption_awards(self):
        unit = make_unit(1, 5732, "神运双生白龙")
        actor = make_unit(2, 1001, "友军")
        unit.skill_budgets["shengcai"] = 0
        actor.skill_budgets["shengcai"] = 2
        unit.vigour = 0
        engine = make_engine(unit, actor)
        handler = get_handler_for_unit(5732, "神运双生白龙")
        before = engine.souls[0].points
        handler.on_ally_after_cast(engine, unit, actor, False, [])
        self.assertEqual(engine.souls[0].points, before + 2)
        self.assertEqual(unit.vigour, 100)
        self.assertEqual(len(unit.death_revives), 1)

    def test_black_normal_consumes_sin(self):
        unit = make_unit(1, 5733, "神运双生黑龙")
        target = make_unit(2, 2001, "敌军", team=1)
        engine = make_engine(unit, target)
        handler = get_handler_for_unit(5733, "神运双生黑龙")
        unit.skill_budgets["p29_black_sin"] = 1
        handler.on_after_cast(engine, unit, False, [SimpleNamespace(died=False)])
        self.assertEqual(unit.skill_budgets["p29_black_sin"], 0)
        self.assertLess(target.hp, target.hp_max)

    def test_black_super_consumes_three_targets(self):
        unit = make_unit(1, 5733, "神运双生黑龙")
        enemies = [make_unit(i, 2000 + i, f"敌{i}", team=1) for i in range(1, 4)]
        engine = make_engine(unit, *enemies)
        handler = get_handler_for_unit(5733, "神运双生黑龙")
        unit.skill_budgets["p29_black_sin"] = 3
        handler.on_after_cast(engine, unit, True, [SimpleNamespace(died=False)])
        self.assertEqual(unit.skill_budgets["p29_black_sin"], 0)
        self.assertTrue(all(u.hp < u.hp_max for u in enemies))

    def test_black_kill_grants_no_damage(self):
        unit = make_unit(1, 5733, "神运双生黑龙")
        engine = make_engine(unit)
        handler = get_handler_for_unit(5733, "神运双生黑龙")
        handler.on_after_cast(engine, unit, False, [SimpleNamespace(died=True)])
        self.assertEqual(unit.no_damage, 1)
        self.assertEqual(unit.skill_budgets["p29_black_no_damage_left"], 2)


if __name__ == "__main__":
    unittest.main()

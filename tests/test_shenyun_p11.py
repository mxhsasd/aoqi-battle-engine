import unittest
from types import SimpleNamespace

from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.registry import REGISTRY
from engine.soul import SoulState, get_resonance_rule


def make_unit(uid, race_id, name, team=0, *, x=0, y=0, hp=1_000_000.0,
              atk=100_000.0, attr="27", **kw):
    return Unit(
        uid=uid, race_id=race_id, name=name, team_id=team, x=x, y=y, attr=attr,
        hp=hp, hp_max=kw.pop("hp_max", hp), base_hp_max=kw.pop("base_hp_max", hp),
        atk=atk, patk=atk, matk=atk, pdef=10_000.0, mdef=10_000.0,
        def_val=10_000.0, **kw,
    )


def make_engine(unit, enemies):
    return BattleEngine(
        [unit], enemies,
        soul0=SoulState(0, get_resonance_rule(220483)),
        soul1=SoulState(1, get_resonance_rule(220489)),
    )


class ShenyunP11Tests(unittest.TestCase):
    def test_6350_uses_ailing_mechanism(self):
        unit = make_unit(1, 6350, "双灵誓约·爱灵")
        enemy = make_unit(101, 9001, "满血敌", team=1, hp=1_000_000.0)
        engine = make_engine(unit, [enemy])
        handler = REGISTRY[6350]
        handler.on_before_cast(engine, unit, False, [enemy])
        self.assertGreater(unit.dmg_amp, 0)
        unit.hp = 100.0
        unit.statuses.append(SimpleNamespace(name="眩晕"))
        handler.on_resonance(engine, unit)
        self.assertEqual(unit.hp, unit.hp_max)

    def test_6368_shield_break_and_damage_immunity(self):
        unit = make_unit(1, 6368, "逆风执剑·阿特拉斯", x=0, y=0)
        enemy = make_unit(101, 9001, "神盾敌", team=1, x=0, y=0, role="神盾")
        engine = make_engine(unit, [enemy])
        handler = REGISTRY[6368]
        handler.on_battle_enter(engine, unit)
        self.assertTrue(enemy.has_status("逐风猎印"))
        handler.on_before_cast(engine, unit, True, [enemy])
        self.assertIn("无视保命", unit.flags)
        self.assertTrue(enemy.has_status("变身封印"))
        unit.skill_budgets["_cast_vigour_used"] = 200
        handler.on_after_cast(engine, unit, True, [])
        self.assertEqual(unit.no_damage, 2)

    def test_6469_last_row_target_and_death_revive(self):
        unit = make_unit(1, 6469, "影矢黑骑士·布莱德")
        enemy1 = make_unit(101, 9001, "前排", team=1, x=0, y=0)
        enemy2 = make_unit(102, 9002, "后排", team=1, x=1, y=0)
        engine = make_engine(unit, [enemy1, enemy2])
        handler = REGISTRY[6469]
        handler.on_battle_enter(engine, unit)
        self.assertTrue(enemy2.has_status("黑暗侵蚀"))
        spec = handler.get_skill_spec(engine, unit, True)
        targets = handler.select_targets(engine, unit, True, spec, engine.sides[1])
        self.assertEqual([t.uid for t in targets], [102])
        self.assertTrue(unit.death_revives)


if __name__ == "__main__":
    unittest.main()

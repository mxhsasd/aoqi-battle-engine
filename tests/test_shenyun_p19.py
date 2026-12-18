import unittest

from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.registry import REGISTRY
from engine.soul import SoulState, get_resonance_rule


def make_unit(uid, race_id, name, team=0, *, x=0, y=0, hp=1_000_000.0,
              atk=100_000.0, attr="27", **kw):
    kw.setdefault("summoned_entered", True)
    return Unit(
        uid=uid, race_id=race_id, name=name, team_id=team, x=x, y=y, attr=attr,
        hp=hp, hp_max=kw.pop("hp_max", hp), base_hp_max=kw.pop("base_hp_max", hp),
        atk=atk, patk=atk, matk=atk, pdef=10_000.0, mdef=10_000.0,
        def_val=10_000.0, **kw,
    )


def make_engine(units, enemies):
    return BattleEngine(
        units, enemies,
        soul0=SoulState(0, get_resonance_rule(220483)),
        soul1=SoulState(1, get_resonance_rule(220489)),
    )


class ShenyunP19Tests(unittest.TestCase):
    def test_all_four_registered(self):
        for pid in (5238, 5904, 5432, 5676):
            self.assertIn(pid, REGISTRY)

    def test_5238_dragon_authority_and_clone(self):
        unit = make_unit(1, 5238, "神运王者龙尊")
        engine = make_engine([unit], [make_unit(101, 9001, "敌", team=1)])
        REGISTRY[5238].on_battle_enter(engine, unit)
        self.assertIn("龙尊权能", unit.flags)
        self.assertGreaterEqual(len(engine.sides[0].units), 3)

    def test_5904_revives_and_soul_suppression(self):
        unit = make_unit(1, 5904, "神运神暗正理")
        engine = make_engine([unit], [])
        handler = REGISTRY[5904]
        handler.on_battle_enter(engine, unit)
        self.assertEqual(len(unit.death_revives), 2)
        engine.souls[0].points = 5
        handler.on_owner_death(engine, unit)
        self.assertEqual(engine.souls[0].points, 3)

    def test_5432_resonance_tiers(self):
        unit = make_unit(1, 5432, "神运钻石尼莫妮")
        engine = make_engine([unit], [])
        handler = REGISTRY[5432]
        engine._last_soul_spent = 12
        handler.on_resonance(engine, unit)
        self.assertEqual(unit.skill_budgets["nemo5432_combo"], 1)
        self.assertTrue(any(s.name == "免伤" for s in unit.statuses))
        self.assertTrue(any(s.name == "嘲讽" for s in unit.statuses))

    def test_5676_shield_and_devour_layers(self):
        unit = make_unit(1, 5676, "神运薄伽丘")
        unit.matk = 200_000.0
        enemy = make_unit(101, 9001, "敌", team=1)
        engine = make_engine([unit], [enemy])
        handler = REGISTRY[5676]
        handler.on_battle_enter(engine, unit)
        self.assertGreater(unit.shield_att, 0)
        handler._devour(engine, unit, enemy)
        self.assertEqual(unit.skill_budgets["boccaccio5676_layers"], 1)
        self.assertGreaterEqual(unit.dmg_red, 0.60)


if __name__ == "__main__":
    unittest.main()

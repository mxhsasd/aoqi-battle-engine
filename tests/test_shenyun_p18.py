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


class ShenyunP18Tests(unittest.TestCase):
    def test_all_four_registered(self):
        for pid in (5990, 6209, 6340, 5780):
            self.assertIn(pid, REGISTRY)

    def test_5990_super_shield_and_focus(self):
        unit = make_unit(1, 5990, "虚构之神·奈非利塔", attr="神光")
        unit.flags.add("龙尊权能")
        engine = make_engine([unit], [make_unit(101, 9001, "敌", team=1)])
        handler = REGISTRY[5990]
        handler.on_battle_enter(engine, unit)
        self.assertGreaterEqual(unit.dmg_red, 0.60)
        before = unit.shield_att
        handler.on_after_cast(engine, unit, True, [])
        self.assertGreater(unit.shield_att, before)
        self.assertEqual(unit.focus, "集中·全体")
        self.assertEqual(unit.skill_budgets["p18_xin"], 2)

    def test_6209_resonance_tiers(self):
        unit = make_unit(1, 6209, "罪渊帝狱·但丁")
        enemy = make_unit(101, 9001, "敌", team=1)
        engine = make_engine([unit], [enemy])
        unit.skill_budgets["dante_tianzai"] = 0
        engine._last_soul_spent = 12
        handler = REGISTRY[6209]
        handler.on_resonance(engine, unit)
        self.assertEqual(unit.skill_budgets["dante_tianzai"], 3)
        self.assertTrue(any(u.shield_att >= 600000 for u in [unit]))

    def test_6340_inherits_ailing_behavior(self):
        unit = make_unit(1, 6340, "炽焰誓约·爱灵")
        enemy = make_unit(101, 9001, "满血敌", team=1, x=0, y=0)
        engine = make_engine([unit], [enemy])
        handler = REGISTRY[6340]
        handler.on_battle_enter(engine, unit)
        self.assertIn("免疫初级负面", unit.flags)
        self.assertEqual(handler.get_skill_spec(engine, unit, True).mult_pct, 200.0)

    def test_5780_super_destroy_ticks(self):
        unit = make_unit(1, 5780, "焚业·无烬龙尊", attr="神光")
        unit.flags.add("龙尊权能")
        enemies = [make_unit(101, 9001, "敌1", team=1, x=0, y=0),
                   make_unit(102, 9001, "敌2", team=1, x=1, y=0)]
        engine = make_engine([unit], enemies)
        handler = REGISTRY[5780]
        handler.on_battle_enter(engine, unit)
        handler.on_after_cast(engine, unit, True, [])
        self.assertEqual(unit.skill_budgets["wujin5780_triggers"], 1)


if __name__ == "__main__":
    unittest.main()

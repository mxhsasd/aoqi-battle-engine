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


class ShenyunP20Tests(unittest.TestCase):
    def test_all_four_registered(self):
        for pid in (6532, 6645, 6203, 6197):
            self.assertIn(pid, REGISTRY)

    def test_6532_shield_boost_and_seeds(self):
        unit = make_unit(1, 6532, "灵初溯游洄梦·弥梦离")
        enemy = make_unit(101, 9001, "敌", team=1)
        engine = make_engine([unit], [enemy])
        handler = REGISTRY[6532]
        handler.on_battle_enter(engine, unit)
        handler.on_big_round_start(engine, unit)
        self.assertGreater(unit.shield_att, 0)
        handler.on_after_cast(engine, unit, True, [])
        self.assertTrue(any(s.name == "气势之种" for s in enemy.statuses))

    def test_6645_three_segments_and_crit(self):
        unit = make_unit(1, 6645, "灵初御界次元·龙尊")
        unit.flags.add("龙尊权能")
        engine = make_engine([unit], [make_unit(101, 9001, "敌", team=1)])
        handler = REGISTRY[6645]
        before = unit.crit_mult
        handler.on_before_cast(engine, unit, True, [])
        self.assertEqual(handler.get_skill_spec(engine, unit, True).segments, 3)
        self.assertGreater(unit.crit_mult, before)

    def test_6203_diamond_resonance(self):
        unit = make_unit(1, 6203, "神运钻石但丁")
        engine = make_engine([unit], [])
        engine._last_soul_spent = 12
        REGISTRY[6203].on_resonance(engine, unit)
        self.assertGreater(unit.shield_att, 0)

    def test_6197_refill_and_destroy(self):
        unit = make_unit(1, 6197, "神运神光诺雅")
        enemy = make_unit(101, 9001, "敌", team=1)
        engine = make_engine([unit], [enemy])
        unit.vigour = 0
        REGISTRY[6197].on_after_cast(engine, unit, True, [])
        self.assertEqual(unit.vigour, unit.vigour_max)

if __name__ == "__main__":
    unittest.main()

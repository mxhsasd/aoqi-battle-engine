import unittest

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


class ShenyunP12Tests(unittest.TestCase):
    def test_all_eight_registered(self):
        for pid in (5313, 5385, 5502, 5512, 5541, 5839, 5871, 6366):
            self.assertIn(pid, REGISTRY)

    def test_5313_gets_immune_and_creation_flag(self):
        unit = make_unit(1, 5313, "造物纪元·以撒")
        engine = make_engine(unit, [make_unit(101, 9001, "敌", team=1)])
        REGISTRY[5313].on_battle_enter(engine, unit)
        self.assertTrue(unit.has_status("免疫"))
        self.assertIn("造物晋升", unit.flags)

    def test_5385_arena_grants_specialization(self):
        unit = make_unit(1, 5385, "糖果屋·格莱特")
        engine = make_engine(unit, [make_unit(101, 9001, "敌", team=1)])
        REGISTRY[5385].on_battle_enter(engine, unit)
        self.assertIn("竞技专精", unit.flags)
        self.assertIn("非直接伤害归零", unit.flags)

    def test_5502_marks_male_prince(self):
        unit = make_unit(1, 5502, "花间精灵·拇指姑娘", gender="女")
        prince = make_unit(2, 9001, "男队友", gender="男", fight_power=500.0)
        engine = make_engine(unit, [make_unit(101, 9001, "敌", team=1)])
        engine.sides[0].units.append(prince)
        REGISTRY[5502].on_battle_enter(engine, unit)
        self.assertTrue(unit.has_status("花海觅爱"))
        self.assertTrue(prince.has_status("花海王子"))

    def test_5839_round_start_souls(self):
        unit = make_unit(1, 5839, "时驭王者·时空", role="神攻")
        engine = make_engine(unit, [make_unit(101, 9001, "敌", team=1)])
        before = engine.souls[0].points
        REGISTRY[5839].on_big_round_start(engine, unit, 1)
        self.assertGreaterEqual(engine.souls[0].points, before)

    def test_6366_has_two_revives(self):
        unit = make_unit(1, 6366, "杀神铸魂·死令")
        engine = make_engine(unit, [make_unit(101, 9001, "敌", team=1)])
        REGISTRY[6366].on_battle_enter(engine, unit)
        self.assertEqual(len(unit.death_revives), 2)


if __name__ == "__main__":
    unittest.main()

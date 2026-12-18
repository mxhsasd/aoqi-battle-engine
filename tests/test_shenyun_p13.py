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


def make_engine(unit, enemies):
    return BattleEngine(
        [unit], enemies,
        soul0=SoulState(0, get_resonance_rule(220483)),
        soul1=SoulState(1, get_resonance_rule(220489)),
    )


class ShenyunP13Tests(unittest.TestCase):
    def test_all_eight_registered(self):
        for pid in (5234, 5549, 5919, 5933, 5972, 5987, 6024, 6217):
            self.assertIn(pid, REGISTRY)

    def test_5234_marks_same_row_enemies(self):
        unit = make_unit(1, 5234, "梦幻星宴·灰姑娘", x=0, y=0)
        enemy = make_unit(101, 9001, "敌", team=1, x=1, y=0)
        engine = make_engine(unit, [enemy])
        REGISTRY[5234].on_battle_enter(engine, unit)
        self.assertTrue(enemy.has_status("崩甲"))
        self.assertIn("竞技专精", unit.flags)

    def test_5549_gets_revive_and_extra_damage(self):
        unit = make_unit(1, 5549, "辉映溯梦·王者")
        enemy = make_unit(101, 9001, "敌", team=1, x=2, y=0)
        engine = make_engine(unit, [enemy])
        REGISTRY[5549].on_battle_enter(engine, unit)
        self.assertEqual(len(unit.death_revives), 1)
        REGISTRY[5549].on_after_cast(engine, unit, True, [])
        self.assertTrue(enemy.has_status("额外伤害·Ⅲ"))

    def test_5933_reduces_same_row_vigour(self):
        unit = make_unit(1, 5933, "冥灭魔神·修尔", x=0, y=0)
        enemy = make_unit(101, 9001, "敌", team=1, x=1, y=0, vigour=100, vigour_max=200)
        engine = make_engine(unit, [enemy])
        REGISTRY[5933].on_battle_enter(engine, unit)
        self.assertEqual(enemy.vigour, 65)

    def test_6024_starts_with_dodge_stack(self):
        unit = make_unit(1, 6024, "寒冽冰锋·白虎")
        engine = make_engine(unit, [make_unit(101, 9001, "敌", team=1)])
        REGISTRY[6024].on_battle_enter(engine, unit)
        self.assertTrue(unit.has_status("沉着闪避"))

    def test_6217_has_damage_reduction_and_taunt(self):
        unit = make_unit(1, 6217, "神狱禁灭·路因加德")
        engine = make_engine(unit, [make_unit(101, 9001, "敌", team=1)])
        REGISTRY[6217].on_battle_enter(engine, unit)
        self.assertGreaterEqual(unit.dmg_red, 0.60)
        self.assertTrue(unit.has_status("集中·全体"))


if __name__ == "__main__":
    unittest.main()

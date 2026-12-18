import unittest
from types import SimpleNamespace

from engine.models import EffectTier, StatusInstance, Unit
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


class ShenyunP17Tests(unittest.TestCase):
    def test_all_five_registered(self):
        for pid in (6465, 6231, 5406, 5285, 6641):
            self.assertIn(pid, REGISTRY)

    def test_5285_kill_counter_triggers_fate(self):
        unit = make_unit(1, 5285, "不朽天命·我自不休", attr="神光")
        owner = make_unit(2, 9001, "通灵师", x=1, y=0)
        enemy = make_unit(101, 9001, "敌", team=1, attr="神暗")
        engine = make_engine([unit, owner], [enemy])
        engine.souls[0].owner_uid = owner.uid
        engine.souls[1].owner_uid = enemy.uid
        unit.flags.add("龙尊权能")
        handler = REGISTRY[5285]
        handler.on_battle_enter(engine, unit)
        self.assertIn("命运维度·诛", unit.flags)
        hit = SimpleNamespace(died=True, revived=False)
        handler.on_after_hit(engine, unit, enemy, hit, True)
        handler.on_after_hit(engine, unit, enemy, hit, True)
        handler.on_after_cast(engine, unit, True, [])
        self.assertTrue(owner.has_status("命运骤临"))

    def test_5406_vigour_lock_and_counter_soul(self):
        unit = make_unit(1, 5406, "灼天焚寂·次元龙", attr="神光")
        enemy = make_unit(101, 9001, "敌", team=1, attr="神暗")
        engine = make_engine([unit], [enemy])
        engine.souls[1].points = 10
        handler = REGISTRY[5406]
        handler.on_battle_enter(engine, unit)
        before_soul = engine.souls[1].points
        handler.on_after_hit(engine, unit, enemy,
                             SimpleNamespace(kind=SimpleNamespace(name="ATTACK"),
                                             countered=True, died=False,
                                             revived=False), True)
        self.assertEqual(engine.souls[1].points, before_soul - 1)
        unit.skill_budgets["_cast_vigour_used"] = 250
        handler.on_after_cast(engine, unit, True, [])
        self.assertTrue(any(u.has_status("强力枷锁")
                            for u in engine.sides[1].alive_units()))

    def test_6231_revives_and_full_vigour(self):
        unit = make_unit(1, 6231, "神宪王者·秩序", vigour=10, vigour_max=200)
        enemy = make_unit(101, 9001, "敌", team=1)
        engine = make_engine([unit], [enemy])
        engine.souls[1].points = 10
        handler = REGISTRY[6231]
        handler.on_battle_enter(engine, unit)
        self.assertEqual(len(unit.death_revives), 2)
        before_soul = engine.souls[1].points
        handler.on_after_cast(engine, unit, True, [])
        self.assertEqual(unit.vigour, 200)
        self.assertEqual(engine.souls[1].points, before_soul - 3)

    def test_6465_order_marks_and_taunt(self):
        unit = make_unit(1, 6465, "裁律龙皇·阿瑞斯", x=0, y=0)
        enemies = [
            make_unit(101, 9001, "敌1", team=1, x=0, y=0),
            make_unit(102, 9001, "敌2", team=1, x=1, y=0),
        ]
        engine = make_engine([unit], enemies)
        handler = REGISTRY[6465]
        handler.on_battle_enter(engine, unit)
        handler.on_after_hit(engine, unit, enemies[0], None, False)
        handler.on_after_hit(engine, unit, enemies[1], None, False)
        self.assertTrue(unit.taunt)
        self.assertTrue(enemies[0].has_status("秩序之灵"))
        self.assertTrue(enemies[1].has_status("秩序之灵"))

    def test_6641_element_boost_and_marks(self):
        unit = make_unit(1, 6641, "命尽葬神·我自不动", role="神攻")
        speed1 = make_unit(2, 9001, "速1", role="神速", x=0, y=0)
        speed2 = make_unit(3, 9001, "速2", role="神速", x=1, y=1)
        attack1 = make_unit(4, 9001, "攻1", role="神攻", x=0, y=2)
        engine = make_engine([unit, speed1, speed2, attack1], [make_unit(101, 9001, "敌", team=1)])
        handler = REGISTRY[6641]
        before = unit.atk
        handler.on_battle_enter(engine, unit)
        handler.activate_element_skill(engine, unit)
        self.assertEqual(unit.atk, before + 50000)
        self.assertTrue(speed1.has_status("葬神不息"))
        self.assertTrue(attack1.has_status("命尽无常"))


if __name__ == "__main__":
    unittest.main()

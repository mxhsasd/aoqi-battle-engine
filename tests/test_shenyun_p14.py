import unittest

from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.registry import REGISTRY
from engine.skills.shenyun_p5 import _add_status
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


class ShenyunP14Tests(unittest.TestCase):
    def test_all_eight_registered(self):
        for pid in (5350, 5355, 5568, 6307, 6372, 6449, 6454, 6456):
            self.assertIn(pid, REGISTRY)

    def test_5350_team_buff_and_revive(self):
        unit = make_unit(1, 5350, "天绝寂灭·薄伽丘")
        ally = make_unit(2, 9001, "友", x=1, y=0)
        engine = make_engine([unit, ally], [make_unit(101, 9001, "敌", team=1)])
        REGISTRY[5350].on_battle_enter(engine, unit)
        self.assertEqual(len(unit.death_revives), 1)
        self.assertGreater(ally.hp_max, 1_000_000)
        self.assertGreater(ally.atk, 100_000)

    def test_5350_transfers_once_per_hit(self):
        unit = make_unit(1, 5350, "天绝寂灭·薄伽丘")
        ally = make_unit(2, 9001, "友", x=1, y=0)
        engine = make_engine([unit, ally], [make_unit(101, 9001, "敌", team=1)])
        handler = REGISTRY[5350]
        handler.on_battle_enter(engine, unit)
        _add_status(ally, "免伤", turns=1, timing="hits", source=ally, polarity="buff")
        handler.on_ally_being_hit(engine, unit, engine.sides[1].units[0], ally, None, False)
        self.assertTrue(unit.has_status("免伤"))
        self.assertFalse(ally.has_status("免伤"))

    def test_5355_authority_and_luck(self):
        unit = make_unit(1, 5355, "运游神渊·我自不休", hp=2_000_000)
        dragon = make_unit(2, 9001, "龙尊友", x=1, y=0, fight_power=9999)
        engine = make_engine([unit, dragon], [make_unit(101, 9001, "敌", team=1)])
        handler = REGISTRY[5355]
        handler.on_battle_enter(engine, unit)
        self.assertEqual(unit.skill_budgets["bubai_luck"], 3)
        self.assertIn("龙尊权能", dragon.flags)
        handler.on_after_cast(engine, unit, True, [])
        self.assertEqual(unit.skill_budgets["bubai_luck"], 5)

    def test_5568_targets_last_enemy_and_element(self):
        unit = make_unit(1, 5568, "神运钻石诺雅")
        near = make_unit(101, 9001, "近", team=1, x=0, y=0)
        far = make_unit(102, 9001, "远", team=1, x=4, y=4)
        engine = make_engine([unit], [near, far])
        handler = REGISTRY[5568]
        handler.on_battle_enter(engine, unit)
        targets = handler.select_targets(engine, unit, True, handler.get_skill_spec(engine, unit, True), engine.sides[1])
        self.assertEqual({u.uid for u in targets}, {near.uid, far.uid})
        handler.activate_element_skill(engine, unit)
        self.assertTrue(unit.has_status("元素活化"))

    def test_6307_super_grants_three_revives(self):
        unit = make_unit(1, 6307, "神运小路因")
        engine = make_engine([unit], [make_unit(101, 9001, "敌", team=1)])
        handler = REGISTRY[6307]
        handler.on_battle_enter(engine, unit)
        handler.on_after_cast(engine, unit, True, [])
        self.assertEqual(len(unit.death_revives), 3)

    def test_6372_miracle_new_star_and_spec(self):
        unit = make_unit(1, 6372, "神运奇迹·诺亚")
        allies = [unit] + [make_unit(i + 2, 9001, "神运奇迹·友", x=i + 1, y=0) for i in range(4)]
        engine = make_engine(allies, [make_unit(101, 9001, "敌", team=1)])
        handler = REGISTRY[6372]
        handler.on_battle_enter(engine, unit)
        self.assertTrue(any("奇迹新星" in u.flags for u in allies))
        spec = handler.get_skill_spec(engine, unit, True)
        self.assertTrue(spec.total_share)
        self.assertEqual(spec.target_count, 3)

    def test_6449_doubles_hp_and_shields(self):
        unit = make_unit(1, 6449, "神运奇迹·阿瑞斯", hp=1_000_000)
        engine = make_engine([unit], [make_unit(101, 9001, "敌", team=1)])
        handler = REGISTRY[6449]
        handler.on_battle_enter(engine, unit)
        self.assertEqual(unit.hp_max, 2_000_000)
        handler.on_after_cast(engine, unit, True, [])
        self.assertGreater(unit.shield_bb, 0)

    def test_6454_drains_front_vigour(self):
        unit = make_unit(1, 6454, "神运奇迹·修尔", x=0, y=1)
        enemy = make_unit(101, 9001, "敌", team=1, x=1, y=1, vigour=100, vigour_max=200)
        engine = make_engine([unit], [enemy])
        REGISTRY[6454].on_battle_enter(engine, unit)
        self.assertEqual(enemy.vigour, 0)

    def test_6456_stealth_and_wisdom(self):
        unit = make_unit(1, 6456, "神运奇迹·帝释天")
        engine = make_engine([unit], [make_unit(101, 9001, "敌", team=1)])
        REGISTRY[6456].on_battle_enter(engine, unit)
        self.assertIn("隐身", unit.flags)
        self.assertEqual(unit.skill_budgets["xingshen_zhihui"], 2)


if __name__ == "__main__":
    unittest.main()

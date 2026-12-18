import unittest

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


class ShenyunP16Tests(unittest.TestCase):
    def test_all_four_registered(self):
        for pid in (5390, 5419, 5753, 6295):
            self.assertIn(pid, REGISTRY)

    def test_5390_destiny_dimension_and_soul_drain(self):
        unit = make_unit(1, 5390, "不朽天命·我自不休", attr="神光")
        owner = make_unit(2, 9001, "通灵师", x=1, y=0)
        enemy = make_unit(101, 9001, "敌", team=1, attr="神暗")
        engine = make_engine([unit, owner], [enemy])
        engine.souls[0].owner_uid = owner.uid
        engine.souls[1].owner_uid = enemy.uid
        engine.souls[0].points = 7
        engine.souls[1].points = 12
        unit.flags.add("龙尊权能")
        handler = REGISTRY[5390]
        handler.on_battle_enter(engine, unit)
        self.assertIn("命运领域·降", unit.flags)
        handler.on_after_cast(engine, unit, True, [])
        self.assertEqual(unit.skill_budgets["buxiu5390_pending"], 1)
        handler.on_team_cast_completed(engine, unit, owner, True)
        self.assertEqual(engine.souls[1].points, 5)
        self.assertEqual(engine.souls[0].force_trigger_pending, 1)
        self.assertTrue(owner.has_status("命运骤临"))

    def test_5390_attribute_counter(self):
        unit = make_unit(1, 5390, "不朽天命·我自不休", attr="神光")
        enemy = make_unit(101, 9001, "敌", team=1, attr="神暗")
        engine = make_engine([unit], [enemy])
        handler = REGISTRY[5390]
        handler.on_battle_enter(engine, unit)
        handler.on_before_cast(engine, unit, True, [enemy])
        self.assertEqual(unit.attr, "神光")
        handler.on_after_cast(engine, unit, True, [])
        self.assertEqual(unit.attr, "神光")

    def test_5419_taunt_and_memory_emergence(self):
        unit = make_unit(1, 5419, "神拾忆梦·弥梦离", x=0, y=0)
        ally = make_unit(2, 9001, "身后友", x=1, y=0)
        enemy = make_unit(101, 9001, "敌", team=1)
        engine = make_engine([unit, ally], [enemy])
        handler = REGISTRY[5419]
        handler.on_battle_enter(engine, unit)
        self.assertTrue(unit.taunt)
        handler.on_after_cast(engine, unit, True, [])
        self.assertTrue(ally.has_status("记忆涌现·正"))
        self.assertEqual(unit.skill_budgets["shenyun_taunt_hits"], 2)
        before = len(unit.death_revives)
        handler.on_ally_after_cast(engine, unit, ally, False, [])
        self.assertEqual(len(unit.death_revives), before + 1)
        self.assertTrue(ally.has_status("记忆涌现·正"))

    def test_5419_same_row_vigour_and_taunt_decay(self):
        unit = make_unit(1, 5419, "神拾忆梦·弥梦离", x=0, y=0)
        ally = make_unit(2, 9001, "同排友", x=1, y=0, vigour=10, vigour_max=200)
        engine = make_engine([unit, ally], [make_unit(101, 9001, "敌", team=1)])
        handler = REGISTRY[5419]
        handler.on_battle_enter(engine, unit)
        handler.on_big_round_before_vigour_restore(engine, unit, 1)
        self.assertEqual(ally.vigour, 60)
        handler.on_being_hit(engine, unit, make_unit(101, 9001, "敌", team=1), None, False)
        self.assertFalse(unit.taunt)

    def test_5753_stacks_and_combo(self):
        unit = make_unit(1, 5753, "奥秘·小亚咪", attr="神光")
        enemies = [
            make_unit(101, 9001, "火", team=1, attr="神火", full_turn_casts=1),
            make_unit(102, 9001, "水", team=1, attr="神水", full_turn_casts=1),
            make_unit(103, 9001, "草", team=1, attr="神草", full_turn_casts=1),
        ]
        engine = make_engine([unit], enemies)
        handler = REGISTRY[5753]
        handler.on_battle_enter(engine, unit)
        handler.on_full_turn_end(engine, unit, 1)
        self.assertEqual(unit.skill_budgets["yami_stacks"], 3)
        self.assertTrue(unit.has_status("奥秘好奇"))
        unit.skill_budgets["yami_stacks"] = 4
        handler.on_before_cast(engine, unit, True, [enemies[0]])
        self.assertTrue(enemies[0].has_status("疗愈衰减·Ⅳ"))
        handler.on_after_cast(engine, unit, True, [])
        self.assertTrue(unit.has_status("连击"))
        self.assertGreaterEqual(int(unit.vigour), 50)

    def test_5753_element_switch(self):
        unit = make_unit(1, 5753, "奥秘·小亚咪", attr="神无极")
        enemy = make_unit(101, 9001, "水", team=1, attr="神水")
        engine = make_engine([unit], [enemy])
        handler = REGISTRY[5753]
        handler.on_battle_enter(engine, unit)
        unit.skill_budgets["yami_stacks"] = 2
        unit.add_status(StatusInstance(
            "奥秘好奇", tier=EffectTier.HIGH, polarity="lingchu_pos"))
        handler.on_before_cast(engine, unit, False, [enemy])
        self.assertEqual(unit.attr, "神草")

    def test_6295_terminal_power_and_opening(self):
        unit = make_unit(1, 6295, "永沦终湮·路因加德")
        enemy = make_unit(101, 9001, "敌", team=1)
        engine = make_engine([unit], [enemy])
        unit.flags.add("龙尊权能")
        handler = REGISTRY[6295]
        handler.on_battle_enter(engine, unit)
        self.assertIn("终湮灵力", unit.flags)
        self.assertIn("无视保命", unit.flags)
        self.assertEqual(len(unit.death_revives), 1)
        spec = handler.get_skill_spec(engine, unit, True)
        self.assertEqual(spec.mult_pct, 450.0)
        self.assertTrue(spec.total_share)
        handler.on_big_round_start(engine, unit, 1)
        self.assertAlmostEqual(unit.atk_boost, 0.10)
        self.assertAlmostEqual(unit.dmg_red, 0.10)
        self.assertEqual(unit.dmg_amp, 0)
        self.assertTrue(unit.has_status("抢占先机"))
        unit.hp = 1
        handler.on_big_round_start(engine, unit, 2)
        self.assertEqual(unit.race_id, 6296)
        self.assertIn("路因加德", unit.name)
        self.assertEqual(unit.hp, unit.hp_max)
        self.assertEqual(unit.skill_ids["normal"], 106296)
        self.assertEqual(unit.skill_ids["super"], 206296)
        self.assertAlmostEqual(unit.atk_boost, 0.20)
        normal = handler.get_skill_spec(engine, unit, False)
        self.assertEqual((normal.mult_pct, normal.target_count, normal.total_share),
                         (450.0, 3, True))


if __name__ == "__main__":
    unittest.main()

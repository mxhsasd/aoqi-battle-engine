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


class ShenyunP24Tests(unittest.TestCase):
    def test_all_family_forms_registered(self):
        for pid in range(5369, 5385):
            self.assertIn(pid, REGISTRY)
        for pid in list(range(5485, 5501)) + [6316, 6317, 6318, 6319]:
            self.assertIn(pid, REGISTRY)

    def test_kunwu_spec_upgrades_after_three_hits(self):
        unit = make_unit(1, 5370, "创始圣灵", atk=100_000.0, attr="21")
        target = make_unit(101, 9001, "敌", team=1, atk=200_000.0, attr="22")
        unit.skill_ids = {"normal": 105370, "super": 205370}
        engine = make_engine([unit], [target])
        handler = REGISTRY[5370]
        self.assertEqual(handler.get_skill_spec(engine, unit, False).mult_pct, 150.0)
        target.skill_budgets["shenyun_kunwu_hits"] = 3
        self.assertEqual(handler.get_skill_spec(engine, unit, False).mult_pct, 250.0)

    def test_kunwu_counter_drains_only_once_per_cast(self):
        unit = make_unit(1, 5369, "创启赤元·昆吾", attr="21")
        target = make_unit(101, 9001, "敌", team=1, attr="22")
        engine = make_engine([unit], [target])
        engine.souls[1].points = 5
        handler = REGISTRY[5369]
        handler.on_before_cast(engine, unit, False, [target])
        handler.on_after_hit(engine, unit, target, None, False)
        handler.on_after_hit(engine, unit, target, None, False)
        self.assertEqual(engine.souls[1].points, 4)

    def test_kunwu_resonance_grants_power_and_transforms(self):
        unit = make_unit(1, 5369, "创启赤元·昆吾")
        engine = make_engine([unit], [make_unit(101, 9001, "敌", team=1)])
        handler = REGISTRY[5369]
        handler.on_battle_enter(engine, unit)
        handler.on_resonance(engine, unit)
        self.assertTrue(unit.has_status("创始之力"))
        self.assertEqual(unit.race_id, 5370)
        self.assertEqual(unit.skill_ids.get("normal"), 105370)
        self.assertAlmostEqual(
            sum(
                s.value * s.stacks
                for s in unit.statuses
                if s.name == "伤害提升" and s.meta.get("kunwu_chuangshi")
            ),
            0.2,
        )

    def test_kunwu_5377_stacks_to_three(self):
        unit = make_unit(1, 5377, "创启初元·昆吾")
        engine = make_engine([unit], [make_unit(101, 9001, "敌", team=1)])
        handler = REGISTRY[5377]
        handler.on_battle_enter(engine, unit)
        for _ in range(4):
            handler.on_resonance(engine, unit)
        marker = next(s for s in unit.statuses if s.name == "创始之力")
        self.assertEqual(marker.stacks, 3)

    def test_kunlun_extra_damage_and_destroy_upgrade(self):
        unit = make_unit(1, 5493, "创界神机·昆仑", atk=120_000.0)
        target = make_unit(101, 9001, "敌", team=1)
        engine = make_engine(
            [unit],
            [target, make_unit(102, 9002, "敌2", team=1)],
        )
        handler = REGISTRY[5493]
        handler.on_battle_enter(engine, unit)
        handler.on_resonance(engine, unit)
        handler.on_after_hit(engine, unit, target, None, False)
        self.assertTrue(target.has_status("毁灭伤害·Ⅱ"))
        self.assertAlmostEqual(
            next(s.value for s in target.statuses if s.name == "毁灭伤害·Ⅱ"),
            30_000.0,
        )

    def test_kunlun_double_combo_and_soul_gain(self):
        unit = make_unit(1, 5485, "创迹神工·昆仑", full_turn_casts=1)
        ally = make_unit(2, 9001, "友", x=1, y=0, full_turn_casts=4)
        engine = make_engine([unit, ally], [make_unit(101, 9001, "敌", team=1)])
        handler = REGISTRY[5485]
        handler.on_after_cast(engine, unit, False, [])
        self.assertEqual(len(engine._extra_hit_queue), 2)
        before = engine.souls[0].points
        handler.on_ally_after_cast(engine, unit, ally, False, [])
        self.assertEqual(engine.souls[0].points, before + 4)


if __name__ == "__main__":
    unittest.main()

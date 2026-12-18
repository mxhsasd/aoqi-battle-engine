import unittest

from engine.models import EffectTier, StatusInstance, Unit
from engine.runner import BattleEngine
from engine.skills.registry import REGISTRY
from engine.soul import SoulState, get_resonance_rule


def make_unit(uid, race_id, name, team=0, *, x=0, y=0, hp=1_000_000.0,
              atk=100_000.0, role="", **kw):
    kw.setdefault("summoned_entered", True)
    return Unit(
        uid=uid, race_id=race_id, name=name, team_id=team, x=x, y=y,
        hp=hp, hp_max=kw.pop("hp_max", hp), base_hp_max=kw.pop("base_hp_max", hp),
        atk=atk, patk=atk, matk=atk, pdef=10_000.0, mdef=10_000.0,
        role=role, **kw,
    )


def make_engine(units, enemies):
    return BattleEngine(
        units, enemies,
        soul0=SoulState(0, get_resonance_rule(220483)),
        soul1=SoulState(1, get_resonance_rule(220489)),
    )


class ShenyunP25Tests(unittest.TestCase):
    def test_batch_forms_registered(self):
        for pid in list(range(5214, 5234)) + list(range(5267, 5275)):
            self.assertIn(pid, REGISTRY)
        for pid in (5292, 5293, 7722, 7724, 7728, 7736, 7738, 7739):
            self.assertIn(pid, REGISTRY)

    def test_5214_armor_caps_at_six(self):
        unit = make_unit(1, 5216, "无上尘绝·无敌")
        target = make_unit(101, 9001, "敌", team=1)
        engine = make_engine([unit], [target])
        handler = REGISTRY[5216]
        handler.on_before_cast(engine, unit, False, [target])
        handler.on_before_cast(engine, unit, False, [target])
        self.assertEqual(target.status_stacks("崩甲"), 6)

    def test_5224_all_target_bonus(self):
        unit = make_unit(1, 5226, "无上今绝·无敌")
        targets = [make_unit(101 + i, 9000 + i, f"敌{i}", team=1, x=i) for i in range(4)]
        engine = make_engine([unit], targets)
        handler = REGISTRY[5226]
        handler.on_after_cast(engine, unit, False, targets)
        self.assertTrue(unit.has_status("伤害提升"))
        self.assertTrue(unit.has_status("暴击率提升"))

    def test_5267_taunt_defense_and_extra_damage(self):
        unit = make_unit(1, 5267, "神谕命缘·女帝")
        target = make_unit(101, 9001, "敌", team=1)
        engine = make_engine([unit], [target])
        handler = REGISTRY[5267]
        handler.on_battle_enter(engine, unit)
        self.assertTrue(unit.has_status("嘲讽"))
        self.assertAlmostEqual(unit.dmg_red, 0.6)
        handler.on_after_cast(engine, unit, True, [target])
        self.assertTrue(target.has_status("额外伤害·Ⅰ"))

    def test_5267_resonance_cleanses_full_heals_and_transforms(self):
        unit = make_unit(1, 5267, "神谕命缘·女帝", hp=100_000.0)
        unit.hp_max = 1_000_000.0
        unit.add_status(
            StatusInstance(
                name="眩晕", tier=EffectTier.HIGH, polarity="high_neg",
                remaining_turns=2, timing_unit="big_round",
            )
        )
        engine = make_engine([unit], [make_unit(101, 9001, "敌", team=1)])
        handler = REGISTRY[5267]
        handler.on_resonance(engine, unit)
        self.assertEqual(unit.race_id, 5268)
        self.assertEqual(unit.hp, unit.hp_max)
        self.assertTrue(unit.has_status("免疫"))
        self.assertFalse(unit.has_status("眩晕"))

    def test_7722_hero_buff_and_round_shield(self):
        unit = make_unit(1, 7722, "圣冕黄金·龙尊", role="神攻")
        ally = make_unit(2, 9001, "友", x=1, role="神攻")
        engine = make_engine([unit, ally], [make_unit(101, 9001, "敌", team=1)])
        handler = REGISTRY[7722]
        handler.on_battle_enter(engine, unit)
        self.assertAlmostEqual(unit.hp_max, 3_050_000.0)
        self.assertAlmostEqual(ally.atk, 150_000.0)
        self.assertAlmostEqual(ally.dmg_amp, 0.25)
        handler.on_big_round_start(engine, unit, 1)
        self.assertGreater(ally.shield_att, 0.0)

    def test_7722_super_grants_focus_shield_and_combo(self):
        unit = make_unit(1, 7722, "圣冕黄金·龙尊", role="神攻")
        ally = make_unit(2, 9001, "友", x=1, role="神攻")
        engine = make_engine([unit, ally], [make_unit(101, 9001, "敌", team=1)])
        handler = REGISTRY[7722]
        handler.on_battle_enter(engine, unit)
        handler.on_after_cast(engine, unit, True, [])
        self.assertEqual(unit.focus, "集中·全体")
        self.assertGreater(unit.shield_att, 0.0)
        self.assertTrue(ally.combo_ready)


if __name__ == "__main__":
    unittest.main()

import unittest
from types import SimpleNamespace

from engine.models import EffectTier, StatusInstance, Unit
from engine.runner import BattleEngine
from engine.skills.registry import REGISTRY
from engine.soul import SoulState, get_resonance_rule


def make_unit(uid, race_id, name, team=0, *, x=0, y=0, hp=1_000_000.0,
              atk=100_000.0, attr="神光", role="", **kw):
    kw.setdefault("summoned_entered", True)
    return Unit(
        uid=uid, race_id=race_id, name=name, team_id=team, x=x, y=y,
        hp=hp, hp_max=kw.pop("hp_max", hp), base_hp_max=kw.pop("base_hp_max", hp),
        atk=atk, patk=atk, matk=atk, pdef=10_000.0, mdef=10_000.0,
        attr=attr, role=role, **kw,
    )


def make_engine(units, enemies):
    return BattleEngine(
        units, enemies,
        soul0=SoulState(0, get_resonance_rule(220483)),
        soul1=SoulState(1, get_resonance_rule(220489)),
    )


class ShenyunP26Tests(unittest.TestCase):
    def test_batch_forms_registered(self):
        for pid in [5327, 5328, 5329, 5330, 5331, 5332, 5333, 5334,
                    5335, 5336, 5339, 5340, 5348, 5349, 5699, 5700,
                    6709, 6710]:
            self.assertIn(pid, REGISTRY)
        for pid in [5275, 5276, 5277, 5278, 5279, 5280, 5281, 5282, 5294, 5295]:
            self.assertIn(pid, REGISTRY)

    def test_5327_counter_attr_and_double_same_attr(self):
        unit = make_unit(1, 5327, "唤灵至高·究", attr="神光")
        e1 = make_unit(101, 9001, "敌一", team=1, attr="神火", x=0)
        e2 = make_unit(102, 9002, "敌二", team=1, attr="神火", x=1)
        engine = make_engine([unit], [e1, e2])
        handler = REGISTRY[5327]
        targets = handler.select_targets(engine, unit, False, None, engine.sides[1])
        self.assertEqual(len(targets), 2)
        handler.on_before_cast(engine, unit, False, targets)
        self.assertEqual(unit.attr, "神水")

    def test_5327_counter_attack_drops_enemy_soul_and_combo(self):
        unit = make_unit(1, 5327, "唤灵至高·究")
        target = make_unit(101, 9001, "敌", team=1)
        engine = make_engine([unit], [target])
        engine.souls[1].points = 3
        handler = REGISTRY[5327]
        handler.on_after_hit(engine, unit, target,
                             SimpleNamespace(countered=True, died=False), False)
        self.assertEqual(engine.souls[1].points, 2)
        handler.on_after_cast(engine, unit, False, [])
        self.assertTrue(unit.combo_ready)

    def test_5327_wuji_attack_grants_soul(self):
        unit = make_unit(1, 5327, "唤灵至高·究")
        attacker = make_unit(101, 9001, "敌", team=1, attr="神无极")
        engine = make_engine([unit], [attacker])
        engine.souls[0].points = 1
        REGISTRY[5327].on_being_hit(
            engine, unit, attacker, SimpleNamespace(immune=False), False)
        self.assertEqual(engine.souls[0].points, 3)

    def test_5327_resonance_cleanses_heals_and_transforms(self):
        unit = make_unit(1, 5327, "唤灵至高·究", hp=100_000.0)
        unit.hp_max = 1_000_000.0
        unit.add_status(StatusInstance(
            name="眩晕", tier=EffectTier.HIGH, polarity="high_neg",
            remaining_turns=2, timing_unit="big_round",
        ))
        engine = make_engine([unit], [make_unit(101, 9001, "敌", team=1)])
        REGISTRY[5327].on_resonance(engine, unit)
        self.assertEqual(unit.race_id, 5328)
        self.assertEqual(unit.hp, unit.hp_max)
        self.assertFalse(unit.has_status("眩晕"))
        self.assertTrue(unit.combo_ready)

    def test_5275_entry_taunt_shield_and_extra_damage(self):
        unit = make_unit(1, 5275, "神谕命绘·女帝")
        target = make_unit(101, 9001, "敌", team=1)
        engine = make_engine([unit], [target])
        handler = REGISTRY[5275]
        handler.on_battle_enter(engine, unit)
        self.assertTrue(unit.has_status("嘲讽"))
        self.assertAlmostEqual(unit.dmg_red, 0.6)
        handler.on_after_cast(engine, unit, True,
                             [SimpleNamespace(target=target)])
        self.assertTrue(target.has_status("额外伤害·Ⅰ"))

    def test_5275_immunity_grants_soul(self):
        unit = make_unit(1, 5275, "神谕命绘·女帝")
        engine = make_engine([unit], [make_unit(101, 9001, "敌", team=1)])
        engine.souls[0].points = 2
        REGISTRY[5275].on_being_hit(
            engine, unit, make_unit(101, 9001, "敌", team=1),
            SimpleNamespace(immune=True), False)
        self.assertEqual(engine.souls[0].points, 5)

    def test_5275_resonance_heals_transforms_and_immunes(self):
        unit = make_unit(1, 5275, "神谕命绘·女帝", hp=100_000.0)
        unit.hp_max = 1_000_000.0
        engine = make_engine([unit], [make_unit(101, 9001, "敌", team=1)])
        REGISTRY[5275].on_resonance(engine, unit)
        self.assertEqual(unit.race_id, 5276)
        self.assertEqual(unit.hp, unit.hp_max)
        self.assertTrue(unit.has_status("免疫"))


if __name__ == "__main__":
    unittest.main()

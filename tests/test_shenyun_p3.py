import types
import unittest

from engine.damage import strike
from engine.models import EffectTier, StatusInstance, Unit
from engine.runner import BattleEngine
from engine.skills.registry import REGISTRY, get_handler_for_unit


def make_unit(uid: int, race_id: int, name: str, team: int = 0, *, x=0, y=0,
              hp=1_000_000.0, atk=100_000.0, attr="27", role="", **kw) -> Unit:
    return Unit(
        uid=uid,
        race_id=race_id,
        name=name,
        team_id=team,
        x=x,
        y=y,
        attr=attr,
        role=role,
        hp=hp,
        hp_max=hp,
        base_hp_max=hp,
        atk=atk,
        patk=atk,
        matk=0.0,
        def_val=10_000.0,
        pdef=10_000.0,
        mdef=10_000.0,
        **kw,
    )


class ShenyunP3RegistrationTests(unittest.TestCase):
    def test_handlers_registered(self):
        self.assertEqual(type(get_handler_for_unit(5612)).__name__, "ShenyunLuoshiqi5612Handler")
        self.assertEqual(type(get_handler_for_unit(5397)).__name__, "ShenyunMoyan5397Handler")
        self.assertEqual(type(get_handler_for_unit(5792)).__name__, "ShenyunMeier5792Handler")
        self.assertEqual(type(get_handler_for_unit(5960)).__name__, "ShenyunHunter5960Handler")


class ShenyunLuoshiqi5612Tests(unittest.TestCase):
    def _engine(self):
        luo = make_unit(1, 5612, "夜羽冥离·洛世琦", attr="27")
        noah = make_unit(2, 5669, "神运王者诺亚", x=1, y=0)
        e1 = make_unit(3, 9001, "敌一", team=1, x=0, y=0)
        e2 = make_unit(4, 9002, "敌二", team=1, x=1, y=0)
        e3 = make_unit(5, 9003, "敌三", team=1, x=2, y=0)
        return BattleEngine([luo, noah], [e1, e2, e3]), luo, noah, e1, e2, e3

    def test_link_and_partner_effects(self):
        engine, luo, noah, *_ = self._engine()
        handler = REGISTRY[5612]
        handler.on_battle_enter(engine, luo)
        self.assertTrue(luo.has_status("女仆支援·洛世琦"))
        self.assertTrue(noah.has_status("女仆支援·洛世琦"))
        records = []
        engine.add_soul = lambda team_id, delta, reason="": records.append((team_id, delta))
        handler.on_after_cast(engine, luo, True, [])
        self.assertIn((1, -2), records)
        self.assertEqual(len(noah.combo_ready), 1)
        self.assertGreaterEqual(noah.immunity, 1)

        handler.on_ally_after_cast(engine, luo, noah, False, [])
        self.assertTrue(luo.taunt)
        self.assertGreaterEqual(luo.immunity, 1)
        handler.on_being_hit(engine, luo, None, types.SimpleNamespace(), False)
        self.assertFalse(luo.taunt)

    def test_super_selects_two_in_row(self):
        engine, luo, _noah, e1, e2, _e3 = self._engine()
        handler = REGISTRY[5612]
        spec = handler.get_skill_spec(engine, luo, True)
        self.assertEqual((spec.mult_pct, spec.target_mode), (100.0, "row"))
        targets = handler.select_targets(engine, luo, True, spec, engine.sides[1])
        self.assertEqual([target.uid for target in targets], [e1.uid, e2.uid])


class ShenyunMoyan5397Tests(unittest.TestCase):
    def _engine(self):
        moyan = make_unit(1, 5397, "烈焰莲凰·末炎", attr="23", x=0, y=0)
        contract = make_unit(2, 9001, "契约兽", x=1, y=1, attr="23", is_contract=True)
        e1 = make_unit(3, 9002, "敌一", team=1, x=0, y=0)
        return BattleEngine([moyan, contract], [e1]), moyan, contract, e1

    def test_entry_sets_shared_revive_and_contract_charge(self):
        engine, moyan, contract, _ = self._engine()
        REGISTRY[5397].on_battle_enter(engine, moyan)
        self.assertIn("免疫初级负面", moyan.flags)
        self.assertIsNotNone(engine.sides[0].shared_revive_charge)
        self.assertTrue(any(charge.name == "复生·Ⅱ" for charge in contract.death_revives))

    def test_shared_revive_triggers_once_for_fire_or_void(self):
        engine, moyan, contract, _ = self._engine()
        REGISTRY[5397].on_battle_enter(engine, moyan)
        contract.death_revives.clear()
        contract.hp = 100.0
        contract.dodge_rate = 0.0
        attacker = make_unit(9, 9009, "攻击者", team=1, atk=10_000_000.0)
        result = strike(
            attacker,
            contract,
            100.0,
            rng=None,
            force_crit=False,
            force_block=False,
            force_dodge=False,
            defending_side=engine.sides[0],
        )
        self.assertTrue(result.revived)
        self.assertGreater(contract.hp, 0)
        self.assertIsNone(engine.sides[0].shared_revive_charge)

    def test_super_marks_target_and_self_reduction(self):
        engine, moyan, _contract, enemy = self._engine()
        handler = REGISTRY[5397]
        target = types.SimpleNamespace(target_uid=enemy.uid, target_team=1, dodged=False)
        handler.on_after_cast(engine, moyan, True, [target])
        self.assertTrue(enemy.has_status("额外伤害·Ⅱ"))
        self.assertAlmostEqual(moyan.get_total_dmg_red(), 0.90)
        before = enemy.hp
        engine._apply_extra_damage_statuses(enemy)
        self.assertLess(enemy.hp, before)


class ShenyunMeier5792Tests(unittest.TestCase):
    def _engine(self):
        meier = make_unit(1, 5792, "绘梦成境·梅尔", attr="27")
        isan = make_unit(2, 5767, "神运伊桑", x=1, y=0, role="神攻")
        e1 = make_unit(3, 9001, "敌一", team=1, x=0, y=0)
        return BattleEngine([meier, isan], [e1]), meier, isan, e1

    def test_super_adds_soul_and_gives_isan_immunity(self):
        engine, meier, _isan, _ = self._engine()
        handler = REGISTRY[5792]
        handler.on_battle_enter(engine, meier)
        records = []
        engine.add_soul = lambda team_id, delta, reason="": records.append((team_id, delta))
        handler.on_after_cast(engine, meier, True, [])
        self.assertIn((0, 3), records)
        self.assertGreaterEqual(meier.immunity, 1)
        self.assertGreaterEqual(_isan.immunity, 1)

    def test_hit_marks_extra_damage_and_hero_kill_drains_soul(self):
        engine, meier, isan, enemy = self._engine()
        handler = REGISTRY[5792]
        handler.on_after_hit(
            engine, meier, enemy,
            types.SimpleNamespace(dodged=False), False,
        )
        self.assertTrue(enemy.has_status("额外伤害·Ⅱ"))

        other = make_unit(4, 9002, "友神攻", x=1, y=1, role="神攻")
        engine.sides[0].units.append(other)
        third = make_unit(5, 9003, "友神攻二", x=2, y=2, role="神攻")
        engine.sides[0].units.append(third)
        engine.hero_skills[0] = 305792
        records = []
        engine.add_soul = lambda team_id, delta, reason="": records.append((team_id, delta))
        handler.on_ally_after_cast(
            engine, meier, other, False,
            [types.SimpleNamespace(died=True, target_team=1)],
        )
        self.assertIn((1, -2), records)

    def test_being_hit_marks_attacker(self):
        engine, meier, _isan, enemy = self._engine()
        REGISTRY[5792].on_being_hit(
            engine, meier, enemy, types.SimpleNamespace(dodged=False), False
        )
        self.assertTrue(enemy.has_status("额外伤害·Ⅱ"))


class ShenyunHunter5960Tests(unittest.TestCase):
    def _engine(self):
        hunter = make_unit(1, 5960, "暮林猎影·猎人", attr="27", x=0, y=0)
        e1 = make_unit(2, 9001, "同站位敌", team=1, x=0, y=0)
        e2 = make_unit(3, 9002, "隐身敌", team=1, x=1, y=0)
        return BattleEngine([hunter], [e1, e2]), hunter, e1, e2

    def test_entry_sets_arena_stealth_and_same_position_stun(self):
        engine, hunter, e1, _ = self._engine()
        REGISTRY[5960].on_battle_enter(engine, hunter)
        self.assertIn("竞技专精", hunter.flags)
        self.assertTrue(hunter.has_status("隐身"))
        self.assertTrue(e1.has_status("眩晕"))

    def test_super_switches_to_all_stealth_at_300(self):
        engine, hunter, _e1, e2 = self._engine()
        handler = REGISTRY[5960]
        handler.on_battle_enter(engine, hunter)
        e2.add_status(
            StatusInstance(
                name="隐身",
                tier=EffectTier.HIGH,
                polarity="other",
                remaining_turns=1,
                timing_unit="big_round",
                independent=True,
            )
        )
        spec = handler.get_skill_spec(engine, hunter, True)
        self.assertEqual((spec.mult_pct, spec.target_mode), (300.0, "all"))
        targets = handler.select_targets(engine, hunter, True, spec, engine.sides[1])
        self.assertEqual([target.uid for target in targets], [e2.uid])

    def test_stunned_target_gets_hit_rate_debuff_and_extra_hit(self):
        engine, hunter, e1, _ = self._engine()
        handler = REGISTRY[5960]
        e1.add_status(
            StatusInstance(name="眩晕", tier=EffectTier.HIGH, polarity="ctrl")
        )
        e1.dodge_rate = 0.5
        e1.block_rate = 0.5
        handler.on_before_cast(engine, hunter, False, [e1])
        self.assertEqual(e1.dodge_rate, 0.0)
        self.assertEqual(e1.block_rate, 0.0)
        handler.on_after_cast(engine, hunter, False, [])
        self.assertEqual(len(engine._extra_hit_queue), 1)


if __name__ == "__main__":
    unittest.main()

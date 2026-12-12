import unittest

from engine.damage import strike
from engine.models import DamageKind, StatusInstance, Unit
from engine.runner import BattleEngine
from engine.skills.registry import get_handler_for_unit


class ShishenTriggerTests(unittest.TestCase):
    def make_units(self):
        attacker = Unit(1, 99998, "attacker", 1, 0, 0, atk=100_000)
        defender = Unit(2, 6764, "薄伽丘", 0, 0, 0,
                        hp=10_000_000, hp_max=10_000_000, shield_att=250_000)
        defender.add_status(StatusInstance("噬神灵界", polarity="lingchu_pos"))
        return attacker, defender

    def hit(self, attacker, defender, kind=DamageKind.ATTACK, **kwargs):
        return strike(attacker, defender, 100.0, kind=kind, force_crit=False,
                      force_block=False, force_dodge=False, **kwargs)

    def test_only_attack_triggers_shishen_not_other_damage_kinds(self):
        for kind in DamageKind:
            with self.subTest(kind=kind):
                attacker, defender = self.make_units()
                hit = self.hit(attacker, defender, kind)
                self.assertEqual(defender.skill_budgets.get("shishen_br_cnt", 0),
                                 1 if kind == DamageKind.ATTACK else 0)
                self.assertEqual(any("触发[噬神灵界]" in message for message in hit.log),
                                 kind == DamageKind.ATTACK)

    def test_destroy_uses_regular_shield_without_temporary_shishen_layer(self):
        attacker, defender = self.make_units()
        hit = self.hit(attacker, defender, DamageKind.DESTROY)
        self.assertGreater(hit.absorbed_att, 0)
        self.assertLess(defender.shield_att, 250_000)
        self.assertNotIn("shishen_br_cnt", defender.skill_budgets)

    def test_non_attack_hits_do_not_spend_five_attack_budget(self):
        attacker, defender = self.make_units()
        for _ in range(6):
            self.hit(attacker, defender, DamageKind.DESTROY)
        self.hit(attacker, defender)
        self.assertEqual(defender.skill_budgets["shishen_br_cnt"], 1)

    def test_attack_limit_is_once_per_strike_and_five_per_big_round(self):
        attacker, defender = self.make_units()
        for _ in range(6):
            self.hit(attacker, defender, segments=3)
        self.assertEqual(defender.skill_budgets["shishen_br_cnt"], 5)
        engine = BattleEngine([defender], [attacker])
        get_handler_for_unit(6764).on_big_round_start(engine, defender, 2)
        self.hit(attacker, defender)
        self.assertEqual(defender.skill_budgets["shishen_br_cnt"], 1)


if __name__ == "__main__":
    unittest.main()

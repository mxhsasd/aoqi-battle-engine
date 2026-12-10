import unittest

from engine.damage import HitResult, strike
from engine.models import EffectTier, Unit
from engine.runner import BattleEngine
from engine.skills.core_pets import SenSuiAresHandler
from engine.skills.registry import get_handler_for_unit


def make_unit(uid, team, **kwargs):
    values = dict(
        uid=uid,
        race_id=90000 + uid,
        name=f"U{uid}",
        team_id=team,
        x=0,
        y=0,
        atk=100_000,
        hp=1_000_000,
        hp_max=1_000_000,
        base_hp_max=1_000_000,
    )
    values.update(kwargs)
    return Unit(**values)


class SenSuiAresHandlerTests(unittest.TestCase):
    def test_official_skill_multipliers_and_two_full_revives(self):
        handler = get_handler_for_unit(5517, "[神运]森邃灵王·阿瑞斯")
        self.assertIsInstance(handler, SenSuiAresHandler)
        self.assertEqual(handler.get_skill_spec(None, None, False).mult_pct, 100.0)
        self.assertEqual(handler.get_skill_spec(None, None, True).mult_pct, 200.0)

        ares = make_unit(1, 0, race_id=5517)
        engine = BattleEngine([ares], [make_unit(2, 1)])
        handler.on_battle_enter(engine, ares)

        self.assertEqual(len(ares.death_revives), 2)
        self.assertTrue(all(charge.effect_tier == 3 for charge in ares.death_revives))
        self.assertTrue(all(charge.pct == 1.0 for charge in ares.death_revives))

        lethal = make_unit(3, 1, atk=3_000_000)
        for expected_revives in (1, 0):
            ares.hp = 1
            hit = strike(lethal, ares, 100.0, force_crit=False, force_block=False, force_dodge=False)
            self.assertTrue(hit.revived)
            self.assertEqual(ares.hp, ares.base_hp_max)
            self.assertEqual(len(ares.death_revives), expected_revives)

        ares.hp = 1
        final = strike(lethal, ares, 100.0, force_crit=False, force_block=False, force_dodge=False)
        self.assertTrue(final.died)
        self.assertEqual(ares.hp, 0)

    def test_super_grants_one_big_round_sixty_percent_reduction_for_three_hits(self):
        handler = SenSuiAresHandler()
        ares = make_unit(1, 0, race_id=5517)
        enemy = make_unit(2, 1)
        engine = BattleEngine([ares], [enemy])

        handler.on_after_cast(engine, ares, True, [])
        status = next(status for status in ares.statuses if status.name == handler._RED_STATUS)
        self.assertEqual(status.value, 0.60)
        self.assertEqual(ares.get_total_dmg_red(), 0.60)
        self.assertEqual(status.remaining_turns, 1)
        self.assertEqual(status.timing_unit, "big_round")
        self.assertEqual(status.tier, EffectTier.HIGH)

        handler.on_being_hit(engine, ares, enemy, HitResult(enemy.name, ares.name, 100), False)
        self.assertEqual(ares.skill_budgets.get(handler._RED_USE_KEY, 0), 0)

        for use in range(1, 4):
            handler.on_being_hit(
                engine,
                ares,
                enemy,
                HitResult(enemy.name, ares.name, 100, to_hp=1),
                False,
            )
            self.assertEqual(ares.skill_budgets[handler._RED_USE_KEY], use)
            self.assertEqual(
                any(status.name == handler._RED_STATUS and status.meta.get("sen_sui_ares")
                    for status in ares.statuses),
                use < 3,
            )

    def test_normal_cast_does_not_grant_reduction(self):
        handler = SenSuiAresHandler()
        ares = make_unit(1, 0, race_id=5517)
        engine = BattleEngine([ares], [make_unit(2, 1)])

        handler.on_after_cast(engine, ares, False, [])

        self.assertFalse(ares.has_status(handler._RED_STATUS))


if __name__ == "__main__":
    unittest.main()

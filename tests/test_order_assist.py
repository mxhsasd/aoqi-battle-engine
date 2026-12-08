import random
import unittest
from unittest.mock import patch

from engine.challenge import ChallengeRule
from engine.damage import HitResult
from engine.models import StatusInstance, Unit
from engine.runner import BattleEngine
from engine.skills.core_pets import OrderLongzunHandler
from engine.soul import SoulState, get_resonance_rule


def pet(uid, race, team=0, **kwargs):
    return Unit(uid, race, '[灵初]test', team, kwargs.pop('x', 0), kwargs.pop('y', 0), **kwargs)


class OrderAssistTests(unittest.TestCase):
    def test_normal_assist_keeps_target_vigour_and_resistance_but_lowers_three_souls(self):
        for resistance in (0, 200):
            with self.subTest(resistance=resistance):
                spirit = pet(1, 7356)
                target = pet(2, 7605, 1, resist_point=resistance)
                soul = SoulState(1, get_resonance_rule(220483), points=12)
                engine = BattleEngine([spirit], [target], soul1=soul)
                engine._in_order_assist = True
                result = HitResult('spirit', 'target', 400, target_team=1, target_uid=2)

                OrderLongzunHandler().on_after_cast(engine, spirit, True, [result])

                self.assertEqual((target.vigour, target.resist_point, soul.points), (130, resistance, 9))

    def test_challenge_assist_retains_observed_vigour_drop(self):
        spirit, target = pet(1, 7356), pet(2, 99000, 1, resist_point=0)
        engine = BattleEngine([spirit], [target], challenge=ChallengeRule('legacy'))
        engine._in_order_assist = True
        OrderLongzunHandler().on_after_cast(
            engine, spirit, True, [HitResult('spirit', 'target', 400, target_team=1, target_uid=2)],
        )
        self.assertEqual(target.vigour, 30)

    def test_spirit_does_not_copy_body_target_links_or_one_cast_intent(self):
        body = pet(1, 7355)
        body.skill_budgets['order_soul'] = 1
        body.statuses = [StatusInstance('解神印记', source_team_id=1, source_unit_id=3),
                         StatusInstance('解神掌控', source_team_id=0, source_unit_id=1),
                         StatusInstance('战意激增', value=300, timing_unit='casts'),
                         StatusInstance('伤害提升', value=0.2)]
        spirit, actor, enemy = pet(2, 7356), pet(4, 99000), pet(3, 7546, 1)
        engine = BattleEngine([body, spirit, actor], [enemy])
        with patch.object(engine, '_execute_cast') as cast:
            OrderLongzunHandler().on_ally_after_cast(engine, spirit, actor, True, [])
            self.assertEqual(cast.call_count, 0)
            engine._drain_pr_queues(None, team_id=0, pr=1, is_resonance=False)
        self.assertEqual(cast.call_count, 1)
        self.assertEqual([s.name for s in spirit.statuses], ['伤害提升'])
        self.assertEqual(len(body.statuses), 4)

    def test_order_assist_waits_until_the_allys_extra_hits_finish(self):
        yi = pet(3378, 7546, team=1, atk=10_000, vigour=130,
                 skill_ids={'normal': 107546, 'super': 207546})
        yi.flags.add('龙尊权能')
        body = pet(3356, 7355, team=1, atk=10_000, vigour=0,
                   skill_ids={'normal': 107355, 'super': 207355})
        body.flags.add('龙尊权能')
        spirit = pet(3389, 7356, team=1, atk=10_000, vigour=0,
                     skill_ids={'normal': 107356, 'super': 207356})
        target = pet(3386, 7605, team=0, atk=10_000, hp=1_000_000_000,
                     hp_max=1_000_000_000, block_rate=0, dodge_rate=0)
        engine = BattleEngine([target], [yi, body, spirit], rng=random.Random(42))
        engine._phase_battle_enter()

        engine._run_full_turn(1, yi)

        self.assertEqual(
            [(step.actor_uid, step.skill_id) for step in engine.log.steps],
            [(3378, 207546), (3378, 107546), (3378, 107546), (3389, 207356)],
        )

    def test_dead_order_body_resets_assist_budget_at_full_turn_end(self):
        body = pet(1, 7355, hp=0, hp_max=1_000_000)
        body.skill_budgets.update(order_soul=1, order_assist_turn=1)
        spirit, actor = pet(2, 7356), pet(3, 99000)
        enemy = pet(4, 99000, team=1)
        engine = BattleEngine([body, spirit, actor], [enemy])

        engine._tick_statuses_on_full_turn_end(0)
        OrderLongzunHandler().on_ally_after_cast(engine, spirit, actor, True, [])

        self.assertEqual(body.skill_budgets['order_assist_turn'], 0)
        self.assertEqual(len(engine._post_cast_queue), 1)

    def test_order_attribute_change_overrides_jiu_defensive_relation(self):
        spirit = pet(1, 7356, team=0, attr='22', atk=100_000,
                     hp=1_000_000, hp_max=1_000_000, vigour=130,
                     crit_rate=0, pierce_rate=0,
                     skill_ids={'normal': 107356, 'super': 207356})
        target = pet(2, 7319, team=1, attr='23', atk=100_000,
                     hp=50_000_000, hp_max=50_000_000,
                     crit_rate=0, anti_crit_rate=0, block_rate=0,
                     block_point=0, dodge_rate=0)
        target.flags.add('auto_counter_defend')
        target.add_status(StatusInstance(
            '秩序灵力·属性变化', remaining_turns=1, timing_unit='big_round',
            meta={'original_attr': '27'},
        ))
        bodyguard = pet(9, 99000, team=0, hp=1_000_000, hp_max=1_000_000)
        engine = BattleEngine([spirit, bodyguard], [target], rng=random.Random(42))
        engine._phase_battle_enter()

        engine._run_full_turn(0, spirit)

        hit = engine.log.steps[0].hits[0]
        self.assertIn('属性克制×1.5', hit.log)
        self.assertNotIn('属性弱效×0.5', hit.log)

    def test_assist_does_not_add_challenge_fixed_damage_in_normal_battle(self):
        for challenge, expected in ((None, 600_000), (ChallengeRule('legacy'), 1_100_000)):
            with self.subTest(challenge=challenge):
                spirit = pet(1, 7356, atk=100_000, crit_rate=0, pierce_rate=0,
                             skill_ids={'super': 207356}, vigour=100)
                target = pet(2, 99000, 1, attr='23', hp=10_000_000, hp_max=10_000_000,
                             block_rate=0, dodge_rate=0, anti_crit_rate=0)
                spirit.attr = '22'
                engine = BattleEngine([spirit], [target], challenge=challenge, rng=random.Random(42))
                engine._in_order_assist = True
                engine._execute_cast(spirit)
                self.assertEqual(engine.log.steps[0].hits[0].to_hp, expected)

    def test_weis_super_stays_super_and_triggers_spirit_after_enemy_assist(self):
        enemy_body = pet(10, 7355, 1, atk=10_000)
        enemy_body.flags.add('龙尊权能')
        enemy_spirit = pet(11, 7356, 1)
        king = pet(1, 7605, atk=10_000)
        body, spirit = pet(2, 7355), pet(3, 7356)
        body.flags.add('龙尊权能')
        engine = BattleEngine([king, body, spirit], [enemy_body, enemy_spirit], rng=random.Random(42))
        engine._phase_battle_enter()
        engine._run_full_turn(1, enemy_body)
        self.assertEqual(king.vigour, 130)
        engine._run_full_turn(0, king)
        king_step = next(s for s in engine.log.steps if s.actor_uid == 1)
        self.assertTrue(king_step.is_super)
        self.assertEqual(engine.log.steps[-1].actor_uid, 3)

    def test_black_gold_soul_settles_actual_intent_at_full_turn_end(self):
        attacker = pet(1, 99000, attr='22', atk=1000, crit_rate=0)
        attacker.statuses.append(StatusInstance('战意激增', value=600, timing_unit='casts'))
        target = pet(2, 99001, 1, attr='23', hp=10_000_000, hp_max=10_000_000)
        soul = SoulState(0, get_resonance_rule(220483))
        engine = BattleEngine([attacker], [target], soul0=soul)
        engine._run_full_turn(0, attacker)
        self.assertEqual(engine.log.steps[0].hits[0].mult_pct, 1000)
        self.assertEqual((soul.points, soul.counter_mult_acc), (10, 0))

    def test_challenge_keeps_existing_black_gold_counter_settlement(self):
        attacker = pet(1, 99000, attr='22', atk=1000, crit_rate=0)
        attacker.statuses.append(StatusInstance('战意激增', value=600, timing_unit='casts'))
        target = pet(2, 99001, 1, attr='23', hp=10_000_000, hp_max=10_000_000)
        soul = SoulState(0, get_resonance_rule(220483))
        engine = BattleEngine([attacker], [target], soul0=soul, challenge=ChallengeRule('legacy'))
        engine._run_full_turn(0, attacker)
        self.assertEqual(engine.log.steps[0].hits[0].mult_pct, 1000)
        self.assertEqual((soul.points, soul.counter_mult_acc), (0, 400))


if __name__ == '__main__':
    unittest.main()

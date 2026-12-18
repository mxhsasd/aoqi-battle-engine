"""Opt-in race-7238 auxiliary effects; synthetic fixtures, no replay-fitted damage."""
import random
import unittest
from types import SimpleNamespace

from engine.damage import DamageKind, HitResult, strike
from engine.models import Unit
from engine.profiles import apply_profile, validate_profile
from engine.replay_compare import simulated_actions
from engine.runner import BattleEngine
from engine.skills.registry import get_handler_for_unit
from engine.soul import SoulState, get_resonance_rule


def unit(uid, team, **kwargs):
    values = dict(uid=uid, team_id=team, race_id=90000 + uid,
                  name=f'U{team}:{uid}', x=0, y=0,
                  hp=10_000_000, hp_max=10_000_000, base_hp_max=10_000_000,
                  atk=100_000, vigour=0, crit_rate=0, anti_crit_rate=10,
                  hit_rate=10, dodge_rate=0, block_rate=0, pierce_rate=0)
    values.update(kwargs)
    return Unit(**values)


def setup(enemies=None, enabled=True, soul1=None):
    dragon = unit(10, 0, race_id=7238, name='[灵初]天刑罪裁·龙尊',
                  skill_ids={'normal': 107238, 'super': 207238})
    enemies = enemies if enemies is not None else [unit(20, 1)]
    bundle = SimpleNamespace(team0_units=[dragon], team1_units=enemies, challenge=None)
    apply_profile(bundle, {'label': 'independent auxiliary test',
                           'longzun_aux_experiment': enabled})
    engine = BattleEngine([dragon], enemies, soul1=soul1, rng=random.Random(42),
                          trace_states=True)
    engine._phase_battle_enter()
    handler = get_handler_for_unit(dragon.race_id, dragon.name)
    return engine, dragon, handler


class LongzunAuxTests(unittest.TestCase):
    def test_profile_is_boolean_scoped_and_reversible(self):
        for value in (0, 1, 'true', None, {}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_profile({'label': 'invalid', 'longzun_aux_experiment': value})
        dragon, other = unit(10, 0, race_id=7238), unit(11, 0, race_id=7250)
        bundle = SimpleNamespace(team0_units=[dragon, other], team1_units=[], challenge=None)
        apply_profile(bundle, {'label': 'on', 'longzun_aux_experiment': True})
        self.assertIn('longzun_aux_experiment', dragon.flags)
        self.assertNotIn('longzun_aux_experiment', other.flags)
        apply_profile(bundle, {'label': 'default off'})
        self.assertNotIn('longzun_aux_experiment', dragon.flags)

    def test_round_start_adds_three_points_only_with_authority_and_opt_in(self):
        engine, dragon, handler = setup()
        handler.on_big_round_start(engine, dragon, 1)
        self.assertEqual(dragon.skill_budgets['longzun_aux_crime_points'], 3)
        dragon.skill_budgets['longzun_aux_crime_points'] -= 1
        handler.on_big_round_start(engine, dragon, 2)
        self.assertEqual(dragon.skill_budgets['longzun_aux_crime_points'], 5)
        dragon.flags.discard('龙尊权能')
        handler.on_big_round_start(engine, dragon, 3)
        self.assertEqual(dragon.skill_budgets['longzun_aux_crime_points'], 5)
        engine, dragon, handler = setup(enabled=False)
        handler.on_big_round_start(engine, dragon, 1)
        engine._execute_cast(dragon)
        self.assertNotIn('longzun_aux_crime_points', dragon.skill_budgets)
        self.assertFalse(any('龙尊附伤实验' in e for e in engine.log.events))

    def test_zero_attack_damage_from_immunity_still_spends_one_point(self):
        target = unit(20, 1, no_damage=1)
        engine, dragon, handler = setup([target])
        handler.on_big_round_start(engine, dragon, 1)
        engine._execute_cast(dragon)
        self.assertTrue(engine.log.steps[0].hits[0].immune)
        self.assertEqual(engine.log.steps[0].hits[0].to_hp, 0)
        self.assertEqual(target.hp, 9_800_000)
        self.assertEqual(dragon.skill_budgets['longzun_aux_crime_points'], 2)

    def test_crime_is_direct_destruction_but_other_destruction_is_still_blocked(self):
        target = unit(20, 1, no_damage=1)
        target.flags.add("非直接伤害归零")
        engine, dragon, handler = setup([target])
        handler.on_big_round_start(engine, dragon, 1)
        engine._execute_cast(dragon)

        self.assertEqual(engine.log.steps[0].hits[0].to_hp, 0)
        self.assertEqual(target.hp, 9_800_000)
        self.assertEqual(dragon.skill_budgets['longzun_aux_crime_points'], 2)
        self.assertIn("非直接伤害归零", target.flags)
        ordinary = strike(dragon, target, 200, kind=DamageKind.DESTROY)
        self.assertEqual(ordinary.to_hp, 0)
        self.assertEqual(target.hp, 9_800_000)

    def test_each_surviving_direct_target_spends_one_then_authority_is_independent(self):
        enemies = [unit(20, 1, y=0, vigour=10), unit(21, 1, y=1, vigour=20),
                   unit(22, 1, y=2, vigour=130)]
        engine, dragon, handler = setup(enemies)
        dragon.skill_budgets['longzun_aux_crime_points'] = 2
        dragon.vigour = 100
        engine._execute_cast(dragon)
        self.assertEqual([u.hp for u in enemies], [9_400_000, 9_600_000, 9_700_000])
        self.assertEqual(dragon.skill_budgets['longzun_aux_crime_points'], 0)
        events = [e for e in engine.log.events if '龙尊附伤实验' in e]
        self.assertEqual(len(events), 3)
        self.assertIn('[罪裁]', events[0])
        self.assertIn('[罪裁]', events[1])
        self.assertIn('[权能]', events[2])
        self.assertEqual([h.target_uid for h in engine.log.steps[0].hits], [20, 21])
        self.assertEqual([t['key'] for t in simulated_actions(engine.log)[0]['targets']],
                         ['1:20', '1:21'])

    def test_auxiliary_kill_pays_true_death_once(self):
        soul = SoulState(1, get_resonance_rule(220480))
        front, back = unit(20, 1, hp=300_000), unit(21, 1, y=1)
        engine, dragon, handler = setup([front, back], soul1=soul)
        handler.on_big_round_start(engine, dragon, 1)
        engine._execute_cast(dragon)
        self.assertEqual(front.hp, 0)
        self.assertTrue(front.first_death_paid)
        self.assertEqual(soul.points, 2)
        self.assertFalse(engine.log.steps[0].hits[0].died)
        self.assertEqual(engine.log.steps[0].hits[0].to_hp, 200_000)
        engine._handle_true_deaths([front])
        self.assertEqual(soul.points, 2)

    def test_direct_kill_does_not_spend_crime_point(self):
        front = unit(20, 1, hp=100_000)
        engine, dragon, handler = setup([front, unit(21, 1, y=1)])
        handler.on_big_round_start(engine, dragon, 1)
        engine._execute_cast(dragon)
        self.assertEqual(front.hp, 0)
        self.assertEqual(dragon.skill_budgets['longzun_aux_crime_points'], 3)
        self.assertFalse(any('龙尊附伤实验' in e for e in engine.log.events))

    def test_destruction_keeps_block_points_and_uses_existing_guard_and_shield(self):
        target = unit(20, 1, block_point=1000, shield_att=100_000, shield_bb=100_000)
        engine, dragon, handler = setup([target])
        target.star_guard_rate, target.star_guard_mode = 0.18, 'pre_shield'
        dragon.skill_budgets['longzun_aux_crime_points'] = 1
        handler.on_after_hit(engine, dragon, target, HitResult('a', 'b', 200), False)
        self.assertEqual(target.block_point, 1000)
        self.assertEqual(target.shield_att, 0)
        self.assertEqual(target.shield_bb, 100_000)
        self.assertEqual(target.hp, 9_936_000)

    def test_authority_damage_continues_after_three_immunity_grants(self):
        target = unit(20, 1)
        engine, dragon, handler = setup([target])
        for _ in range(4):
            handler.on_after_cast(engine, dragon, True, [])
        self.assertEqual(target.hp, 8_800_000)
        self.assertEqual(dragon.no_damage, 4)  # one entry charge + three super grants
        self.assertEqual(dragon.skill_budgets['longzun_aux_immunity_uses'], 3)
        self.assertEqual(len([e for e in engine.log.events if '[权能]' in e]), 4)
        dragon.flags.discard('龙尊权能')
        handler.on_after_cast(engine, dragon, True, [])
        self.assertEqual(target.hp, 8_800_000)
        self.assertEqual(dragon.no_damage, 4)

    def test_authority_immunity_is_capped_on_default_path(self):
        engine, dragon, handler = setup(enabled=False)
        dragon.flags.add('龙尊权能')
        initial_no_damage = dragon.no_damage

        for _ in range(4):
            handler.on_after_cast(engine, dragon, True, [])

        self.assertEqual(dragon.no_damage - initial_no_damage, 3)
        self.assertEqual(dragon.skill_budgets['longzun_aux_immunity_uses'], 3)


if __name__ == '__main__':
    unittest.main()

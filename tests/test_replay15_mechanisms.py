"""Portable mechanism regressions; no source replay or server RNG is required."""
import random
import unittest
from unittest.mock import patch

from engine.challenge import make_screenshot_transform_challenge
from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.registry import SkillHandler, SkillSpec


def unit(uid, team, **kwargs):
    values = dict(uid=uid, team_id=team, race_id=9000 + uid, name=f'U{team}:{uid}',
                  x=0, y=0, hp=100_000_000, hp_max=100_000_000,
                  base_hp_max=100_000_000, atk=100_000, vigour=0,
                  crit_rate=0, anti_crit_rate=10, hit_rate=10, dodge_rate=0,
                  block_rate=0, pierce_rate=0)
    values.update(kwargs)
    return Unit(**values)


class Replay15MechanismTests(unittest.TestCase):
    def test_enemy_turn_revival_combo_waits_for_allied_cast(self):
        ally = unit(10, 0)
        noah = unit(11, 0, y=1, race_id=6874, hp=1000, hp_max=1000,
                    base_hp_max=1000)
        enemy = unit(12, 1, y=1)
        engine = BattleEngine([ally, noah], [enemy], rng=random.Random(42))
        engine._phase_battle_enter()
        engine._run_full_turn(1, enemy)
        self.assertTrue(noah.alive)
        self.assertIn('revived:时朔复生', noah.flags)
        self.assertEqual([s.team_id for s in engine.log.steps], [1])
        self.assertEqual(len(noah.combo_ready), 1)
        engine._run_full_turn(0, ally)
        self.assertEqual([s.actor_uid for s in engine.log.steps], [12, 10, 11])
        self.assertFalse(noah.combo_ready)

    def test_pending_combo_survives_other_team_turn_and_keeps_priority(self):
        actor = unit(10, 0)
        direct = unit(11, 0, x=1)
        chain = unit(12, 0, x=2)
        enemy = unit(20, 1)
        engine = BattleEngine([actor, direct, chain], [enemy])
        engine.grant_combo(direct, source_id=direct.uid, mode='direct')
        engine.grant_combo(chain, source_id=chain.uid, mode='chain')
        engine._run_full_turn(1, enemy)
        self.assertEqual([s.actor_uid for s in engine.log.steps], [20])
        engine._run_full_turn(0, actor)
        self.assertEqual([s.actor_uid for s in engine.log.steps], [20, 10, 12, 11])

    def test_pending_combo_is_cleared_by_true_death_even_if_revived(self):
        ally, pending, enemy = unit(10, 0), unit(11, 0), unit(20, 1)
        engine = BattleEngine([ally, pending], [enemy])
        engine.grant_combo(pending, source_id=pending.uid)
        pending.on_true_death()
        engine._run_full_turn(0, ally)
        self.assertEqual([s.actor_uid for s in engine.log.steps], [10])

    def test_jiu_combo_branch_cannot_gain_intent_after_changing_target_role(self):
        jiu = unit(10, 0, race_id=7320)
        front = unit(20, 1, role='神攻', hp=100_000)
        balance = unit(21, 1, y=1, role='神平衡')
        engine = BattleEngine([jiu], [front, balance], rng=random.Random(42))
        engine._phase_battle_enter()
        engine._run_full_turn(0, jiu)
        self.assertEqual([s.hits[0].target_uid for s in engine.log.steps], [20, 21, 21])
        self.assertEqual([s.hits[0].mult_pct for s in engine.log.steps], [200, 200, 200])
        self.assertTrue(all('属性克制×1.5' in s.hits[0].log for s in engine.log.steps))
        engine.log.steps.clear()
        engine._run_full_turn(0, jiu)
        self.assertEqual([s.hits[0].mult_pct for s in engine.log.steps], [650])

    def test_jiu_intent_branch_only_boosts_first_hit_with_legal_reserve(self):
        jiu = unit(10, 0, race_id=7320)
        target = unit(20, 1, role='神平衡')
        engine = BattleEngine([jiu], [target])
        engine.grant_combo_reserve(jiu)
        engine._run_full_turn(0, jiu)
        self.assertEqual([s.hits[0].mult_pct for s in engine.log.steps], [650, 200])

    def test_jiu_retains_legal_combo_reserve_and_two_extra_hits(self):
        jiu = unit(10, 0, race_id=7320)
        engine = BattleEngine([jiu], [unit(20, 1, role='神攻')])
        engine.grant_combo_reserve(jiu)
        engine._run_full_turn(0, jiu)
        self.assertEqual([s.hits[0].mult_pct for s in engine.log.steps], [200] * 4)

    def test_elite_target_minimum_is_independent_of_damage_floor_and_cached_spec(self):
        cached = SkillSpec(mult_pct=100)

        class CachedHandler(SkillHandler):
            def get_skill_spec(self, *args):
                return cached

        boss = unit(20, 1, is_elite=True, transformed_from=9999)
        engine = BattleEngine([unit(10, 0), unit(11, 0, y=1)], [boss],
                              challenge=make_screenshot_transform_challenge())
        with patch('engine.runner.get_handler_for_unit', return_value=CachedHandler()):
            engine._execute_cast(boss)
        self.assertEqual([h.mult_pct for h in engine.log.steps[-1].hits], [100, 100])
        self.assertEqual((cached.mult_pct, cached.target_count, cached.target_mode), (100, 1, 'front'))

    def test_elite_supplements_max_fp_without_changing_primary(self):
        class PriorityHandler(SkillHandler):
            def get_skill_spec(self, *args):
                return SkillSpec(mult_pct=200, target_mode='max_fp')

        boss = unit(20, 1, is_elite=True, transformed_from=9999)
        targets = [unit(10, 0), unit(11, 0, y=1, fight_power=99999), unit(12, 0, y=2)]
        engine = BattleEngine(targets, [boss], challenge=make_screenshot_transform_challenge())
        with patch('engine.runner.get_handler_for_unit', return_value=PriorityHandler()):
            engine._execute_cast(boss)
        self.assertEqual([h.target_uid for h in engine.log.steps[-1].hits], [11, 10])

    def test_elite_focus_and_death_do_not_create_replacement_recipients(self):
        boss = unit(20, 1, is_elite=True, transformed_from=7319)
        tank = unit(10, 0, hp=1)
        other = unit(11, 0, y=1)
        engine = BattleEngine([tank, other], [boss],
                              challenge=make_screenshot_transform_challenge())
        engine.set_focus(tank, '集中·全体')
        engine._execute_cast(boss)
        self.assertEqual([h.target_uid for h in engine.log.steps[-1].hits], [10])
        self.assertEqual(other.hp, other.hp_max)

    def test_non_elite_jiu_still_has_one_target(self):
        jiu = unit(10, 0, race_id=7320)
        engine = BattleEngine([jiu], [unit(20, 1), unit(21, 1, y=1)])
        engine._execute_cast(jiu)
        self.assertEqual(len(engine.log.steps[-1].hits), 1)


if __name__ == '__main__':
    unittest.main()

"""Diamond Jiu resonance regressions, independent of the local replay corpus."""
import random
import unittest

from engine.models import Unit
from engine.runner import BattleEngine
from engine.soul import SoulState, get_resonance_rule


def unit(uid, team, **kwargs):
    values = dict(uid=uid, team_id=team, race_id=90000 + uid, name=f'U{team}:{uid}',
                  x=0, y=0, hp=100_000_000, hp_max=100_000_000,
                  base_hp_max=100_000_000, atk=100_000, vigour=0,
                  crit_rate=0, anti_crit_rate=10, hit_rate=10, dodge_rate=0,
                  block_rate=0, pierce_rate=0)
    values.update(kwargs)
    return Unit(**values)


class DiamondJiuTests(unittest.TestCase):
    def test_resonance_changes_real_attack_and_adds_generic_shield_only_once(self):
        jiu = unit(10, 0, race_id=7301, hp=50_000_000,
                   skill_ids={'normal': 107301, 'super': 207301})
        target = unit(20, 1, role='神平衡')
        soul = SoulState(0, get_resonance_rule(220482), points=15, owner_uid=10)
        engine = BattleEngine([jiu], [target], soul0=soul, rng=random.Random(42))
        engine._phase_battle_enter()
        engine._try_trigger_resonance_chain()
        self.assertEqual(soul.triggered, 1)
        self.assertEqual((jiu.hp, jiu.shield_att), (50_000_000, 30_000_000))
        self.assertEqual(jiu.crit_rate, 0)
        self.assertFalse(jiu.has_status('暴伤提升'))
        self.assertNotIn('jiu_resonated', jiu.flags)
        self.assertEqual(jiu.skill_ids, {'normal': 107302, 'super': 207302})
        step = engine.log.steps[0]
        self.assertEqual((step.skill_id, step.is_resonance), (107302, True))
        self.assertEqual(step.hits[0].mult_pct, 650)
        self.assertIn('属性克制×1.5', step.hits[0].log)
        self.assertLess(target.hp, target.hp_max)

    def test_unresonated_attack_stays_100_and_does_not_drop_a_whole_enemy_soul(self):
        jiu = unit(10, 0, race_id=7301)
        enemy_soul = SoulState(1, get_resonance_rule(220480), points=10)
        engine = BattleEngine([jiu], [unit(20, 1)], soul1=enemy_soul)
        engine._phase_battle_enter()
        engine._run_full_turn(0, jiu)
        self.assertEqual(len(engine.log.steps), 1)
        self.assertEqual(engine.log.steps[0].hits[0].mult_pct, 100)
        self.assertIn('属性克制×1.5', engine.log.steps[0].hits[0].log)
        self.assertEqual(enemy_soul.points, 10)

    def test_combo_branch_is_fixed_for_the_complete_turn_even_when_target_dies(self):
        jiu = unit(10, 0, race_id=7302)
        front = unit(20, 1, role='神攻', hp=100_000)
        balance = unit(21, 1, y=1, role='神平衡')
        enemy_soul = SoulState(1, get_resonance_rule(220480), points=10)
        engine = BattleEngine([jiu], [front, balance], soul1=enemy_soul)
        engine._phase_battle_enter()
        engine._run_full_turn(0, jiu)
        self.assertEqual([s.hits[0].target_uid for s in engine.log.steps], [20, 21, 21])
        self.assertEqual([s.hits[0].mult_pct for s in engine.log.steps], [200, 200, 200])
        self.assertEqual(enemy_soul.points, 9)  # 首次真死+2魂，三次克制攻击-3魂
        engine.log.steps.clear()
        engine._run_full_turn(0, jiu)
        self.assertEqual([s.hits[0].mult_pct for s in engine.log.steps], [650])
        self.assertEqual(enemy_soul.points, 6)

    def test_counter_collection_includes_intent_and_turn_end_soul_is_capped(self):
        jiu = unit(10, 0, race_id=7302)
        allies = [unit(i, 0, y=i - 10) for i in (11, 12, 13)]
        soul = SoulState(0, get_resonance_rule(220482), owner_uid=10)
        enemy_soul = SoulState(1, get_resonance_rule(220480), points=10)
        engine = BattleEngine([jiu] + allies, [unit(20, 1, role='神盾')],
                              soul0=soul, soul1=enemy_soul)
        engine._phase_battle_enter()
        engine._run_full_turn(0, jiu)
        self.assertEqual(engine.log.steps[0].hits[0].mult_pct, 650)
        self.assertEqual((soul.points, soul.counter_mult_acc), (9, 50))
        self.assertEqual(enemy_soul.points, 7)

    def test_turn_end_uses_entry_attributes_and_non_counter_hit_has_no_fallback_soul(self):
        owner = unit(10, 0, race_id=7301)
        actor = unit(11, 0)
        soul = SoulState(0, get_resonance_rule(220482), owner_uid=10)
        engine = BattleEngine([owner, actor], [unit(20, 1)], soul0=soul)
        engine._phase_battle_enter()
        actor.attr = '25'
        owner.attr = '25'
        engine._run_full_turn(0, actor)
        self.assertEqual(soul.points, 2)
        self.assertEqual(soul.counter_mult_acc, 0)
        engine._run_full_turn(1, engine.sides[1].units[0])
        self.assertEqual(soul.points, 2)

    def test_dead_owner_revives_without_duplicate_shield_or_blackgold_heal(self):
        jiu = unit(10, 0, race_id=7301, hp=0, base_hp_max=1_000_003,
                   hp_max=1_000_003)
        ally = unit(11, 0, y=1)
        soul = SoulState(0, get_resonance_rule(220482), points=14, owner_uid=10)
        engine = BattleEngine([jiu, ally], [unit(20, 1, role='神盾')], soul0=soul)
        engine._phase_battle_enter()
        engine._try_trigger_resonance_chain()
        self.assertEqual(jiu.hp, 200_000)
        self.assertEqual(jiu.shield_att, 0)
        self.assertEqual(engine.log.steps[0].skill_id, 107302)

    def test_true_death_discards_unsettled_drop_before_revived_ally_turn(self):
        jiu, ally = unit(10, 0, race_id=7302), unit(11, 0, y=1)
        enemy_soul = SoulState(1, get_resonance_rule(220480), points=10)
        engine = BattleEngine([jiu, ally], [unit(20, 1, role='神盾')], soul1=enemy_soul)
        engine._phase_battle_enter()
        engine._execute_cast(jiu)
        self.assertEqual(enemy_soul.points, 10)  # 完整出手尚未结束
        self.assertEqual(jiu.skill_budgets['diamond_jiu_counter_mult'], 650)
        jiu.hp = 0
        engine._handle_true_deaths([jiu])
        jiu.apply_heal(20_000_000, is_revive=True)
        engine._run_full_turn(0, ally)
        self.assertEqual(enemy_soul.points, 10)  # 复活后的队友回合不得结算旧降魂
        self.assertNotIn('diamond_jiu_counter_mult', jiu.skill_budgets)

    def test_true_death_gives_diamond_soul_only_once(self):
        owner, ally = unit(10, 0, race_id=7301), unit(11, 0, hp=0)
        soul = SoulState(0, get_resonance_rule(220482), owner_uid=10)
        engine = BattleEngine([owner, ally], [unit(20, 1)], soul0=soul)
        engine._handle_true_deaths([ally])
        engine._handle_true_deaths([ally])
        self.assertEqual(soul.points, 2)


if __name__ == '__main__':
    unittest.main()

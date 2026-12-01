import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine import hero_skills as hero_fx
from engine.config import data_path
from engine.data_loader import load_battle_from_replay
from engine.models import Unit
from engine.replay_compare import compare_bundle
from engine.runner import BattleEngine


def unit(uid, team, attr, race_id=9000, x=0, y=0, name='U', **kw):
    return Unit(uid=uid, race_id=race_id, name=name, team_id=team, x=x, y=y, attr=attr, **kw)


def noah_team():
    # 神光 / 神灵 / 神无极 / 神光：4位且3种
    return [unit(4, 1, '25', race_id=7517, name='[灵初]擎穹凰临·诺亚', x=2, y=2),
            unit(3, 1, '26', x=0, y=0), unit(5, 1, '27', x=0, y=1), unit(2, 1, '25', x=1, y=0)]


class TestNoahHeroSkill(unittest.TestCase):
    def test_condition_counts_used_units_only(self):
        team = noah_team()
        self.assertTrue(hero_fx.noah_condition_met(team))
        # 只有2种神属性：不触发
        self.assertFalse(hero_fx.noah_condition_met([unit(i, 1, '25') for i in range(5)]))
        # 契约兽不算“使用”的精灵
        team[3].is_contract = True
        self.assertFalse(hero_fx.noah_condition_met(team))

    def test_big_round_start_grants_preempt_only_with_hero_selected(self):
        enemy = [unit(1, 0, '23')]
        e = BattleEngine(enemy, noah_team(), hero_skills={1: 307517})
        hero_fx.on_big_round_start(e, 1)
        noah = e.sides[1].units[0]
        self.assertTrue(noah.has_status('抢占先机'))
        e2 = BattleEngine([unit(1, 0, '23')], noah_team(), hero_skills={1: 307605})
        hero_fx.on_big_round_start(e2, 1)
        self.assertFalse(e2.sides[1].units[0].has_status('抢占先机'))

    def test_mark_stacks_after_hits_and_spreads_on_death(self):
        a = unit(1, 0, '23', x=1, y=0)
        b = unit(2, 0, '23', x=1, y=1)
        c = unit(3, 0, '23', x=0, y=0)
        e = BattleEngine([a, b, c], noah_team(), hero_skills={1: 307517})
        noah = e.sides[1].units[0]
        hero_fx.on_big_round_start(e, 1)
        hero_fx.on_before_cast(e, noah, [a])
        self.assertTrue(a.has_status('凰临印记'))
        self.assertEqual(hero_fx.anti_crit_penalty(a), 0.0)  # 受到攻击后才降低
        # 只在下1次出手前挂印记
        hero_fx.on_before_cast(e, noah, [b])
        self.assertFalse(b.has_status('凰临印记'))
        for _ in range(4):
            hero_fx.on_after_hit(e, a, True)
        self.assertAlmostEqual(hero_fx.anti_crit_penalty(a), 0.90)  # 最多3层
        hero_fx.on_after_hit(e, a, False)
        self.assertAlmostEqual(hero_fx.anti_crit_penalty(a), 0.90)
        a.hp = 0
        hero_fx.on_death(e, a)
        self.assertAlmostEqual(hero_fx.anti_crit_penalty(b), 0.60)  # 同纵列 x=1
        self.assertEqual(hero_fx.anti_crit_penalty(c), 0.0)
        hero_fx.on_after_hit(e, b, True)
        self.assertAlmostEqual(hero_fx.anti_crit_penalty(b), 0.60)
        hero_fx.on_after_hit(e, b, True)
        self.assertEqual(hero_fx.anti_crit_penalty(b), 0.0)  # 持续2次受击


class TestNoahReplayFirstActor(unittest.TestCase):
    def test_superbaihu_replay_noah_acts_first(self):
        path = data_path('replay_dir', 'data/replays') / '20261120191638-1-fail.txt'
        if not path.exists():
            self.skipTest('本机缺少战报')
        bundle = load_battle_from_replay(str(path), 0)
        self.assertEqual(bundle.hero_skills, {0: 307217, 1: 307517})
        result = compare_bundle(bundle, 42)
        first_off, first_eng = result['official_trace'][0], result['engine_trace'][0]
        self.assertEqual(first_off['actor'], [1, 4])
        self.assertEqual(first_eng['actor'], [1, 4])
        self.assertEqual(first_eng['targets'][0]['key'], first_off['targets'][0]['key'])


if __name__ == '__main__':
    unittest.main()

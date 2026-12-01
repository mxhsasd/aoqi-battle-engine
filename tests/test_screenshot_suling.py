import unittest
from engine.models import Unit
from engine.runner import BattleEngine
from engine.data_loader import load_battle_from_replay
from engine.profiles import apply_profile
from engine.replay_compare import compare_bundle
from pathlib import Path

class ScreenshotSulingTests(unittest.TestCase):
    def test_both_sides_share_completed_turn_counter_entry_threshold_is_fixed(self):
        a=Unit(1,9001,'[灵初]a',0,0,0,crit_rate=1.5)
        b=Unit(2,9002,'[灵初]b',1,0,0,crit_rate=1.49)
        e=BattleEngine([a],[b]);e._phase_battle_enter();b.crit_rate=2
        for i in range(9):e._run_full_turn(i%2,None)
        self.assertEqual(e.completed_full_turns,9)
        self.assertEqual(a.crit_rate,1.5)
        e._run_full_turn(1,None)
        self.assertAlmostEqual(a.crit_rate,1.7)
        self.assertEqual(b.crit_rate,2)

    def test_replay_hp_is_not_increased_again(self):
        u=Unit(1,9001,'[灵初]a',0,0,0,anti_crit_rate=2,from_replay=True)
        e=BattleEngine([u],[Unit(2,9002,'b',1,0,0)])
        e._phase_battle_enter()
        self.assertEqual(u.hp_max,1000000)

    def test_replay7_random_branches_match_without_forcing(self):
        fixture=Path(__file__).parent/'fixtures/trial_zhengyi_duola.json'
        r=compare_bundle(load_battle_from_replay(str(fixture)),profile={'label':'screenshot regression','stats_source':'swf_trial_set3','duola_rules':'local_legacy'})
        self.assertEqual(len(r['official_trace']),len(r['engine_trace']))
        for a,b in zip(r['official_trace'],r['engine_trace']):
            self.assertEqual(a['actor'],b['actor'])
            self.assertEqual([(t['crit'],t['block'],t['hit']) for t in a['targets']],[(t['crit'],t['block'],t['hit']) for t in b['targets']])
        self.assertIsNotNone(r['first_divergence'])

if __name__=='__main__':unittest.main()

import unittest,copy
from pathlib import Path
from engine.models import Unit
from engine.damage import strike
from engine.profiles import validate_profile,apply_profile
from engine.data_loader import load_battle_from_replay
class BadgeExperimentTests(unittest.TestCase):
 def test_body_and_total_keep_pierce_distinct(self):
  for mode,expected in [('off',1600),('body',1598),('total',1596)]:
   a=Unit(1,9000,'a',0,0,0,atk=1000,pierce_rate=.01,badge_attack_rate=.05,badge_experiment_mode=mode)
   b=Unit(2,9001,'b',1,0,0,star_guard_mode='settled_before_shield',badge_defense_rate=.05,badge_experiment_mode=mode)
   h=strike(a,b,100,force_crit=False,force_block=True,force_dodge=False)
   self.assertEqual(h.to_hp,expected)
 def test_validation_requires_compatible_order(self):
  with self.assertRaises(ValueError):validate_profile({'label':'bad','badge_experiment':'body'})
  with self.assertRaises(ValueError):validate_profile({'label':'bad','badge_experiment':'unknown'})
 def test_reapply_resets_experimental_effects(self):
  b=load_battle_from_replay(str(Path(__file__).parent/'fixtures/trial_zhengyi_duola.json'))
  p={'label':'test','stats_source':'swf_trial_set3','star_experiment':{'shilu_fixed':.12,'guard_mode':'settled_before_shield'},'badge_experiment':'body'}
  apply_profile(b,p)
  self.assertEqual(b.team0_units[0].badge_attack_rate,.05)
  self.assertEqual(b.team1_units[0].badge_defense_rate,.05)
  apply_profile(b,{'label':'off','stats_source':'swf_trial_set3'})
  self.assertEqual(b.team0_units[0].badge_attack_rate,0)
  self.assertEqual(b.team1_units[0].badge_defense_rate,0)
if __name__=='__main__':unittest.main()


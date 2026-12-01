import unittest
from pathlib import Path
from engine.data_loader import load_battle_from_replay
from engine.profiles import apply_profile
class FullTeamStarTests(unittest.TestCase):
 def test_star_roles_come_from_presets(self):
  b=load_battle_from_replay(str(Path(__file__).parent/'fixtures/trial_luyin_3v3.json'))
  apply_profile(b,{'label':'test','stats_source':'swf_lingchu_set3','star_experiment':{'shilu_fixed':.12,'guard_mode':'settled_before_shield'}})
  units={u.race_id:u for u in b.team0_units+b.team1_units}
  self.assertEqual(units[7580].star_shilu_boost,.12)
  self.assertEqual(units[7664].star_shilu_boost,.12)
  self.assertEqual(units[7573].star_guard_rate,.18)
  self.assertEqual(units[6486].star_guard_rate,.18)
  self.assertEqual(units[6486].star_shilu_boost,0)
 def test_shilu_can_be_removed_from_one_unit_without_disabling_other_stars(self):
  b=load_battle_from_replay(str(Path(__file__).parent/'fixtures/trial_luyin_3v3.json'))
  profile={'label':'single-unit shilu removal test','stats_source':'swf_lingchu_set3',
           'star_experiment':{'shilu_fixed':.12,'guard_mode':'settled_before_shield',
                              'shilu_excluded_units':['0:3392']}}
  apply_profile(b,profile)
  units={(u.team_id,u.uid):u for u in b.team0_units+b.team1_units}
  self.assertEqual(units[(0,3392)].star_shilu_boost,0)
  self.assertEqual(units[(0,3384)].star_shilu_boost,.12)
  self.assertEqual(units[(0,3383)].star_guard_rate,.18)
  self.assertEqual(units[(1,3215)].star_guard_rate,.18)
  with self.assertRaisesRegex(ValueError,'排除单位不存在'):
   apply_profile(b,{**profile,'star_experiment':{**profile['star_experiment'],'shilu_excluded_units':['0:9999']}})
 def test_all_team_badges_are_loaded_from_active_default_slots(self):
  b=load_battle_from_replay(str(Path(__file__).parent/'fixtures/trial_luyin_3v3.json'))
  apply_profile(b,{'label':'badge team test','stats_source':'swf_lingchu_set3',
                  'star_experiment':{'shilu_fixed':.12,'guard_mode':'settled_before_shield'},'badge_experiment':'body'})
  units={u.race_id:u for u in b.team0_units+b.team1_units}
  for rid in (7664,7580,6510):self.assertEqual(units[rid].badge_attack_rate,.05)
  for rid in (7573,6486,6506):self.assertEqual(units[rid].badge_defense_rate,.05)
  # Attack badge must also apply to targets without Sacred Guard; ordering is an independent experiment.
  self.assertEqual(units[6510].star_guard_mode,'settled_before_shield')
  self.assertEqual(units[6510].star_guard_rate,0)

if __name__=='__main__':unittest.main()

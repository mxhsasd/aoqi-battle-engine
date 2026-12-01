import unittest,json,re,math
from pathlib import Path
from engine.trial_stats import load_trial_builds,calculate_trial_build
from engine.models import Unit
from engine.profiles import apply_profile
from types import SimpleNamespace
class AllLingchuStatsTests(unittest.TestCase):
 def test_all_records_recalculate_without_missing_numeric_fields(self):
  db=load_trial_builds(True)
  self.assertGreaterEqual(len(db),939)
  for rid,r in db.items():
   with self.subTest(rid=rid):
    self.assertEqual(calculate_trial_build(r),r['stats'])
    self.assertGreater(r['stats']['生命'],0)
    self.assertTrue(all(math.isfinite(v) for v in r['stats'].values()))
 def test_existing_169_canonical_names_all_covered(self):
  root=Path(__file__).resolve().parent.parent
  old=json.loads((root/'data/pet_stats_lingchu169.json').read_text(encoding='utf-8'))
  names={re.sub(r'^\[[^]]+\]','',r['name']) for r in load_trial_builds(True).values()}
  self.assertEqual(set(old['pets'])-names,set())
 def test_verified_pair_unchanged_and_lei_skin_present(self):
  db=load_trial_builds(True)
  for rid,r in load_trial_builds().items():self.assertEqual(db[rid]['stats'],r['stats'])
  self.assertEqual(db['7433']['canonical_race_id'],6984)
  self.assertIn('6984',db)
  self.assertEqual(db['7450']['canonical_race_id'],7447)
  self.assertEqual(db['7450']['canonical_source'],'PetDictionaryDataItem.groupRaceId')
 def test_extended_profile_applies_lei_without_changing_observed_hp(self):
  u=Unit(1,7433,'[炫彩]夕辉映影·雷',0,0,0,hp=123456,hp_max=123456,from_replay=True)
  b=SimpleNamespace(team0_units=[u],team1_units=[],raw_br={'or':{'team':[]}})
  apply_profile(b,{'label':'test','stats_source':'swf_lingchu_set3'})
  self.assertEqual(u.hp,123456)
  self.assertEqual(u.patk,load_trial_builds(True)['7433']['stats']['超物攻'])
 def test_order_spirit_inherits_complete_build_and_has_no_role(self):
  body=Unit(1,7355,'[灵初]恒规秩序·龙尊',0,0,0,hp=3121773,hp_max=3121773,from_replay=True)
  spirit=Unit(2,7356,'[灵初]恒规秩序·龙尊',0,2,1,hp=3121773,hp_max=3121773,
              atk=321000,patk=320000,matk=1000,pdef=123456,mdef=234567,def_val=234567,
              speed=900,dodge_rate=.21,block_rate=.31,anti_crit_rate=.41,
              enhance_point=77,resist_point=88,resist_base=88,qiguan_level=3,from_replay=True)
  b=SimpleNamespace(team0_units=[body,spirit],team1_units=[],raw_br={'or':{'team':[]}})
  apply_profile(b,{'label':'7356 inherits Longzun offense','stats_source':'swf_lingchu_set3'})
  for field in ('base_hp_max','speed','patk','matk','atk','pdef','mdef','def_val','hit_rate',
                'dodge_rate','pierce_rate','crit_rate','block_rate','anti_crit_rate',
                'enhance_point','resist_point','resist_base','qiguan_level'):
   with self.subTest(field=field):
    self.assertEqual(getattr(spirit,field),getattr(body,field))
  self.assertEqual(spirit.role,'')
if __name__=='__main__':unittest.main()

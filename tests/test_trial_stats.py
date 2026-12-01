import unittest
from pathlib import Path
from engine.trial_stats import load_trial_builds,calculate_trial_build
from engine.profiles import apply_profile
from engine.data_loader import load_battle_from_replay
from engine.runner import BattleEngine
from engine.skills.core_pets import DuolaHandler

class TrialBuildTests(unittest.TestCase):
    def test_component_totals_preserve_repeated_star_traces(self):
        for r in load_trial_builds().values():
            for k,v in r['totals'].items():self.assertAlmostEqual(sum(c.get(k,0) for c in r['components'].values()),v)
            self.assertEqual(calculate_trial_build(r),r['stats'])

    def test_trial_resource_pools_override_stale_cache_and_reset(self):
        b=load_battle_from_replay(str(Path(__file__).parent/'fixtures/trial_zhengyi_duola.json'))
        for u in b.team0_units+b.team1_units:
            u.enhance_point=999
            u.resist_point=u.resist_base=999
        apply_profile(b,{'label':'resource validation','stats_source':'swf_trial_set3'})
        a,d=b.team0_units[0],b.team1_units[0]
        self.assertEqual((a.enhance_point,a.resist_point,a.resist_base),(100,84,84))
        self.assertEqual((d.enhance_point,d.resist_point,d.resist_base),(100,172,172))
        a.resist_point=d.resist_point=0
        a.reset_resist_for_big_round();d.reset_resist_for_big_round()
        self.assertEqual((a.resist_point,d.resist_point),(84,172))

    def test_selected_duola_hero_adds_only_team_combat_stats(self):
        from engine.trial_stats import apply_trial_team_auras
        b=load_battle_from_replay(str(Path(__file__).parent/'fixtures/trial_zhengyi_duola.json'))
        apply_profile(b,{'label':'hero validation','stats_source':'swf_trial_set3'})
        a,d=b.team0_units[0],b.team1_units[0]
        self.assertEqual((a.patk,a.pdef),(1058436,388853))
        self.assertEqual((d.patk,d.matk,d.pdef,d.mdef),(925912,227660,528418,472560))
        self.assertEqual((d.base_hp_max,d.hp_max,d.hp),(4207328,6899407,6899407))
        apply_trial_team_auras(b)
        self.assertEqual(d.pdef,528418)
        apply_profile(b,{"label":"repeat","stats_source":"swf_trial_set3"})
        self.assertEqual(d.pdef,528418)

    def test_independent_replay_hp_speed_and_shield_checks(self):
        b=load_battle_from_replay(str(Path(__file__).parent/'fixtures/trial_zhengyi_duola.json'))
        hp=[u.hp for u in b.team0_units+b.team1_units]
        apply_profile(b,{'label':'set3 validation','stats_source':'swf_trial_set3'})
        a,d=b.team0_units[0],b.team1_units[0]
        self.assertEqual(a.base_hp_max,a.hp)
        self.assertEqual((a.speed,d.speed),(b.team0_speed,b.team1_speed))
        self.assertEqual([u.hp for u in [a,d]],hp)
        e=BattleEngine([a],[d],duola_rules='local_legacy');e._phase_battle_enter()
        DuolaHandler().on_after_cast(e,d,True,[])
        # Independent value read from replay7 ab_shps, not input to calculator.
        self.assertEqual(d.shield_att,2103664)
        a.vigour=d.vigour=0;e._phase_big_round_start(2)
        self.assertEqual((a.vigour,d.vigour),(120,120))

if __name__=='__main__':unittest.main()

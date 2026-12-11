import random
import unittest
from pathlib import Path
from engine.damage import strike
from engine.models import DamageKind,Unit
from engine.trial_stats import load_trial_builds,calculate_trial_build,trial_damage_reduction
from engine.profiles import apply_profile
from engine.data_loader import load_battle_from_replay
from engine.replay_compare import compare_bundle
from engine.runner import BattleEngine
from engine.skills.core_pets import DuolaHandler

class TrialBuildTests(unittest.TestCase):
    def test_component_totals_preserve_repeated_star_traces(self):
        for r in load_trial_builds().values():
            for k,v in r['totals'].items():self.assertAlmostEqual(sum(c.get(k,0) for c in r['components'].values()),v)
            self.assertEqual(calculate_trial_build(r),r['stats'])

    def test_trial_damage_reduction_uses_active_star_and_badge_configuration(self):
        builds=load_trial_builds(True)
        self.assertAlmostEqual(trial_damage_reduction(builds['7616']),0.23)
        self.assertEqual(trial_damage_reduction(builds['7319']),0.0)

    def test_trial_loader_profile_survives_default_replay_comparison(self):
        fixture = str(Path(__file__).parent/'fixtures/trial_zhengyi_duola.json')
        bundle = load_battle_from_replay(fixture, trial=True)

        result = compare_bundle(bundle, 42)

        self.assertEqual(result['profile']['stats_source'], 'swf_lingchu_set3')
        self.assertEqual(result['profile']['duola_rules'], 'local_legacy')
        self.assertTrue(result['profile']['trial_damage_pool'])
        self.assertTrue(all('trial_damage_pool' in unit.flags
                            for unit in bundle.team0_units + bundle.team1_units))

    def test_trial_hero_star_and_badge_reductions_share_trial_damage_pool(self):
        attacker=Unit(1,7605,'[灵初]Vespera',0,0,0,attr='22',atk=1_068_781,patk=1_068_781,
                      hero_atk_boost=True,pierce_rate=0.38,crit_rate=0)
        target=Unit(2,7616,'[灵初]Ares',1,0,0,attr='21',atk=1_042_713,pdef=536_291,
                    def_val=536_291,hp=5_348_035,hp_max=5_348_035,block_point=200,
                    hero_dmg_red=True,trial_damage_red=0.23,
                    flags={'stats_swf_trial','trial_hero_aura_applied','trial_damage_pool'})
        hit=strike(attacker,target,200.0,kind=DamageKind.ATTACK,attack_type='physical',
                   countered=True,rng=random.Random(42),vigour_used=130,is_super=True,
                   force_crit=False,force_block=True,force_dodge=False)
        self.assertAlmostEqual(hit.to_hp,787_480,delta=2)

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

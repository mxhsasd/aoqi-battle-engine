import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from engine.config import data_path
from engine.data_loader import extract_reports, load_battle_from_replay, load_pet_stats
from engine.models import Unit
from engine.replay_compare import compare_bundle
from engine.runner import BattleEngine
from engine.skills.core_pets import DuolaHandler
from engine.replay_compare import official_actions, first_divergence

class ReplayRegressionTests(unittest.TestCase):
    def test_tianxing_entry_immunity_is_not_counted_twice(self):
        with_marker = Unit(1, 7238, '[灵初]天刑罪裁·龙尊', 0, 0, 0,
                           from_replay=True, initial_buff_ids=[40200])
        without_marker = Unit(2, 7238, '[灵初]天刑罪裁·龙尊', 0, 1, 0)
        marker_only = Unit(3, 99999, 'target', 1, 0, 0,
                           from_replay=True, initial_buff_ids=[40200])
        engine = BattleEngine([with_marker, without_marker], [marker_only])
        engine._phase_battle_enter()
        for unit in (with_marker, without_marker, marker_only):
            with self.subTest(uid=unit.uid):
                self.assertEqual(unit.no_damage, 1)

    def test_tianxing_super_uses_weaker_secondary_multiplier(self):
        attacker = Unit(1, 7238, '[灵初]天刑罪裁·龙尊', 0, 0, 0, vigour=130)
        enemy = [Unit(i, 99999, 'target', 1, 0, i - 2, hp=10_000_000, hp_max=10_000_000)
                 for i in (2, 3)]
        engine = BattleEngine([attacker], enemy)
        engine._phase_battle_enter()
        engine._execute_cast(attacker)
        self.assertEqual([(h.target_uid, h.mult_pct) for h in engine.log.steps[-1].hits],
                         [(2, 400.0), (3, 200.0)])

    def record(self):
        return {'orrt':1,'cti':0,'cci':10,'si':200010,'csn':1,'pr':1,
                'cn':{'ahp':100,'avg':0,'ashp':0},
                'trl':[{'tti':1,'tci':20,'isse':True,'iscr':False,'isbl':False,'ishit':True,
                        'tn':{'att_hps':'-10,-20','ahp':70,'ashp':0,'avg':100}},
                       {'tti':0,'tci':11,'isse':False,'ishit':False,'tn':{'ahp':80}}]}

    def test_passive_events_are_not_casts_and_side_effects_are_not_targets(self):
        br={'fr':[{'rl':[{'orrt':2,'epbi':200047},self.record()]}]}
        a=official_actions(br)
        self.assertEqual(len(a),1)
        self.assertEqual([t['key'] for t in a[0]['targets']],['1:20'])
        self.assertEqual(a[0]['targets'][0]['hp_damage'],30)
        self.assertEqual(a[0]['location'],{'frame':0,'record':1})
        self.assertIn('0:11',a[0]['state_after'])

    def test_spirit_state_is_not_compared_as_a_combat_unit(self):
        spirit = {'team': [{'id': 1, 'players': [{'cts': [{'id': 1674, 'raceId': 7356}]}]}]}
        record = self.record()
        record['cti'] = 1
        record['cci'] = 1674
        record['cn'] = {'ahp': 0, 'avg': 0, 'ashp': 0}
        record['trl'] = [{'tti': 1, 'tci': 1674, 'tn': {'ahp': 0, 'avg': 0, 'ashp': 0}}]
        states = official_actions({'or': spirit, 'fr': [{'rl': [record]}]})[0]['state_after']
        self.assertNotIn('1:1674', states)

    def test_unverified_shield_snapshot_does_not_hide_attack_shield_delta(self):
        record = self.record()
        record['cn']['ab_shps'] = '-1_2586264_1'
        record['trl'][0]['tn']['att_shps'] = '-12,-8'
        official = official_actions({'fr': [{'rl': [record]}]})
        simulated = copy.deepcopy(official)
        simulated[0]['state_after']['0:10']['shield'] = 6896706

        self.assertEqual(official[0]['shield_fields']['0:10'],
                         {'ashp': 0, 'ab_shps': '-1_2586264_1'})
        self.assertIsNone(first_divergence(official, simulated))
        simulated[0]['targets'][0]['shield_damage'] = 0
        self.assertEqual(first_divergence(official, simulated)['field'], '1:20.shield_damage')

    def test_raw_effect_fields_do_not_turn_healing_recipients_into_attack_targets(self):
        record = self.record()
        record['cn']['ad_bfs'] = '0_40099_1'
        record['trl'][0]['tn']['bd_bfs'] = '1_41439_2'
        record['trl'][1]['tn']['ab_hps'] = '-1_1293132_3'
        official = official_actions({'fr': [{'rl': [record]}]})
        action = official[0]
        self.assertEqual(action['effect_fields'], {
            '0:10': {'ad_bfs': '0_40099_1'},
            '1:20': {'bd_bfs': '1_41439_2'},
            '0:11': {'ab_hps': '-1_1293132_3'},
        })
        self.assertEqual([t['key'] for t in action['targets']], ['1:20'])
        self.assertEqual(action['state_after']['0:11'], {'hp': 80})
        simulated = copy.deepcopy(official)
        del simulated[0]['effect_fields']
        self.assertIsNone(first_divergence(official, simulated))

    def test_first_damage_error_is_not_hidden_by_later_order_error(self):
        a=official_actions({'fr':[{'rl':[self.record(),self.record()]}]})
        b=copy.deepcopy(a); b[0]['targets'][0]['hp_damage']=50; b[1]['actor']=[1,99]
        d=first_divergence(a,b)
        self.assertEqual((d['action'],d['field']),(1,'1:20.hp_damage'))

    def test_actor_identity_includes_team(self):
        a=official_actions({'fr':[{'rl':[self.record()]}]}); b=copy.deepcopy(a)
        b[0]['actor']=[1,10]
        self.assertEqual(first_divergence(a,b)['field'],'actor')

    def test_state_and_length_differences(self):
        a=official_actions({'fr':[{'rl':[self.record()]}]}); b=copy.deepcopy(a)
        b[0]['state_after']['1:20']['hp']=69
        self.assertIsNone(first_divergence(a,b))
        b[0]['state_after']['1:20']['hp']=60
        self.assertEqual(first_divergence(a,b)['field'],'1:20.hp')
        self.assertEqual(first_divergence(a,[])['field'],'action_count')

    def test_multitarget_order_is_keyed_after_the_primary_target(self):
        a=[{'actor':[0,10],'is_super':True,'targets':[
            {'key':'1:20','hp_damage':10,'shield_damage':0,'crit':False,'block':False,'hit':True},
            {'key':'1:21','hp_damage':20,'shield_damage':0,'crit':False,'block':False,'hit':True},
            {'key':'1:22','hp_damage':30,'shield_damage':0,'crit':False,'block':False,'hit':True}],
            'state_after':{}}]
        b=copy.deepcopy(a)
        b[0]['targets'][1],b[0]['targets'][2]=b[0]['targets'][2],b[0]['targets'][1]
        self.assertIsNone(first_divergence(a,b))
        b[0]['targets'][0]['key']='1:99'
        self.assertEqual(first_divergence(a,b)['field'],'primary_target')

    def test_wrapped_export_formats(self):
        br={'or':{'team':[]},'fr':[]}
        for x in [br,{'br':br},{'reports':[br]},{'records':[{'reports':[br]}]}]:
            self.assertEqual(extract_reports(x),[br])
        with self.assertRaises(ValueError):extract_reports({'unrelated':[]})

    def test_exact_report_index_can_read_a_distinct_smaller_first_report(self):
        def report(uid, hp):
            return {"or": {"team": [{"id": 0, "players": [{"cts": [
                {"id": uid, "raceId": 999999, "maxHp": hp, "hp": hp}
            ]}]}]}, "fr": []}

        first, second = report(7, 100), report(8, 150)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "replay.json"
            path.write_text(json.dumps({"reports": [first, second]}), encoding="utf-8")
            self.assertEqual(load_battle_from_replay(str(path)).raw_br, second)
            self.assertEqual(load_battle_from_replay(str(path), 0, exact_report_index=True).raw_br, first)
            self.assertEqual(load_battle_from_replay(str(path), 1, exact_report_index=True).raw_br, second)

    def test_missing_stats_are_marked_and_replay_identity_preserved(self):
        br={'or':{'team':[{'id':0,'players':[{'cts':[{'id':7,'raceId':999999,'name':'unknown','maxHp':200000}]}]}]},'fr':[]}
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'replay.json';p.write_text(json.dumps({'reports':[br]}),encoding='utf-8-sig')
            with patch('engine.data_loader.lookup_pet_stats',return_value=None):
                u=load_battle_from_replay(str(p)).team0_units[0]
            self.assertTrue(u.from_replay)
            self.assertIn('stats_missing',u.flags)
            self.assertNotIn('stats_loaded',u.flags)

    def test_lineup_shield_is_not_loaded_as_combat_entry_shield(self):
        br={'or':{'team':[{'id':0,'players':[{'cts':[{'id':7,'raceId':999999,'name':'unknown','maxHp':200000,'hp':200000,'shp':2000000}]}]},
                            {'id':1,'players':[{'cts':[{'id':8,'raceId':999998,'name':'target','maxHp':200000,'hp':200000}]}]}]},'fr':[]}
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'replay.json';p.write_text(json.dumps({'reports':[br]}),encoding='utf-8-sig')
            with patch('engine.data_loader.lookup_pet_stats',return_value=None):
                bundle=load_battle_from_replay(str(p))
        self.assertEqual(bundle.team0_units[0].shield_att,0)

    def test_explicit_dola_resistance_allows_ares_lock_from_replay(self):
        path = data_path("compare_dir", "data/replays") / "战斗回9.json"
        if not path.exists():
            self.skipTest("本机缺少战斗回9.json")

        bundle = load_battle_from_replay(str(path))
        dola = next(u for u in bundle.team1_units if u.race_id == 6486)
        self.assertEqual(dola.resist_point, 84.0)

        result = compare_bundle(bundle, 42)
        official_second, engine_second = result["official_trace"][1], result["engine_trace"][1]
        self.assertEqual(official_second["actor"], [1, 3215])
        self.assertEqual(engine_second["actor"], [1, 3215])
        self.assertEqual(official_second["targets"], [])
        self.assertEqual(engine_second["targets"], [])

    def test_duola_does_not_gain_focus_just_from_dream_king(self):
        duola=Unit(1,6486,'[灵初]极睿知渊·哆啦',0,0,0)
        king=Unit(2,6496,'[灵初]追梦引航·王者',0,1,0)
        eng=BattleEngine([duola,king],[Unit(3,99999,'target',1,0,0)])
        DuolaHandler().on_battle_enter(eng,duola)
        self.assertIsNone(duola.focus)
        duola.flags.add('幻梦成真')
        DuolaHandler().on_battle_enter(eng,duola)
        self.assertEqual(duola.focus,'集中·全体')

    def test_stat_override_keeps_base_cache(self):
        import engine.data_loader as loader
        with tempfile.TemporaryDirectory() as td:
            base=Path(td)/'base.json'; extra=Path(td)/'extra.json'
            base.write_text(json.dumps({'pets':{'base':{'atk':1}},'by_race_id':{},'alias_to_canonical':{}}))
            extra.write_text(json.dumps({'pets':{'new':{'atk':2}},'by_race_id':{'123':'new'}}))
            with patch.object(loader,'_PET_STATS_CACHE',None),patch.object(loader,'PET_STATS_PATH',base),patch.object(loader,'data_path',return_value=extra):
                db=load_pet_stats()
                self.assertEqual(set(db['pets']),{'base','new'})
                self.assertEqual(db['by_race_id']['123'],'new')

if __name__=='__main__':unittest.main()

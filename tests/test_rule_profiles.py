import unittest
from types import SimpleNamespace
from unittest.mock import patch
from engine.models import Unit
from engine.field import Side
from engine.runner import BattleEngine
from engine.skills.core_pets import DuolaHandler
from engine.profiles import apply_profile,validate_profile

class RuleProfilesTests(unittest.TestCase):
    def make(self,version='bwiki',replay=False,dream=False):
        d=Unit(1,6486,'[灵初]哆啦',0,0,0,from_replay=replay)
        if dream:d.flags.add('幻梦成真')
        t=Unit(2,9000,'target',1,0,0,hp=1e10,hp_max=1e10)
        e=BattleEngine([d],[t],duola_rules=version)
        e._phase_battle_enter()
        return d,t,e

    def test_bwiki_has_reduction_without_legacy_shield(self):
        d,t,e=self.make()
        self.assertEqual(d.get_total_dmg_red(),0.3)
        DuolaHandler().on_after_cast(e,d,True,[])
        self.assertEqual(d.shield_att,0)
        self.assertEqual(d.hp_max,1000000)

    def test_june_2026_rework_hp_shield_and_fixed_debuff(self):
        d,t,e=self.make('june_2026')
        self.assertEqual(d.hp_max,1300000)
        self.assertEqual(d.get_total_dmg_red(),0)
        h=DuolaHandler()
        for _ in range(4):h.on_after_cast(e,d,True,[])
        self.assertEqual(d.skill_budgets['duola_shield'],3)
        self.assertEqual(d.shield_att,1500000)
        debuffs=[s for s in t.statuses if s.name=='伤害降低']
        self.assertEqual(len(debuffs),1)
        self.assertAlmostEqual(debuffs[0].value,0.30)
        self.assertEqual(t.resist_point,264)

    def test_legacy_hp_shield_and_no_free_reduction(self):
        d,t,e=self.make('local_legacy')
        self.assertEqual(d.hp_max,1300000)
        self.assertEqual(d.get_total_dmg_red(),0)
        h=DuolaHandler()
        for _ in range(4):h.on_after_cast(e,d,True,[])
        self.assertEqual(d.skill_budgets['duola_shield'],3)
        self.assertEqual(d.shield_att,1500000)
        h.on_battle_enter(e,d)
        self.assertEqual(d.hp_max,1300000)

    def test_replay_hp_not_reapplied_and_dream_is_temporary(self):
        d,t,e=self.make('local_legacy',True,True)
        self.assertEqual(d.hp_max,1000000)
        self.assertEqual(d.get_total_dmg_red(),0.45)
        for _ in range(4):e._tick_statuses_on_full_turn_end(1)
        self.assertEqual(d.get_total_dmg_red(),0)

    def test_qiguan_levels_and_no_initial_double_add(self):
        for level,expected in [(0,100),(6,100),(7,110),(8,120)]:
            u=Unit(1,9999,'[灵初]单位',0,0,0,qiguan_level=level,vigour=130)
            e=BattleEngine([u],[Unit(2,9998,'target',1,0,0)])
            e._phase_big_round_start(1)
            self.assertEqual(u.vigour,130)
            u.vigour=0;e._phase_big_round_start(2)
            self.assertEqual(u.vigour,expected)

    def test_profile_rejects_invalid_or_wrong_roster(self):
        b=SimpleNamespace(team0_units=[Unit(1,9999,'x',0,0,0)],team1_units=[])
        for p in [ {'label':'x','duola_rules':'typo'},
                   {'label':'x','equipment':{'0:1':{'qiguan_level':9}}},
                   {'label':'x','equipment':{'0:2':{'qiguan_level':8}}},
                   {'label':'x','resist_overrides':{'bad':263}},
                   {'label':'x','resist_overrides':{'0:1':-1}},
                   {'label':'x','resist_overrides':{'0:2':263}},
                   {'label':'x','target_rule':'unsupported'} ]:
            with self.assertRaises(ValueError):apply_profile(b,p)
        self.assertEqual(b.team0_units[0].qiguan_level,0)
        apply_profile(b,{'label':'明确假设','equipment':{'0:1':{'qiguan_level':8}}})
        self.assertEqual(b.team0_units[0].qiguan_level,8)

    def test_resist_override_changes_current_and_next_round_baseline(self):
        u=Unit(1,9999,'x',0,0,0,resist_point=264,resist_base=264)
        b=SimpleNamespace(team0_units=[u],team1_units=[])
        apply_profile(b,{'label':'回放观测条件','resist_overrides':{'0:1':263}})
        self.assertEqual(u.resist_point,263)
        self.assertEqual(u.resist_base,263)
        BattleEngine([u],[])._phase_big_round_start(2)
        self.assertEqual(u.resist_point,263)

    def test_dead_actor_is_removed_from_pending_turn_order(self):
        team0=[Unit(uid,9000,'a',0,x,0,hp=100,hp_max=100,speed=10) for x,uid in enumerate((10,11,12))]
        team1=[Unit(uid,9001,'b',1,x,0,hp=100,hp_max=100,speed=10) for x,uid in enumerate((20,21,22))]
        engine=BattleEngine(team0,team1,max_big_rounds=1)
        seen=[]
        def take_turn(team_id, actor, **kwargs):
            seen.append((team_id,actor.uid))
            if actor.uid==10:
                team1[1].hp=0
        with patch.object(engine,'_run_full_turn',side_effect=take_turn):
            engine.run()
        self.assertEqual(seen,[(0,10),(1,20),(0,11),(1,22),(0,12)])

    def test_mirror_column_rule_prefers_mirror_then_front_fallback(self):
        attacker=Unit(1,9000,'attacker',0,2,0)
        front=Unit(2,9001,'front',1,0,0)
        mirror=Unit(3,9002,'mirror',1,2,0)
        side=Side(1,'enemy',[front,mirror],target_rule='mirror_column')
        self.assertEqual(side.default_primary_target(attacker),mirror)
        mirror.hp=0
        self.assertEqual(side.default_primary_target(attacker),front)

    def test_mirror_column_rule_is_opt_in(self):
        attacker=Unit(1,9000,'attacker',0,2,0)
        front=Unit(2,9001,'front',1,0,0)
        mirror=Unit(3,9002,'mirror',1,2,0)
        side=Side(1,'enemy',[front,mirror])
        self.assertEqual(side.default_primary_target(attacker),front)

if __name__=='__main__':unittest.main()

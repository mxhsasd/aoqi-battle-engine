import unittest
from pathlib import Path
from engine.data_loader import load_battle_from_replay
from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.core_pets import LuyinBreakHandler, LittleLuyinHandler
from engine.skills.registry import get_handler_for_unit

FIXTURE = Path(__file__).parent / 'fixtures' / 'trial_luyin_3v3.json'

class LuyinRegressionTests(unittest.TestCase):
    def test_all_three_replays_preserve_small_luyin_entry_hp(self):
        for index in range(3):
            with self.subTest(index=index):
                b=load_battle_from_replay(str(FIXTURE),index)
                u=next(u for u in b.team0_units if u.race_id==7573)
                eng=BattleEngine(b.team0_units,b.team1_units)
                eng._phase_battle_enter()
                self.assertEqual((u.hp,u.hp_max),(10640896,10640896))
                self.assertEqual(u.focus,'集中·全体')
                # 重复调用不能再次放大生命。
                LittleLuyinHandler().on_battle_enter(eng,u)
                self.assertEqual((u.hp,u.hp_max),(10640896,10640896))

    def test_new_lineup_still_gets_one_entry_hp_bonus(self):
        small=Unit(1,7573,'[灵初]终湮魔誓·路因加德',0,0,0)
        big=Unit(2,7580,'[灵初]断界终湮·路因加德',0,1,0)
        eng=BattleEngine([small,big],[Unit(3,9000,'enemy',1,0,0)])
        eng._phase_battle_enter()
        self.assertEqual((small.hp,small.hp_max),(2000000,2000000))
        LittleLuyinHandler().on_battle_enter(eng,small)
        self.assertEqual((small.hp,small.hp_max),(2000000,2000000))

    def test_real_replay_round_two_transforms_and_attacks_before_queue(self):
        b=load_battle_from_replay(str(FIXTURE))
        big=next(u for u in b.team0_units if u.race_id==7580)
        eng=BattleEngine(b.team0_units,b.team1_units,trace_states=True)
        eng._phase_battle_enter()
        eng._phase_big_round_start(1)
        self.assertEqual(len(eng.log.steps),0)
        big.vigour=130
        eng._phase_big_round_start(2)
        step=eng.log.steps[0]
        self.assertEqual((big.race_id,big.transformed_from),(7581,7580))
        self.assertEqual((step.actor_uid,step.actor_race_id,step.skill_id),(3384,7581,107581))
        self.assertFalse(step.is_super)
        self.assertFalse(step.fbs)
        self.assertEqual(big.vigour,130)
        self.assertFalse(big.has_status('抢占先机'))
        self.assertIn(big,eng.sides[0].action_sequence())
        self.assertIsInstance(get_handler_for_unit(7581),LuyinBreakHandler)

    def test_round_three_repeats_preemptive_but_round_four_does_not(self):
        big=Unit(1,7580,'[灵初]断界终湮·路因加德',0,0,0)
        target=Unit(2,9000,'enemy',1,0,0,hp=1e12,hp_max=1e12,base_hp_max=1e12)
        eng=BattleEngine([big],[target]);eng._phase_battle_enter()
        eng._phase_big_round_start(2);eng._phase_big_round_start(3)
        self.assertEqual([s.skill_id for s in eng.log.steps],[107581,107581])
        eng._phase_big_round_start(4)
        self.assertEqual(len(eng.log.steps),2)

    def test_no_authority_means_no_transformation_or_preemptive(self):
        big=Unit(1,7580,'[灵初]断界终湮·路因加德',0,0,0)
        eng=BattleEngine([big],[Unit(2,9000,'enemy',1,0,0)])
        eng._phase_battle_enter();big.flags.discard('龙尊权能')
        eng._phase_big_round_start(2)
        self.assertEqual(big.race_id,7580)
        self.assertEqual(eng.log.steps,[])

    def test_dead_luyin_does_not_transform_or_attack(self):
        big=Unit(1,7580,'[灵初]断界终湮·路因加德',0,0,0)
        eng=BattleEngine([big],[Unit(2,9000,'enemy',1,0,0)])
        eng._phase_battle_enter();big.hp=0
        eng._phase_big_round_start(2)
        self.assertEqual(big.race_id,7580)
        self.assertEqual(eng.log.steps,[])

class DragonDamageTests(unittest.TestCase):
    def test_dragon_normal_shares_900_across_available_targets(self):
        for count in (1, 2, 3):
            with self.subTest(count=count):
                dragon=Unit(1,7581,'[灵初]寂灭·破坏圣龙',0,0,0,
                            patk=10000,matk=90000,crit_rate=0,pierce_rate=0,
                            vigour=130,flags={'灵初被动'})
                enemies=[Unit(10+i,9000+i,'target'+str(i),1,i,0,
                              hp=1e8,hp_max=1e8,pdef=1000,mdef=8000,
                              dodge_rate=0,block_rate=0,block_point=0) for i in range(count)]
                eng=BattleEngine([dragon],enemies)
                eng._execute_cast(dragon,force_normal=True)
                step=eng.log.steps[0]
                self.assertEqual(len(step.hits),count)
                self.assertEqual(sum(h.mult_pct for h in step.hits),900)
                self.assertEqual(sum(h.to_hp for h in step.hits),81000)
                self.assertEqual(step.attack_type,'physical')
                self.assertEqual(dragon.vigour,130)
                self.assertFalse(step.is_super)

    def test_human_normal_and_both_super_specs(self):
        h=LuyinBreakHandler()
        for rid in (7580,7581):
            u=Unit(1,rid,'路因',0,0,0)
            spec=h.get_skill_spec(None,u,True)
            self.assertEqual((spec.mult_pct,spec.total_share,spec.target_count),(900,True,3))
        u=Unit(1,7580,'路因',0,0,0)
        spec=h.get_skill_spec(None,u,False)
        self.assertEqual((spec.mult_pct,spec.total_share,spec.target_count),(200,False,1))

if __name__=='__main__':unittest.main()

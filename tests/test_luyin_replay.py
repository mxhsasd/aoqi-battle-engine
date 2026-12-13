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

class MiyaAndLuyinReviveTests(unittest.TestCase):
    def test_miya_resonance_revives_dead_lowest_hp_ally(self):
        miya = Unit(1, 7648, "[灵初]造化凝时·弥娅", 0, 2, 2, attr="28", hp=1_000_000, hp_max=1_000_000, base_hp_max=1_000_000)
        dead_ally = Unit(2, 7580, "[灵初]断界终湮·路因加德", 0, 1, 0, attr="27", hp=0, hp_max=4_000_000, base_hp_max=4_000_000)
        ally_fire = Unit(3, 9001, "火", 0, 0, 0, attr="22", hp=2_000_000, hp_max=2_000_000, base_hp_max=2_000_000)
        ally_light = Unit(4, 9002, "光", 0, 0, 1, attr="23", hp=2_000_000, hp_max=2_000_000, base_hp_max=2_000_000)
        enemy = Unit(5, 9003, "敌", 1, 0, 0, hp=1_000_000, hp_max=1_000_000, base_hp_max=1_000_000)
        eng = BattleEngine([miya, dead_ally, ally_fire, ally_light], [enemy])
        MiyaHandler = get_handler_for_unit(7648).__class__
        MiyaHandler().on_resonance(eng, miya)
        self.assertTrue(dead_ally.alive)
        self.assertEqual(dead_ally.hp, 2_000_000)
        self.assertIn("miya_resonated", miya.flags)

    def test_miya_pre_and_post_resonance_spec_targets_and_combo(self):
        miya = Unit(1, 7648, "[灵初]造化凝时·弥娅", 0, 0, 0, attr="28", patk=100_000, matk=100_000, vigour=130, flags={"灵初被动"})
        e1 = Unit(2, 9001, "敌前", 1, 0, 0, hp=100_000_000, hp_max=100_000_000, block_rate=0, dodge_rate=0, crit_rate=0)
        e2 = Unit(3, 9002, "敌后", 1, 2, 0, hp=100_000_000, hp_max=100_000_000, block_rate=0, dodge_rate=0, crit_rate=0)
        e3 = Unit(4, 9003, "敌中", 1, 1, 0, hp=100_000_000, hp_max=100_000_000, block_rate=0, dodge_rate=0, crit_rate=0)
        eng = BattleEngine([miya], [e1, e2, e3])
        h = get_handler_for_unit(7648)
        self.assertEqual(h.get_skill_spec(eng, miya, False).mult_pct, 100.0)
        self.assertEqual(h.get_skill_spec(eng, miya, True).mult_pct, 100.0)

        h.on_resonance(eng, miya)
        spec = h.get_skill_spec(eng, miya, True)
        self.assertEqual((spec.mult_pct, spec.total_share, spec.target_mode, spec.target_count), (400.0, True, "row", 2))
        tgts = h.select_targets(eng, miya, True, spec, eng.sides[1])
        self.assertEqual([u.uid for u in tgts], [2, 4])

        eng._execute_cast(miya)
        self.assertEqual(len(eng.log.steps), 1)
        self.assertEqual(len(eng._extra_hit_queue), 1)

    def test_luyin_round_two_revives_dead_small_luyin_and_sets_focus(self):
        big = Unit(1, 7580, "[灵初]断界终湮·路因加德", 0, 1, 0, hp=1_000_000, hp_max=1_000_000, base_hp_max=1_000_000)
        small = Unit(2, 7573, "[灵初]终湮魔誓·路因加德", 0, 2, 1, hp=0, hp_max=4_000_000, base_hp_max=4_000_000)
        enemy = Unit(3, 9000, "enemy", 1, 0, 0, hp=1e12, hp_max=1e12, base_hp_max=1e12)
        eng = BattleEngine([big, small], [enemy])
        eng._phase_battle_enter()
        small.hp = 0
        small.focus = None
        eng._phase_big_round_start(2)
        self.assertTrue(small.alive)
        self.assertEqual(small.hp, 4_000_000)
        self.assertEqual(small.focus, "集中·全体")


if __name__=='__main__':unittest.main()

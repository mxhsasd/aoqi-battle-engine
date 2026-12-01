import unittest
from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.core_pets import DuolaHandler

class DuolaDebuffTests(unittest.TestCase):
    def test_one_cast_counts_once_and_expires_without_residue(self):
        d=Unit(1,6486,'哆啦',0,0,0)
        t=Unit(2,9001,'目标',1,0,0,atk_cut=0.1)
        e=BattleEngine([d],[t])
        DuolaHandler().on_after_cast(e,d,True,[])
        self.assertAlmostEqual(t.get_total_atk_cut(),0.4)
        self.assertAlmostEqual(t.atk_cut,0.1)
        for _ in range(6):e._tick_statuses_on_full_turn_end(1)
        self.assertFalse(t.has_status('伤害降低'))
        self.assertAlmostEqual(t.get_total_atk_cut(),0.1)

    def test_normal_attack_does_not_apply_super_debuff(self):
        d=Unit(1,6486,'哆啦',0,0,0)
        t=Unit(2,9001,'目标',1,0,0)
        DuolaHandler().on_after_cast(BattleEngine([d],[t]),d,False,[])
        self.assertEqual(t.get_total_atk_cut(),0)

    def test_repeated_super_refreshes_same_source_without_stacking(self):
        d=Unit(1,6486,'哆啦',0,0,0)
        t=Unit(2,9001,'目标',1,0,0)
        e=BattleEngine([d],[t])
        h=DuolaHandler()
        h.on_after_cast(e,d,True,[])
        for _ in range(2):e._tick_statuses_on_full_turn_end(1)
        self.assertEqual(t.statuses[0].remaining_turns,4)
        h.on_after_cast(e,d,True,[])
        debuffs=[s for s in t.statuses if s.name=='伤害降低']
        self.assertEqual(len(debuffs),1)
        self.assertEqual(debuffs[0].remaining_turns,6)
        self.assertAlmostEqual(t.get_total_atk_cut(),0.3)

if __name__=='__main__':unittest.main()

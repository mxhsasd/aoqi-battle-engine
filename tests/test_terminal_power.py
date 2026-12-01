import unittest
from engine.models import Unit,StatusInstance,DamageKind
from engine.field import Side
from engine.damage import strike
from engine.runner import BattleEngine
from engine.skills.core_pets import LuyinBreakHandler

class TerminalPowerTests(unittest.TestCase):
    def test_attack_bypasses_protection_without_consuming_resources(self):
        a=Unit(1,7580,'路因',0,0,0,atk=100000,flags={'终湮灵力'})
        t=Unit(2,9999,'target',1,0,0,dodge_rate=100,block_rate=100,block_point=1000,immunity=2,no_damage=3)
        t.add_status(StatusInstance('战略闪避'))
        side=Side(1,'target',[t],dodge_spirit=900)
        hit=strike(a,t,200,force_crit=False,defending_side=side)
        self.assertGreater(hit.to_hp,0)
        self.assertFalse(hit.dodged or hit.immune or hit.is_block)
        self.assertEqual((t.immunity,t.no_damage,t.block_point,side.dodge_spirit),(2,3,1000,900))
        self.assertTrue(t.has_status('战略闪避'))

    def test_without_power_protection_still_triggers(self):
        a=Unit(1,9000,'att',0,0,0)
        t=Unit(2,9001,'target',1,0,0,immunity=2)
        h=strike(a,t,200,force_dodge=False)
        self.assertTrue(h.immune)
        self.assertEqual(t.immunity,1)

    def test_power_does_not_remove_shield(self):
        a=Unit(1,7580,'路因',0,0,0,flags={'终湮灵力'})
        t=Unit(2,9001,'target',1,0,0,shield_att=1e9)
        h=strike(a,t,200,force_crit=False)
        self.assertGreater(h.absorbed_att,0)
        self.assertEqual(h.to_hp,0)

    def test_power_is_conditional_and_does_not_stack_on_reentry(self):
        u=Unit(1,7580,'路因',0,0,0)
        e=BattleEngine([u],[Unit(2,9000,'target',1,0,0)])
        handler=LuyinBreakHandler()
        handler.on_battle_enter(e,u)
        self.assertEqual(u.full_boost,0)
        self.assertNotIn('终湮灵力',u.flags)
        u.flags.add('龙尊权能')
        handler.on_battle_enter(e,u);handler.on_battle_enter(e,u)
        self.assertEqual(u.full_boost,3000)
        self.assertIn('终湮灵力',u.flags)

    def test_dot_does_not_inherit_attack_protection_bypass(self):
        a=Unit(1,7580,'路因',0,0,0,flags={'终湮灵力'})
        t=Unit(2,9001,'target',1,0,0,immunity=1)
        h=strike(a,t,200,kind=DamageKind.DOT)
        self.assertTrue(h.immune)

if __name__=='__main__':unittest.main()

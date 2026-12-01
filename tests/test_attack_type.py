import unittest
from engine.models import Unit
from engine.damage import strike
from engine.skills.registry import resolve_attack_type,SkillSpec,SkillHandler
from engine.runner import BattleEngine
from unittest.mock import patch

class AttackTypeTests(unittest.TestCase):
    def test_magical_skill_uses_lower_magic_attack_and_magic_defense(self):
        a=Unit(1,9000,'a',0,0,0,patk=10000,matk=2000)
        t=Unit(2,9001,'t',1,0,0,pdef=1500,mdef=500)
        h=strike(a,t,100,attack_type='magical',force_crit=False,force_dodge=False,force_block=False)
        self.assertEqual(h.to_hp,1500)
        h=strike(a,t,100,attack_type='physical',force_crit=False,force_dodge=False,force_block=False)
        self.assertEqual(h.to_hp,8500)

    def test_explicit_zero_defense_not_replaced_with_aggregate(self):
        a=Unit(1,9000,'a',0,0,0,patk=100,matk=200)
        t=Unit(2,9001,'t',1,0,0,pdef=500,mdef=0,def_val=500)
        self.assertEqual(a.effective_atk_and_def(t,'magical'),(200,0))

    def test_skin_metadata_and_unknown_transformation(self):
        u=Unit(1,7680,'绅士密令·王者',0,0,0)
        self.assertEqual(resolve_attack_type(u,True),'magical')
        u=Unit(2,7581,'[灵初]寂灭·破坏圣龙',0,0,0,transformed_from=7580)
        self.assertIsNone(resolve_attack_type(u,False))

    def test_runner_passes_explicit_skill_type_to_damage(self):
        class MagicHandler(SkillHandler):
            def get_skill_spec(self,*args):return SkillSpec(mult_pct=100,attack_type='magical')
        a=Unit(1,9000,'a',0,0,0,patk=10000,matk=2000,crit_rate=0,vigour=50)
        t=Unit(2,9001,'t',1,0,0,pdef=1500,mdef=500,dodge_rate=0)
        e=BattleEngine([a],[t])
        with patch('engine.runner.get_handler_for_unit',return_value=MagicHandler()):e._execute_cast(a)
        self.assertEqual(e.log.steps[0].hits[0].to_hp,1500)
        self.assertEqual(e.log.steps[0].attack_type,'magical')

if __name__=='__main__':unittest.main()

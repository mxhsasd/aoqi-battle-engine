import math
import random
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

    def test_single_type_transform_keeps_explicit_attack_type_for_zero_defense(self):
        # 星绛的“祸”把目标变成没有独立技能元数据的小天。面板
        # patk/matk 34222/0 明示了物攻；不能因技能表查不到就走聚合防御。
        from engine.data_loader import lookup_pet_stats
        stats = lookup_pet_stats(713, '小天')
        self.assertIsNotNone(stats)
        xiaotian = Unit(1, 713, '小天', 0, 0, 0)
        for name in ('atk','patk','matk','def_val','pdef','mdef'):
            setattr(xiaotian, name, float(stats[name]))
        self.assertEqual(resolve_attack_type(xiaotian, False), 'physical')
        self.assertEqual(resolve_attack_type(xiaotian, True), 'physical')
        # 零超防目标仍可能带有非零魔防和聚合防御；物理攻击必须选择零物防，
        # 而不是 None 分支选到 def_val/mdef。固定随机标记，只核伤害公式。
        zero_pdef = Unit(2, 166645, '零超防陪练', 1, 0, 0,
                         pdef=0.0, mdef=5000.0, def_val=5000.0)
        common = dict(attack_type=resolve_attack_type(xiaotian, False),
                      rng=random.Random(1), vigour_used=50)
        plain = strike(xiaotian, zero_pdef, 100.0,
                       force_crit=False, force_block=False, force_dodge=False, **common)
        expected = math.floor(xiaotian.patk)
        self.assertEqual(plain.to_hp, expected)
        self.assertEqual(xiaotian.effective_atk_and_def(zero_pdef, 'physical'),
                         (xiaotian.patk, 0.0))
        # 双攻齐全但技能表未知的形态、以及双攻均缺失的形态都不能猜。
        u = Unit(3, 9002, '未知变身', 0, 0, 0, patk=100, matk=100)
        self.assertIsNone(resolve_attack_type(u, False))
        u = Unit(4, 9003, '未知无面板', 0, 0, 0)
        self.assertIsNone(resolve_attack_type(u, False))

    def test_xingjiang_transformed_cast_uses_zero_physical_defense(self):
        xj = Unit(1, 6274, '璨境星冕·星绛', 0, 0, 0, fight_power=1000,
                  skill_ids={'normal': 106274, 'super': 206274},
                  pdef=0.0, mdef=5000.0, def_val=5000.0,
                  dodge_rate=0.0, block_rate=0.0, anti_crit_rate=0.0)
        foe = Unit(2, 166645, '零超防陪练', 1, 0, 0, atk=1.0, patk=1.0,
                   matk=0.0, pdef=0.0, mdef=5000.0, def_val=5000.0,
                   speed=1.0, dodge_rate=0.0, block_rate=0.0,
                   crit_rate=0.0, anti_crit_rate=0.0)
        e = BattleEngine([xj], [foe])
        e._phase_battle_enter()
        self.assertEqual((foe.race_id, foe.name), (713, '小天'))
        xj.no_damage = 0             # 跨过星绛入场的一次免伤，只核此后的普通攻击
        xj.dodge_rate = 0.0
        foe.crit_rate = 0.0
        foe.vigour = 50
        e._execute_cast(foe)
        result = e.log.steps[-1]
        self.assertEqual(result.attack_type, 'physical')
        self.assertEqual(result.hits[0].raw, math.floor(foe.patk))
        self.assertEqual(result.hits[0].to_hp, math.floor(foe.patk))

if __name__=='__main__':unittest.main()

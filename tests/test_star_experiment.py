import unittest,random,copy
from engine.models import Unit,DamageKind
from engine.damage import strike,apply_splash_damage
from engine.profiles import validate_profile
class StarExperimentTests(unittest.TestCase):
    def pair(self,mode='off',shield=0):
        return (Unit(1,9000,'a',0,0,0,atk=1000,crit_rate=0,pierce_rate=0),
                Unit(2,9001,'b',1,0,0,shield_att=shield,dodge_rate=0,star_guard_mode=mode,star_guard_rate=.18 if mode!='off' else 0))
    def hit(self,a,b,**kw):
        return strike(a,b,100,force_crit=False,force_block=True,force_dodge=False,**kw)
    def test_body_boost_does_not_multiply_pierce(self):
        a,b=self.pair();a.star_shilu_boost=.12;a.pierce_rate=.1
        self.assertEqual(self.hit(a,b).to_hp,11560)
    def test_modes_distinguish_shield_order(self):
        expected={'off':(1000,0),'hp_only':(1000,0),'pre_shield':(820,0),'settled_before_shield':(410,0)}
        for mode,values in expected.items():
            a,b=self.pair(mode,2000);h=self.hit(a,b)
            self.assertAlmostEqual(h.absorbed_att,values[0])
            self.assertAlmostEqual(h.to_hp,values[1])
    def test_guard_without_shield_and_destroy(self):
        for mode in ['hp_only','pre_shield','settled_before_shield']:
            a,b=self.pair(mode);self.assertEqual(self.hit(a,b).to_hp,410)
            a,b=self.pair(mode);self.assertEqual(strike(a,b,100,kind=DamageKind.FIXED).to_hp,820)
    def test_splash_guard_and_resource_conservation(self):
        a,b=self.pair('settled_before_shield',100)
        h=apply_splash_damage(a,b,1000,1,.5)
        self.assertEqual(h.absorbed_att,100)
        self.assertEqual(h.to_hp,4000)
        self.assertEqual(b.shield_att,0)
    def test_fixed_boost_does_not_consume_random_draw(self):
        a,b=self.pair('settled_before_shield');a.star_shilu_boost=.12
        rng=random.Random(42);before=rng.getstate();self.hit(a,b,rng=rng)
        self.assertEqual(rng.getstate(),before)
    def test_profile_rejects_unproven_or_invalid_input(self):
        base={'label':'test','stats_source':'swf_trial_set3','star_experiment':{'shilu_fixed':.12,'guard_mode':'settled_before_shield'}}
        validate_profile(base)
        for value in [float('nan'),.31,True]:
            p=copy.deepcopy(base);p['star_experiment']['shilu_fixed']=value
            with self.assertRaises(ValueError):validate_profile(p)
        p=copy.deepcopy(base);del p['stats_source']
        with self.assertRaises(ValueError):validate_profile(p)
if __name__=='__main__':unittest.main()


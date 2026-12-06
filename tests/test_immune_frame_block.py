"""R4-min: 免伤帧补格挡判定（改动A）单元测试。

覆盖：
 1. 免伤命中（no_damage>0）在格挡之力充足时仍登记 is_block=True（官方战报 isbl=True）。
 2. 免伤命中在池空时按 block_rate 原值概率格挡。
 3. 免伤命中 force_block=None 时不覆盖官方判定（走正常判定）。
 4. 免伤命中 force_block=True 时强制格挡。
 5. 免伤命中攻击者带「无视格挡」时不格挡。
"""
import random
import sys
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine.damage import strike  # noqa: E402
from engine.models import StatusInstance, Unit  # noqa: E402


def make_unit(uid, name="U", team=0, **kw):
    base = dict(uid=uid, race_id=kw.pop("race_id", 9000 + uid), name=name,
                team_id=team, x=0, y=0,
                base_hp_max=kw.pop("base_hp_max", 1_000_000.0),
                hp_max=kw.pop("hp_max", 1_000_000.0),
                hp=kw.pop("hp", 1_000_000.0),
                atk=kw.pop("atk", 100_000.0))
    base.update(kw)
    return Unit(**base)


class ImmuneFrameBlockTests(unittest.TestCase):
    def test_immune_hit_registers_block_when_pool_available(self):
        # 免伤命中：no_damage>0，格挡之力充足 -> 仍应登记 is_block=True
        att = make_unit(1, "攻", atk=100_000)
        tgt = make_unit(2, "防", team=1, no_damage=1, block_point=1000.0, block_rate=0.0)
        r = strike(att, tgt, 200.0, force_dodge=False, rng=random.Random(1))
        self.assertTrue(r.immune)
        self.assertTrue(r.is_block)
        self.assertEqual(tgt.no_damage, 0)
        self.assertEqual(tgt.block_point, 800.0)  # 消耗 min(200,300)=200
        self.assertIn("格挡(免伤帧)", r.log)

    def test_immune_hit_pool_empty_uses_block_rate(self):
        # 池空，block_rate 原值概率格挡：block_rate>=1 必然格挡
        att = make_unit(1, "攻", atk=100_000)
        tgt = make_unit(2, "防", team=1, no_damage=1, block_point=0.0, block_rate=1.9)
        r = strike(att, tgt, 200.0, force_dodge=False, rng=random.Random(1))
        self.assertTrue(r.immune)
        self.assertTrue(r.is_block)
        self.assertEqual(tgt.no_damage, 0)

    def test_immune_hit_pool_empty_low_rate_no_block(self):
        # 池空，block_rate 原值 < 阈值 -> 不格挡
        att = make_unit(1, "攻", atk=100_000)
        tgt = make_unit(2, "防", team=1, no_damage=1, block_point=0.0, block_rate=0.0)
        r = strike(att, tgt, 200.0, force_dodge=False, rng=random.Random(1))
        self.assertTrue(r.immune)
        self.assertFalse(r.is_block)

    def test_immune_hit_force_block_none_uses_normal_judgment(self):
        # force_block=None -> 不覆盖，走正常判定（池充足则格挡）
        att = make_unit(1, "攻", atk=100_000)
        tgt = make_unit(2, "防", team=1, no_damage=1, block_point=1000.0, block_rate=0.0)
        r = strike(att, tgt, 200.0, force_dodge=False, force_block=None, rng=random.Random(1))
        self.assertTrue(r.immune)
        self.assertTrue(r.is_block)

    def test_immune_hit_force_block_true(self):
        # force_block=True -> 强制格挡
        att = make_unit(1, "攻", atk=100_000)
        tgt = make_unit(2, "防", team=1, no_damage=1, block_point=0.0, block_rate=0.0)
        r = strike(att, tgt, 200.0, force_dodge=False, force_block=True, rng=random.Random(1))
        self.assertTrue(r.immune)
        self.assertTrue(r.is_block)

    def test_immune_hit_ignores_block_when_attacker_pierces(self):
        # 攻击者带「无视格挡」-> 免伤帧不格挡
        att = make_unit(1, "攻", atk=100_000)
        att.statuses.append(StatusInstance("无视格挡"))
        tgt = make_unit(2, "防", team=1, no_damage=1, block_point=1000.0, block_rate=0.0)
        r = strike(att, tgt, 200.0, force_dodge=False, rng=random.Random(1))
        self.assertTrue(r.immune)
        self.assertFalse(r.is_block)
        self.assertEqual(tgt.block_point, 1000.0)


if __name__ == "__main__":
    unittest.main()

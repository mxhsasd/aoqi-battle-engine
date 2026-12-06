"""格挡判定回归：池优先不概率兜底 + 超杀消耗封顶 300/次。

对应 fix(block)：engine/damage.py ③ 格挡判定块
  - 池尚存时只按池扣减判定，pool 空(default)后不提前走概率兜底
  - 「完全没有池」的单位才会退回 block_rate - pierce_rate 概率
  - 超杀 mult_pct>=300 的消耗封顶 300（不再线性扣 400）
"""
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine.damage import DamageKind, strike  # noqa: E402
from engine.models import Unit  # noqa: E402


def make_unit(uid, name="U", team=0, x=0, y=0, **kw):
    base = dict(
        uid=uid,
        race_id=kw.pop("race_id", 9000 + uid),
        name=name,
        team_id=team,
        x=x,
        y=y,
        base_hp_max=kw.pop("base_hp_max", 1_000_000.0),
        hp_max=kw.pop("hp_max", 1_000_000.0),
        hp=kw.pop("hp", 1_000_000.0),
        atk=kw.pop("atk", 100_000.0),
    )
    base.update(kw)
    return Unit(**base)


class TestBlockPoolConsumption(unittest.TestCase):
    def _att(self):
        return make_unit(1, "攻", team=0, atk=100_000.0)

    def test_super_cost_is_capped_at_300_not_linear(self):
        """超杀 mult=400 的池消耗应为 300，而非线性的 400。"""
        att = self._att()
        tgt = make_unit(2, "防", team=1, block_rate=1.58, block_point=948.0)
        strike(att, tgt, 400.0, kind=DamageKind.ATTACK, force_crit=False, force_block=True)
        self.assertEqual(tgt.block_point, 648.0, "超杀 400% 应只扣封顶 300")

    def test_normal_cost_still_linear(self):
        """普通倍率 (<300) 仍按倍率扣，不封顶。"""
        att = self._att()
        tgt = make_unit(3, "防", team=1, block_rate=1.58, block_point=948.0)
        strike(att, tgt, 200.0, kind=DamageKind.ATTACK, force_crit=False, force_block=True)
        self.assertEqual(tgt.block_point, 748.0)

    def test_cap_applies_exactly_at_300_threshold(self):
        """mult=300 界限内封顶不生效（min(300,300)=300），>=300 恒为 300。"""
        att = self._att()
        tgt = make_unit(4, "防", team=1, block_rate=1.58, block_point=948.0)
        strike(att, tgt, 300.0, kind=DamageKind.ATTACK, force_crit=False, force_block=True)
        self.assertEqual(tgt.block_point, 648.0)

    def test_pool_present_blocks_without_probability_fallback(self):
        """池尚存时应直接格挡，不走概率（pierce 把概率压到 0 也必须照挡）。"""
        att = self._att()
        att.pierce_rate = 5.0  # block_rate - pierce < 0 → 概率兜底必为 False
        tgt = make_unit(5, "防", team=1, block_rate=0.38, block_point=228.0)
        r = strike(att, tgt, 100.0, kind=DamageKind.ATTACK, force_crit=False,
                   rng=random.Random(7))
        self.assertTrue(r.is_block, "池尚存时格挡由池决定，与概率无关")
        self.assertEqual(tgt.block_point, 128.0)

    def test_pool_exhausted_still_uses_probability(self):
        """池尚存时不概率兜底；池被扣空(block_point<=0)后退回概率。

        任务书改动1 的语义即「池空后才允许概率」——所以池 0 且有 block_rate 时
        概率路径仍然有效，这里锁死该行为防止被反向改坏。
        """
        att = self._att()
        att.pierce_rate = 0.0
        tgt = make_unit(6, "防", team=1, block_rate=1.90, block_point=0.0)
        blocked = sum(
            1 for s in range(30)
            if strike(att, tgt, 200.0, kind=DamageKind.ATTACK, force_crit=False,
                      rng=random.Random(s)).is_block
        )
        self.assertGreater(blocked, 0, "池空后应退回概率格挡")
        self.assertEqual(tgt.block_point, 0.0, "概率格挡不扣池")

    def test_pool_never_existed_still_uses_probability(self):
        """完全没有 [格挡之力] 池的单位仍按 block_rate - pierce_rate 概率格挡。"""
        att = self._att()
        att.pierce_rate = 0.0
        tgt = make_unit(7, "防", team=1, block_rate=1.0, block_point=0.0)
        blocked = sum(
            1 for s in range(40)
            if strike(att, tgt, 100.0, kind=DamageKind.ATTACK, force_crit=False,
                      rng=random.Random(s)).is_block
        )
        self.assertGreater(blocked, 0, "无池单位必须保留概率格挡路径")

    def test_pool_insufficient_to_cover_cost_blocks_nothing(self):
        """池余量不足以覆盖单次消耗时不格挡（池优先，不部分扣）。"""
        att = self._att()
        tgt = make_unit(8, "防", team=1, block_rate=1.58, block_point=150.0)
        r = strike(att, tgt, 200.0, kind=DamageKind.ATTACK, force_crit=False)
        self.assertFalse(r.is_block)
        self.assertEqual(tgt.block_point, 150.0, "未格挡不得扣池")


if __name__ == "__main__":
    unittest.main()
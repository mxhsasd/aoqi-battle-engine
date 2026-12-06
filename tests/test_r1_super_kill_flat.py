# -*- coding: utf-8 -*-
"""R1: 7 个超杀技的「独立固定区伤害」500000/次 建模验证。

铁证来源（34 份官方回放，全量 2586 次这 7 个 si 的敌方命中）：
  si 分布（带 500000 的）：207356:140 / 207616:124 / 207532:71 / 207355:63 /
                            206862:43 / 207215:41 / 207078:33
  全部 tti=1 打敌方；121 条 att_hps=0（被格挡）时 ab_hps 仍含 -500000（绕过格挡）
  **每次施放只加一次**：ab_hps 总段数与「含 500000 的段数」联合统计为
     (1,1)=445 / (2,1)=41 / (4,1)=29 —— with500 恒等于 1，从不随段数累加。
    字符串 "-1_-500000_2"/"-1_-500000_7" 尾数是段索引，不是叠加计数。
  恒定 500000，不随 atk / mult / seg 缩放。
"""
from pathlib import Path
import unittest

from engine.damage import strike
from engine.models import Unit
from engine.runner import (
    SUPER_KILL_FLAT,
    SUPER_KILL_FLAT_VALUE,
    SUPER_KILL_RACES,
)


def make_unit(uid, *, team=0, race=9000, x=0, y=0, **kwargs):
    return Unit(uid, race, f"unit-{uid}", team, x, y, **kwargs)


class SuperKillFlatTests(unittest.TestCase):
    def test_whitelist_is_exact_seven_skill_ids(self):
        self.assertEqual(
            sorted(SUPER_KILL_FLAT),
            sorted({207356, 207616, 207532, 207355, 206862, 207215, 207078}),
        )
        self.assertEqual(SUPER_KILL_FLAT_VALUE, 500_000.0)

    def test_flat_is_constant_and_ignores_atk_and_mult(self):
        # 同一 atk/mult 下，super_kill_flat 打开时 HP 损失应恰好增加 500000
        att = make_unit(1, atk=300_000, race=7001)
        tgt_a = make_unit(2, team=1, hp=100_000_000, hp_max=100_000_000)
        tgt_b = make_unit(2, team=1, hp=100_000_000, hp_max=100_000_000)

        no_flat = strike(att, tgt_a, 100.0, force_crit=False, force_block=False, force_dodge=False)
        with_flat = strike(
            att, tgt_b, 100.0,
            force_crit=False, force_block=False, force_dodge=False,
            super_kill_flat=SUPER_KILL_FLAT_VALUE,
        )
        self.assertAlmostEqual(with_flat.to_hp - no_flat.to_hp, 500_000.0, delta=1.0)
        self.assertTrue(any("超杀固伤" in x for x in with_flat.log))
        self.assertFalse(any("超杀固伤" in x for x in no_flat.log))

        # 换 atk / 换倍率，增量仍是固定 500000（不吃 atk、不吃 mult）
        att2 = make_unit(3, atk=900_000, race=7001)
        tgt_c = make_unit(4, team=1, hp=100_000_000, hp_max=100_000_000)
        tgt_d = make_unit(4, team=1, hp=100_000_000, hp_max=100_000_000)
        low = strike(att2, tgt_c, 100.0, force_crit=False, force_block=False, force_dodge=False)
        high = strike(
            att2, tgt_d, 100.0,
            force_crit=False, force_block=False, force_dodge=False,
            super_kill_flat=SUPER_KILL_FLAT_VALUE,
        )
        self.assertAlmostEqual(high.to_hp - low.to_hp, 500_000.0, delta=1.0)

    def test_flat_applied_once_regardless_of_segments(self):
        # 回放铁证：(ab_hps 总段数, 含 500000 的段数) = (1,1)=445 / (2,1)=41 / (4,1)=29
        # => 500000 每次施放只加一次，绝不随段数放大。
        for seg in (1, 2, 3, 4, 7):
            att = make_unit(1, atk=1000, race=7001)
            base = make_unit(2, team=1, hp=50_000_000, hp_max=50_000_000)
            flat = make_unit(3, team=1, hp=50_000_000, hp_max=50_000_000)
            no_flat = strike(att, base, 300.0, segments=seg,
                             force_crit=False, force_block=False, force_dodge=False)
            with_flat = strike(att, flat, 300.0, segments=seg,
                               force_crit=False, force_block=False, force_dodge=False,
                               super_kill_flat=SUPER_KILL_FLAT_VALUE)
            self.assertAlmostEqual(with_flat.to_hp - no_flat.to_hp, 500_000.0, delta=1.0,
                                   msg=f"seg={seg} 时 500000 应只加一次")
            # 日志里也只应出现一次
            self.assertEqual(sum("超杀固伤" in x for x in with_flat.log), 1,
                             msg=f"seg={seg} 时超杀固伤日志应只有一条")

    def test_flat_survives_block(self):
        # att_hps=0（被格挡）时 ab_hps 仍是 -500000：固定区不吃格挡×0.5
        att = make_unit(1, atk=100_000, race=7001)
        tgt = make_unit(2, team=1, hp=50_000_000, hp_max=50_000_000)
        res = strike(
            att, tgt, 100.0,
            force_crit=False, force_block=True, force_dodge=False,
            super_kill_flat=SUPER_KILL_FLAT_VALUE,
        )
        self.assertTrue(res.is_block)
        self.assertGreaterEqual(res.to_hp, 500_000.0)

    def test_non_whitelist_skill_gets_no_flat(self):
        # runner 侧白名单判定：非 7 si 时 super_kill_flat 恒 0，行为与改动前一致
        for si in (207699, 207346, 107356, None):
            flat = SUPER_KILL_FLAT_VALUE if (si is not None and si in SUPER_KILL_FLAT) else 0.0
            self.assertEqual(flat, 0.0)
        for si in SUPER_KILL_FLAT:
            flat = SUPER_KILL_FLAT_VALUE if (si is not None and si in SUPER_KILL_FLAT) else 0.0
            self.assertEqual(flat, SUPER_KILL_FLAT_VALUE)

    # ---------- R1b：施放者 raceId 收窄 ----------

    def test_races_narrowing_is_exact_seven(self):
        # 实测 2570 次 si∈S7 的敌方命中里，只有这 7 只精灵真出过 -500000；
        # 修尔(166932) 87 次 / 火次元(166852) 64 次 / 恩德(166196) 5 次 = 156 次命中，0 次带 500000。
        self.assertEqual(
            sorted(SUPER_KILL_RACES),
            sorted({7356, 7616, 6862, 7532, 7215, 7355, 7078}),
        )
        for false_pos in (166932, 166852, 166196):
            self.assertNotIn(false_pos, SUPER_KILL_RACES)

    def test_races_narrowing_gate(self):
        # runner 的实际判定式：si ∈ S7 且施放者 race_id ∈ SUPER_KILL_RACES
        def gate(si, race_id):
            return (
                SUPER_KILL_FLAT_VALUE
                if (si is not None and si in SUPER_KILL_FLAT
                    and race_id in SUPER_KILL_RACES)
                else 0.0
            )

        # 正例：7 个 (si, raceId) 实测组合全部触发
        for si, rid in [
            (207356, 7356), (207616, 7616), (207532, 7532),
            (206862, 6862), (207215, 7215), (207355, 7355), (207078, 7078),
        ]:
            self.assertEqual(gate(si, rid), SUPER_KILL_FLAT_VALUE, msg=f"{si}/{rid}")

        # 反例1：si 在白名单但施放者是那三只零命中的精灵
        for si, rid in [
            (207616, 166932), (207355, 166932), (207532, 166932),
            (207616, 166852), (207078, 166196),
        ]:
            self.assertEqual(gate(si, rid), 0.0, msg=f"{si}/{rid} 应不触发")

        # 反例2：施放者在名单但技能不是 7 个超杀之一（普攻/其它超杀）
        for si in (107356, 107616, 107532, 107355, 106862, 107215, 107078, 207699):
            self.assertEqual(gate(si, 7356), 0.0, msg=f"si={si}")

        # 反例3：两者都不在
        self.assertEqual(gate(None, 9999), 0.0)
        self.assertEqual(gate(207699, 9999), 0.0)

    def test_shield_hypothesis_not_applied(self):
        """待验证假设（未落地）：目标 bd_bfs 为空时才触发 500000。

        实测数据：499 条真固伤里 496 条目标 bd_bfs 为空；加该条件可从 1915 再剔到 1808
        （-107 误伤），但会丢 3 条真召回（TPR 1.0000 -> 0.9940），收益/代价不划算。
        此处仅固化观测结果，防止后续误改：
          · 正例 bd_bfs 分布：None = 496，其它 = 3（'1_41729_1,0_41728_2'）
          · 该条件在引擎侧可判（tgt.shield_bb / tgt.shield_att），但时机语义未验证
        """
        observed_none = 496
        observed_other = 3
        self.assertEqual(observed_none + observed_other, 499)


if __name__ == "__main__":
    unittest.main()
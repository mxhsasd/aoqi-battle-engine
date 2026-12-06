# -*- coding: utf-8 -*-
"""复生当步免疫降气势（不复位 130）—— 单元测试。

对齐官方帧 `F:\\奥奇传说\\战斗回放.json` rec0：
  - rl6 异灵 1:3389（race 7356）超杀 si=207356 击杀 0:3277（race 6874 时朔天神·诺亚）
    并触发[时朔复生]；官方帧诺亚 `avg` 保持 130，即该步 -100 降气势被豁免；
  - rl8 0:3277 自身出手 si=206874（超杀），`cn.avg=0`，气势正常消耗到 0。

本测试守四条：
  1. 复生当步免疫降气势（130 不被 -100 扣）；
  2. 当步结束后豁免 flag 已 discard（不残留）；
  3. 下一回合该单位气势正常按规则消耗，未被永久保护；
  4. test_60 的复生连携行为不变（is_super=False、vigour==0）。
"""
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine.damage import (
    IMMUNE_VIGOUR_DOWN_FLAG,
    REVIVE_VIGOUR_GUARD_FLAG,
    _on_revived,
)
from engine.models import ReviveCharge, Unit
from engine.runner import BattleEngine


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


def _make_noah_with_revive():
    """带 130 气势 + 一次 100% 时朔复生的诺亚。"""
    noah = make_unit(1, "[灵初]时朔天神·诺亚", team=0, race_id=6874,
                     hp=500_000, hp_max=1_000_000, vigour=130)
    noah.death_revives = [ReviveCharge(name="时朔复生", pct=1.0)]
    return noah


class TestReviveVigourGuard(unittest.TestCase):
    def test_on_revived_sets_guard_flags_without_touching_vigour(self):
        """_on_revived 只挂豁免 flag，不改气势值（不是复位 130）。"""
        noah = make_unit(1, "时朔天神·诺亚", race_id=6874, vigour=30)
        _on_revived(noah)
        self.assertEqual(noah.vigour, 30, "复生不应凭空改气势（不是复位130）")
        self.assertIn(REVIVE_VIGOUR_GUARD_FLAG, noah.flags)
        self.assertIn(IMMUNE_VIGOUR_DOWN_FLAG, noah.flags)

    def test_on_revived_ignores_non_guard_race(self):
        """非豁免 race 不挂 flag。"""
        other = make_unit(2, "普通单位", race_id=1234, vigour=30)
        _on_revived(other)
        self.assertNotIn(REVIVE_VIGOUR_GUARD_FLAG, other.flags)
        self.assertNotIn(IMMUNE_VIGOUR_DOWN_FLAG, other.flags)

    def test_revive_step_immunity_via_engine_execute_cast(self):
        """引擎 _execute_cast 完整走一遍：复生当步气势保持 130，步末 flag 已 discard。"""
        noah = _make_noah_with_revive()
        enemy = make_unit(2, "异灵", team=1, race_id=7356, atk=10_000_000)
        eng = BattleEngine([noah], [enemy], rng=random.Random(3))
        eng._phase_battle_enter()

        # 异灵出手击杀诺亚 → 复生 + 免疫降气势；_execute_cast 的 finally 在步末 discard
        eng._execute_cast(enemy)
        self.assertTrue(noah.alive, "诺亚应复生存活")
        self.assertEqual(noah.vigour, 130, "复生当步气势应保持 130（免疫 -100 降气势）")
        # 关键：步结束后 flag 必须已 discard
        self.assertNotIn(REVIVE_VIGOUR_GUARD_FLAG, noah.flags, "步末 guard flag 必须 discard")
        self.assertNotIn(IMMUNE_VIGOUR_DOWN_FLAG, noah.flags, "步末 immune flag 必须 discard")

    def test_next_turn_vigour_consumed_normally(self):
        """复生当步豁免后，下一回合该单位气势正常消耗（未被永久保护）。"""
        noah = _make_noah_with_revive()
        enemy = make_unit(2, "异灵", team=1, race_id=7356, atk=10_000_000)
        eng = BattleEngine([noah], [enemy], rng=random.Random(3))
        eng._phase_battle_enter()

        # 第一步：异灵击杀 → 复生，气势保持 130
        eng._execute_cast(enemy)
        self.assertEqual(noah.vigour, 130)
        self.assertNotIn(IMMUNE_VIGOUR_DOWN_FLAG, noah.flags)

        # 第二步：诺亚自己出手（超杀，vigour>=100），气势应消耗到 0
        eng._execute_cast(noah)
        self.assertEqual(noah.vigour, 0, "下一回合超杀应正常消耗气势到 0")
        self.assertNotIn(IMMUNE_VIGOUR_DOWN_FLAG, noah.flags, "出手后不应残留 immune flag")

    def test_clear_guards_discards_both_flags(self):
        """_clear_revive_vigour_guards 同时清掉两个 flag。"""
        noah = make_unit(1, "时朔天神·诺亚", race_id=6874, vigour=130)
        _on_revived(noah)
        self.assertIn(REVIVE_VIGOUR_GUARD_FLAG, noah.flags)
        self.assertIn(IMMUNE_VIGOUR_DOWN_FLAG, noah.flags)
        eng = BattleEngine([noah], [make_unit(2, team=1)], rng=random.Random(1))
        eng._clear_revive_vigour_guards([noah])
        self.assertNotIn(REVIVE_VIGOUR_GUARD_FLAG, noah.flags)
        self.assertNotIn(IMMUNE_VIGOUR_DOWN_FLAG, noah.flags)


if __name__ == "__main__":
    unittest.main()

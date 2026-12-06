"""Q31: 解神(YiHandler) 龙尊觉醒增伤 ×1.492 建模回归测试。

验证两点：
1. YiHandler.on_battle_enter 在 unit 拥有 [龙尊权能] 时，将 soul_awake_boost 设为 0.492。
2. damage.strike 对 soul_awake_boost>0 的攻击者，超杀总伤害按 ×1.492 提升
   （含破击固伤 extra_no_cg，故为末尾独立乘区）。
"""
import unittest

from engine.damage import strike
from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.registry import get_handler_for_unit


def make_unit(uid, name="U", team=0, x=0, y=0, **kw):
    base = dict(
        uid=uid,
        race_id=kw.pop("race_id", 9000 + uid),
        name=name,
        team_id=team,
        x=x,
        y=y,
        base_hp_max=kw.pop("base_hp_max", 100_000_000.0),
        hp_max=kw.pop("hp_max", 100_000_000.0),
        hp=kw.pop("hp", 100_000_000.0),
        atk=kw.pop("atk", 950_272.0),
    )
    base.update(kw)
    return Unit(**base)


class Q31YiAwakeBoostTests(unittest.TestCase):
    def test_on_battle_enter_sets_soul_awake_boost_with_longzun_authority(self):
        yi = make_unit(1, "[灵初]圣意解神·亦", team=0, race_id=7546)
        yi.flags.add("龙尊权能")
        enemy = make_unit(2, "敌", team=1, race_id=9000)
        eng = BattleEngine([yi], [enemy])
        handler = get_handler_for_unit(yi.race_id, yi.name)
        handler.on_battle_enter(eng, yi)
        self.assertAlmostEqual(yi.soul_awake_boost, 0.492, places=6)
        self.assertTrue(yi.has_status("解神掌控"))

    def test_on_battle_enter_no_boost_without_longzun_authority(self):
        yi = make_unit(3, "[灵初]圣意解神·亦", team=0, race_id=7546)
        enemy = make_unit(4, "敌", team=1, race_id=9000)
        eng = BattleEngine([yi], [enemy])
        handler = get_handler_for_unit(yi.race_id, yi.name)
        handler.on_battle_enter(eng, yi)
        self.assertEqual(yi.soul_awake_boost, 0.0)

    def test_super_strike_damage_boosted_by_1_492(self):
        # 控制组：无觉醒增伤
        att_plain = make_unit(10, "解神", team=0, race_id=7546)
        tgt_plain = make_unit(11, "靶", team=1, race_id=9000)
        r_plain = strike(att_plain, tgt_plain, 400.0, is_super=True,
                         force_crit=True, vigour_used=130)

        # 实验组：觉醒增伤 0.492
        att_boost = make_unit(12, "解神", team=0, race_id=7546)
        att_boost.soul_awake_boost = 0.492
        tgt_boost = make_unit(13, "靶", team=1, race_id=9000)
        r_boost = strike(att_boost, tgt_boost, 400.0, is_super=True,
                         force_crit=True, vigour_used=130)

        self.assertGreater(r_plain.to_hp, 0)
        ratio = r_boost.to_hp / r_plain.to_hp
        self.assertAlmostEqual(ratio, 1.492, places=3)
        # 明确验证「末尾独立乘区」：含破击固伤也被放大
        self.assertIn("龙尊觉醒增伤×1.492", r_boost.log)


if __name__ == "__main__":
    unittest.main()

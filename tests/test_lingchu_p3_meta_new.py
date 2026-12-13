"""[灵初] P3 Meta-New 16 只专属 SkillHandler 的单元测试。

覆盖：路由归属、技能倍率、护盾/死复/连携储备、灵力枷锁/灵力迷惑、吸魂、
固伤/全伤提升、瞬杀、暴击蓄力、圣盾形态、凛冬灵力等官方机制。
"""
import unittest

from engine.models import Unit
from engine.runner import BattleEngine
from engine.damage import HitResult
from engine.skills.registry import SkillSpec, get_handler_for_unit
from engine.skills.lingchu_meta_new import (
    AliadengnieLingdongHandler,
    AresHuilongHandler,
    BaiqiZhihuiHandler,
    BojiaqiuYuanjinHandler,
    DoushengShengkongHandler,
    KunwuChuangqiHandler,
    LongjunyanChiyaoHandler,
    LuciferXuejinHandler,
    LuoshiqiYeyuHandler,
    MiyaZaohuaHandler,
    NuoyaRiyueMetaHandler,
    SilingShashenHandler,
    TaliWanjieHandler,
    ZhengyiTianchengHandler,
    ZhengyiZhanmieHandler,
)
from engine.skills.core_pets import KunwuHandler, NuoyaRiyueHandler


class _StubRng:
    def __init__(self, value):
        self._v = value

    def random(self):
        return self._v


class SpyEngine(BattleEngine):
    """记录 add_soul / enqueue_extra_hit 调用，便于断言副作用。"""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.soul_calls = []
        self.extra_hits = []

    def add_soul(self, team_id, delta, reason=""):
        self.soul_calls.append((team_id, delta, reason))
        return super().add_soul(team_id, delta, reason)

    def enqueue_extra_hit(self, unit, count=1):
        self.extra_hits.append((unit.uid, count))
        return super().enqueue_extra_hit(unit, count)


def mk(uid, race, name, team, x=0, y=0, role="", attr="27", **kw):
    kw.setdefault("base_hp_max", 10000.0)
    kw.setdefault("hp_max", kw["base_hp_max"])
    kw.setdefault("hp", kw["hp_max"])
    kw.setdefault("atk", 1000.0)
    return Unit(uid, race, name, team, x, y, role=role, attr=attr, **kw)


def engine(t0, t1):
    return SpyEngine(t0, t1)


def hit(tgt_uid, to_hp=100.0):
    return HitResult(attacker="a", target="b", mult_pct=200.0, to_hp=to_hp, target_uid=tgt_uid)


# --------------------------------------------------------------------------- #
# 路由
# --------------------------------------------------------------------------- #
class TestRouting(unittest.TestCase):
    CASES = {
        7342: BojiaqiuYuanjinHandler, 7346: TaliWanjieHandler,
        7395: BaiqiZhihuiHandler, 7397: AresHuilongHandler,
        7447: NuoyaRiyueMetaHandler, 7471: NuoyaRiyueMetaHandler,
        7523: LuoshiqiYeyuHandler, 7537: DoushengShengkongHandler,
        7549: LuciferXuejinHandler, 7552: KunwuChuangqiHandler,
        7569: SilingShashenHandler, 7602: LongjunyanChiyaoHandler,
        7632: MiyaZaohuaHandler, 7664: ZhengyiZhanmieHandler,
        7684: ZhengyiTianchengHandler, 167607: AliadengnieLingdongHandler,
    }

    def test_all_races_route_to_new_handlers(self):
        for race, cls in self.CASES.items():
            h = get_handler_for_unit(race, "任意名")
            self.assertIsInstance(h, cls, msg=f"race {race} 未路由到 {cls.__name__}")

    def test_7447_7471_inherit_nuoya_riyue(self):
        self.assertIsInstance(get_handler_for_unit(7447, "昼夜引曙·诺雅"), NuoyaRiyueHandler)
        self.assertIsInstance(get_handler_for_unit(7471, "日月临曦·诺雅"), NuoyaRiyueHandler)

    def test_7552_inherits_kunwu(self):
        self.assertIsInstance(get_handler_for_unit(7552, "创启元煌·昆吾"), KunwuHandler)


# --------------------------------------------------------------------------- #
# 7342 薄伽丘
# --------------------------------------------------------------------------- #
class TestBojiaqiu(unittest.TestCase):
    def setUp(self):
        self.u = mk(1, 7342, "渊尽诡述·薄伽丘", 0, role="神平衡")
        self.e = mk(2, 9000, "敌", 1)
        self.eng = engine([self.u], [self.e])
        self.h = BojiaqiuYuanjinHandler()

    def test_enter(self):
        self.h.on_battle_enter(self.eng, self.u)
        self.assertIn("免疫气势降低", self.u.flags)
        self.assertAlmostEqual(self.u.dmg_red, 0.30, places=6)

    def test_super_spec_600(self):
        self.assertEqual(self.h.get_skill_spec(self.eng, self.u, True).mult_pct, 600.0)
        self.assertEqual(self.h.get_skill_spec(self.eng, self.u, False).mult_pct, 200.0)

    def test_super_shield_3use_and_soul_drain(self):
        for _ in range(4):
            self.h.on_after_cast(self.eng, self.u, True, [])
        # 灵盾 50% * base * 3 次
        self.assertAlmostEqual(self.u.shield_att, 15000.0, places=3)
        drains = [c for c in self.eng.soul_calls if c[0] == 1 and c[1] == -2]
        self.assertEqual(len(drains), 4)  # 每次超杀都吸魂

    def test_being_hit_block_swap_cap3(self):
        a = mk(2, 9000, "敌", 1)
        a.block_point = 1000.0
        self.u.block_point = 1000.0
        e = engine([self.u], [a])
        for _ in range(4):
            self.h.on_being_hit(e, self.u, a, hit(2), False)
        self.assertAlmostEqual(self.u.block_point, 1600.0, places=3)  # 3 次 * +200
        self.assertAlmostEqual(a.block_point, 400.0, places=3)        # 3 次 * -200


# --------------------------------------------------------------------------- #
# 7346 塔梨
# --------------------------------------------------------------------------- #
class TestTali(unittest.TestCase):
    def setUp(self):
        self.u = mk(1, 7346, "万界寻观·塔梨", 0, role="神盾")
        self.e = mk(2, 9000, "敌", 1)
        self.eng = engine([self.u], [self.e])
        self.h = TaliWanjieHandler()

    def test_enter(self):
        self.h.on_battle_enter(self.eng, self.u)
        self.assertAlmostEqual(self.u.dmg_red, 0.40, places=6)
        self.assertEqual(self.u.skill_budgets["tali_crisis"], 5)

    def test_super_instant_kill_probability(self):
        self.eng.rng = _StubRng(0.74)
        spec = self.h.get_skill_spec(self.eng, self.u, True)
        self.assertAlmostEqual(spec.instant_kill_flat, 3_999_999.0)
        self.eng.rng = _StubRng(0.75)
        spec2 = self.h.get_skill_spec(self.eng, self.u, True)
        self.assertEqual(spec2.instant_kill_flat, 0.0)
        self.assertTrue(spec2.prefer_stealth)

    def test_super_shield_and_focus_cap(self):
        for _ in range(4):
            self.h.on_after_cast(self.eng, self.u, True, [])
        self.assertAlmostEqual(self.u.shield_att, 30000.0, places=3)  # 100% * base * 3
        self.assertEqual(self.u.skill_budgets["tali_focus"], 3)
        self.assertEqual(self.u.focus, "集中·全体")

    def test_crisis_signal_strips_enemy_block(self):
        a = mk(2, 9000, "敌", 1, x=0, y=0)
        a.block_point = 1000.0
        e = engine([self.u], [a])
        self.h.on_battle_enter(e, self.u)  # 初始化 tali_crisis=5
        self.h.on_being_hit(e, self.u, a, hit(2), False)
        self.assertAlmostEqual(a.block_point, 600.0, places=3)
        self.assertEqual(self.u.skill_budgets["tali_crisis"], 4)


# --------------------------------------------------------------------------- #
# 7395 白起
# --------------------------------------------------------------------------- #
class TestBaiqi(unittest.TestCase):
    def setUp(self):
        self.u = mk(1, 7395, "执辉圣骑士·白起", 0, role="神盾")
        self.e = mk(2, 9000, "敌", 1)
        self.eng = engine([self.u], [self.e])
        self.h = BaiqiZhihuiHandler()

    def test_enter_hp_and_reduction(self):
        self.h.on_battle_enter(self.eng, self.u)
        self.assertAlmostEqual(self.u.hp_max, 20000.0, places=3)
        self.assertAlmostEqual(self.u.dmg_red, 0.30, places=6)
        self.assertIn("免疫气势降低", self.u.flags)

    def test_super_focus_and_status(self):
        self.h.on_after_cast(self.eng, self.u, True, [])
        self.assertEqual(self.u.skill_budgets["baiqi_focus"], 1)
        self.assertTrue(self.u.has_status("执辉圣骑"))
        self.assertEqual(self.u.focus, "集中·全体")

    def test_being_hit_heal_when_low(self):
        self.u.add_status(__import__("engine.models", fromlist=["StatusInstance"]).StatusInstance(
            "执辉圣骑"))
        self.u.hp = self.u.hp_max * 0.3
        self.h.on_being_hit(self.eng, self.u, self.e, hit(2), False)
        self.assertGreater(self.u.hp, self.u.hp_max * 0.3)


# --------------------------------------------------------------------------- #
# 7397 阿瑞斯
# --------------------------------------------------------------------------- #
class TestAres(unittest.TestCase):
    def setUp(self):
        self.u = mk(1, 7397, "辉金龙皇·阿瑞斯", 0, role="神盾")
        self.ally = mk(3, 7000, "神攻友", 0, x=1, role="神攻", fight_power=5000.0)
        self.e = mk(2, 9000, "敌", 1)
        self.eng = engine([self.u, self.ally], [self.e])
        self.h = AresHuilongHandler()

    def test_enter_reduction(self):
        self.h.on_battle_enter(self.eng, self.u)
        self.assertAlmostEqual(self.u.dmg_red, 0.40, places=6)

    def test_super_support_and_shield_form(self):
        self.ally.hp = self.ally.hp_max * 0.2
        self.h.on_after_cast(self.eng, self.u, True, [])
        self.assertAlmostEqual(self.ally.hp, self.ally.hp_max * 0.7, places=3)  # +50% base
        self.assertEqual(len(self.ally.death_revives), 1)
        self.assertEqual(self.ally.combo_reserve, 1)
        self.assertIn("圣盾形态", self.u.flags)
        self.assertTrue(self.u.has_status("生命补给"))
        self.assertAlmostEqual(self.u.shield_att, 7500.0, places=3)

    def test_shield_form_buffs_attacker_next_cast(self):
        self.h.on_after_cast(self.eng, self.u, True, [])  # 进入圣盾形态
        before = self.ally.shield_att
        self.h.on_after_cast(self.eng, self.u, False, [])  # 同回合普攻
        self.assertAlmostEqual(self.ally.shield_att, before + 5000.0, places=3)  # 50% base


# --------------------------------------------------------------------------- #
# 7523 洛世琦
# --------------------------------------------------------------------------- #
class TestLuoshiqi(unittest.TestCase):
    def test_immunity_power_and_noah(self):
        u = mk(1, 7523, "夜羽冥黯·洛世琦", 0, role="神平衡")
        noah = mk(3, 7400, "灵初王者诺亚", 0, x=1, role="神平衡")
        e = mk(2, 9000, "敌", 1)
        eng = engine([u, noah], [e])
        h = LuoshiqiYeyuHandler()
        h.on_battle_enter(eng, u)
        self.assertTrue(u.has_status("免疫之力"))
        self.assertGreaterEqual(u.block_point, 400.0)
        self.assertIn("nuwa_zhuli_lsq", u.flags)
        self.assertEqual(u.skill_budgets["nuwa_rounds_left"], 6)

    def test_super_shield_and_soul_drain(self):
        u = mk(1, 7523, "夜羽冥黯·洛世琦", 0, role="神平衡")
        e = mk(2, 9000, "敌", 1)
        eng = engine([u], [e])
        h = LuoshiqiYeyuHandler()
        for _ in range(4):
            h.on_after_cast(eng, u, True, [])
        self.assertAlmostEqual(u.shield_att, 22500.0, places=3)  # 75% * base * 3
        self.assertTrue(any(c[0] == 1 and c[1] == -3 for c in eng.soul_calls))

    def test_nuwa_full_turn(self):
        u = mk(1, 7523, "夜羽冥黯·洛世琦", 0, role="神平衡")
        noah = mk(3, 7400, "灵初王者诺亚", 0, x=1, role="神平衡", vigour=100)
        e = mk(2, 9000, "敌", 1)
        eng = engine([u, noah], [e])
        h = LuoshiqiYeyuHandler()
        h.on_battle_enter(eng, u)
        b = u.block_point
        h.on_full_turn_end(eng, u, 0)
        self.assertEqual(u.skill_budgets["nuwa_rounds_left"], 5)
        self.assertEqual(noah.vigour, 120)
        self.assertAlmostEqual(u.block_point, b + 200.0, places=3)


# --------------------------------------------------------------------------- #
# 7537 斗战胜佛
# --------------------------------------------------------------------------- #
class TestDousheng(unittest.TestCase):
    def setUp(self):
        self.u = mk(1, 7537, "圣空镇世·斗战胜佛", 0, role="神攻")
        self.t = mk(2, 9000, "神平衡敌", 1, role="神平衡")
        self.eng = engine([self.u], [self.t])
        self.h = DoushengShengkongHandler()

    def test_enter_flat_boost(self):
        self.h.on_battle_enter(self.eng, self.u)
        self.assertAlmostEqual(self.u.flat_boost, 8000.0, places=3)
        self.assertEqual(self.h.get_skill_spec(self.eng, self.u, True).mult_pct, 300.0)

    def test_before_cast_vs_balanced(self):
        self.h.on_before_cast(self.eng, self.u, True, [self.t])
        self.assertTrue(any(s.name == "固伤提升" and abs(s.value - 2000.0) < 1e-6
                            for s in self.u.statuses))

    def test_super_extra_hit_and_third_attack_lock(self):
        self.h.on_after_cast(self.eng, self.u, True, [hit(2)])
        self.assertIn((1, 2), self.eng.extra_hits)
        # 连续 3 次攻击（非超杀，避免额外出手干扰计数语义断言）
        u2 = mk(10, 7537, "圣空镇世·斗战胜佛", 0, role="神攻")
        t2 = mk(11, 9001, "敌", 1, role="神平衡", resist_point=0.0)
        eng2 = engine([u2], [t2])
        h2 = DoushengShengkongHandler()
        h2.on_battle_enter(eng2, u2)
        for _ in range(3):
            h2.on_after_cast(eng2, u2, False, [hit(11)])
        self.assertTrue(t2.has_status("灵力枷锁"))


# --------------------------------------------------------------------------- #
# 7549 路西法
# --------------------------------------------------------------------------- #
class TestLucifer(unittest.TestCase):
    def setUp(self):
        self.u = mk(1, 7549, "血烬堕天·路西法", 0, role="神速")
        self.t = mk(2, 9000, "敌", 1)
        self.t.block_point = 1000.0
        self.t.resist_point = 0.0  # 灵力枷锁可被抵抗，此处验证施加逻辑
        self.eng = engine([self.u], [self.t])
        self.h = LuciferXuejinHandler()

    def test_enter_death_revive(self):
        self.h.on_battle_enter(self.eng, self.u)
        self.assertEqual(len(self.u.death_revives), 1)

    def test_before_cast_lower_block(self):
        self.h.on_before_cast(self.eng, self.u, False, [self.t])
        self.assertAlmostEqual(self.t.block_point, 600.0, places=3)

    def test_super_applies_lingshu(self):
        self.h.on_after_cast(self.eng, self.u, True, [hit(2)])
        self.assertTrue(self.t.has_status("灵力枷锁"))


# --------------------------------------------------------------------------- #
# 7552 昆吾
# --------------------------------------------------------------------------- #
class TestKunwu(unittest.TestCase):
    def test_spec_100(self):
        u = mk(1, 7552, "创启元煌·昆吾", 0, role="神平衡")
        e = mk(2, 9000, "敌", 1)
        eng = engine([u], [e])
        h = KunwuChuangqiHandler()
        self.assertEqual(h.get_skill_spec(eng, u, True).mult_pct, 100.0)
        self.assertEqual(h.get_skill_spec(eng, u, False).mult_pct, 100.0)
        self.assertEqual(h.on_after_cast(eng, u, True, [hit(2)]), None)


# --------------------------------------------------------------------------- #
# 7569 死令
# --------------------------------------------------------------------------- #
class TestSiling(unittest.TestCase):
    def test_kill_god_flag_and_buff(self):
        u = mk(1, 7569, "杀神戮魂·死令", 0, role="神攻")
        e = mk(2, 9000, "敌·龙尊", 1, y=0)
        e.flags.add("龙尊权能")
        eng = engine([u], [e])
        h = SilingShashenHandler()
        h.on_battle_enter(eng, u)
        self.assertIn("杀神戮魂", u.flags)
        h.on_before_cast(eng, u, True, [e])
        names = {s.name for s in u.statuses}
        self.assertIn("暴伤提升", names)
        self.assertIn("无视格挡", names)
        self.assertEqual(h.get_skill_spec(eng, u, True).mult_pct, 800.0)

    def test_crit_ramp(self):
        u = mk(1, 7569, "杀神戮魂·死令", 0, role="神攻")
        e = mk(2, 9000, "敌", 1)
        eng = engine([u], [e])
        h = SilingShashenHandler()
        base = u.crit_rate
        h.on_full_turn_end(eng, u, 0)
        self.assertAlmostEqual(u.crit_rate, base + 0.05, places=6)


# --------------------------------------------------------------------------- #
# 7602 龙君焰
# --------------------------------------------------------------------------- #
class TestLongjunyan(unittest.TestCase):
    def test_enter_and_super_buff(self):
        u = mk(1, 7602, "赤曜烈阳·龙君焰", 0, role="神攻")
        e = mk(2, 9000, "敌", 1)
        eng = engine([u], [e])
        h = LongjunyanChiyaoHandler()
        h.on_battle_enter(eng, u)
        self.assertAlmostEqual(u.full_boost, 1500.0, places=3)
        h.on_before_cast(eng, u, True, [e])
        st = [s for s in u.statuses if s.name == "全伤提升"]
        self.assertTrue(any(abs(s.value - 3000.0) < 1e-6 and s.remaining_turns == 5 for s in st))
        self.assertEqual(h.get_skill_spec(eng, u, True).mult_pct, 800.0)


# --------------------------------------------------------------------------- #
# 7632 弥娅
# --------------------------------------------------------------------------- #
class TestMiya(unittest.TestCase):
    def test_zaohua_guiyi_and_resonance(self):
        units = [mk(1, 7632, "造化凝光·弥娅", 0, role="神平衡", attr="28")]
        for i in range(5):
            units.append(mk(10 + i, 7000, f"神幻友{i}", 0, x=i + 1, role="神平衡", attr="28"))
        e = mk(2, 9000, "敌", 1)
        eng = engine(units, [e])
        h = MiyaZaohuaHandler()
        h.on_battle_enter(eng, units[0])
        self.assertIn("造化归一", units[0].flags)
        self.assertAlmostEqual(units[0].dmg_red, 0.30, places=6)
        before = [a.enhance_point for a in units[1:]]
        h.on_resonance(eng, units[0])
        after = [a.enhance_point for a in units[1:]]
        self.assertTrue(any(abs(b - a - 100.0) < 1e-6 for b, a in zip(before, after)))


# --------------------------------------------------------------------------- #
# 7664 斩灭诸恶·正义
# --------------------------------------------------------------------------- #
class TestZhengyiZhanmie(unittest.TestCase):
    def test_no_contract_inert(self):
        u = mk(1, 7664, "斩灭诸恶·正义", 0, role="神攻")
        e = mk(2, 9000, "敌", 1)
        eng = engine([u], [e])
        h = ZhengyiZhanmieHandler()
        h.on_battle_enter(eng, u)
        self.assertEqual(len(u.death_revives), 0)
        self.assertNotIn("duane_zhiren_ready", u.flags)

    def test_contract_death_revive_burst(self):
        u = mk(1, 7664, "斩灭诸恶·正义", 0, role="神攻")
        c = mk(3, 7000, "契约", 0, x=1, is_contract=True)
        e = mk(2, 9000, "敌", 1)
        eng = engine([u, c], [e])
        h = ZhengyiZhanmieHandler()
        h.on_battle_enter(eng, u)
        self.assertEqual(len(u.death_revives), 1)
        self.assertEqual(len(c.death_revives), 1)
        self.assertTrue(u.has_status("暴击蓄力"))
        self.assertIn("duane_zhiren_ready", u.flags)

    def test_super_spec_multi_300_each(self):
        u = mk(1, 7664, "斩灭诸恶·正义", 0, role="神攻")
        e = mk(2, 9000, "敌", 1)
        eng = engine([u], [e])
        h = ZhengyiZhanmieHandler()
        spec = h.get_skill_spec(eng, u, True)
        self.assertEqual(spec.mult_pct, 300.0)
        self.assertEqual(spec.target_mode, "multi")
        self.assertEqual(spec.target_count, 3)
        self.assertFalse(spec.total_share)

    def test_duane_zhiren_wide_strike(self):
        u = mk(1, 7664, "斩灭诸恶·正义", 0, role="神攻")
        c = mk(3, 7000, "契约", 0, x=1, is_contract=True)
        e = mk(2, 9000, "敌", 1)
        eng = engine([u, c], [e])
        h = ZhengyiZhanmieHandler()
        h.on_battle_enter(eng, u)
        h.get_skill_spec(eng, u, True)  # 满血 → 获[广域打击]
        self.assertTrue(u.has_status("广域打击"))
        self.assertNotIn("duane_zhiren_ready", u.flags)


# --------------------------------------------------------------------------- #
# 7684 天秤之冕·正义
# --------------------------------------------------------------------------- #
class TestZhengyiTiancheng(unittest.TestCase):
    def test_enter_hp_and_competitive(self):
        u = mk(1, 7684, "天秤之冕·正义", 0, role="神盾")
        e = mk(2, 9000, "敌", 1)
        eng = engine([u], [e])
        h = ZhengyiTianchengHandler()
        h.on_battle_enter(eng, u)
        self.assertAlmostEqual(u.hp_max, 30000.0, places=3)  # +200%
        self.assertIn("竞技专精", u.flags)
        self.assertIn("免疫气势降低", u.flags)
        self.assertEqual(u.skill_budgets["tiancheng_tianping"], 3)

    def test_super_gifts_huan_block(self):
        u = mk(1, 7684, "天秤之冕·正义", 0, role="神盾")
        huan = mk(3, 7000, "神幻友", 0, x=1, attr="28")
        e = mk(2, 9000, "敌", 1)
        eng = engine([u, huan], [e])
        h = ZhengyiTianchengHandler()
        h.on_battle_enter(eng, u)
        b = huan.block_point
        h.on_after_cast(eng, u, True, [])
        self.assertAlmostEqual(huan.block_point, b + 400.0, places=3)
        self.assertEqual(h.get_skill_spec(eng, u, True).mult_pct, 200.0)


# --------------------------------------------------------------------------- #
# 167607 阿里阿德涅
# --------------------------------------------------------------------------- #
class TestAliadengnie(unittest.TestCase):
    def test_enter_buffs_attacker(self):
        u = mk(1, 167607, "凛冬之心·阿里阿德涅", 0, role="神速")
        atk = mk(3, 7000, "神攻友", 0, x=1, role="神攻", enhance_point=220.0)
        e = mk(2, 9000, "敌", 1)
        eng = engine([u, atk], [e])
        h = AliadengnieLingdongHandler()
        h.on_battle_enter(eng, u)
        self.assertAlmostEqual(atk.enhance_point, 120.0, places=3)
        self.assertTrue(any(s.name == "全伤提升" and abs(s.value - 3000.0) < 1e-6
                            for s in atk.statuses))

    def test_select_targets_row_last(self):
        u = mk(1, 167607, "凛冬之心·阿里阿德涅", 0, role="神速")
        e0 = mk(2, 9000, "敌0", 1, x=0, y=0)
        e1 = mk(3, 9001, "敌1", 1, x=1, y=0)
        e2 = mk(4, 9002, "敌2", 1, x=2, y=0)
        eng = engine([u], [e0, e1, e2])
        h = AliadengnieLingdongHandler()
        spec = SkillSpec(mult_pct=200.0)
        picked = h.select_targets(eng, u, False, spec, eng.sides[1])
        self.assertEqual(len(picked), 1)
        self.assertEqual(picked[0].uid, 4)  # 横排最后(x 最大)

    def test_lingdong_lili_accrue_cap_and_drain(self):
        u = mk(1, 167607, "凛冬之心·阿里阿德涅", 0, role="神速")
        e = mk(2, 9000, "敌", 1)
        eng = engine([u], [e])
        h = AliadengnieLingdongHandler()
        h.on_battle_enter(eng, u)
        h.on_big_round_start(eng, u, 0)
        for _ in range(8):
            h.on_full_turn_end(eng, u, 0)
        self.assertEqual(u.skill_budgets["lingdong_lili"], 6)  # 上限 6
        h.on_after_cast(eng, u, False, [])
        self.assertEqual(u.skill_budgets["lingdong_lili"], 0)
        self.assertTrue(any(c[0] == 1 and c[1] == -12 for c in eng.soul_calls))  # 非契约 per=2 *6

    def test_super_revive_and_confuse(self):
        u = mk(1, 167607, "凛冬之心·阿里阿德涅", 0, role="神速")
        e = mk(2, 9000, "敌", 1, resist_point=0.0)
        eng = engine([u], [e])
        h = AliadengnieLingdongHandler()
        h.on_after_cast(eng, u, True, [hit(2)])
        self.assertEqual(len(u.death_revives), 1)
        self.assertTrue(e.has_status("灵力迷惑"))


if __name__ == "__main__":
    unittest.main()

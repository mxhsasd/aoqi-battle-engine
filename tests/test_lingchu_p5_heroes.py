"""灵初 P5 二十一只专属 handler 单测。

覆盖：注册映射、技能倍率/目标模式、以及各精灵标志性专属机制
（灵盾、枷锁/封印、八卦迷阵、变身、毁灭追击、赋能之力占位、断业标记、连携等）。
"""
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine.models import Unit  # noqa: E402
from engine.skills import lingchu_heroes as LH  # noqa: E402
from engine.skills.registry import get_handler_for_unit  # noqa: E402


ALL_IDS = [
    6558, 6575, 6658, 6699, 6790, 6840, 6861, 6919, 7011, 7067, 7136,
    7148, 7152, 7185, 7257, 7282, 127266, 127268, 127269, 127271, 127274,
]


def make_unit(**kw):
    base = dict(
        uid=kw.pop("uid", 1001),
        race_id=kw.pop("race_id", 6558),
        name=kw.pop("name", "[灵初]测试精灵"),
        team_id=kw.pop("team_id", 0),
        x=kw.pop("x", 0),
        y=kw.pop("y", 0),
        attr=kw.pop("attr", "23"),
        role=kw.pop("role", "神攻"),
        base_hp_max=kw.pop("base_hp_max", 1000000.0),
        hp_max=kw.pop("hp_max", 1000000.0),
        hp=kw.pop("hp", 1000000.0),
    )
    if "atk" in kw:
        base["atk"] = kw.pop("atk")
    base.update(kw)
    return Unit(**base)


class FakeSide:
    def __init__(self, units):
        self.units = list(units)

    def alive_units(self):
        return [u for u in self.units if u.alive]

    def default_primary_target(self, unit):
        alive = self.alive_units()
        if not alive:
            return None
        alive.sort(key=lambda u: u.slot_order)
        return alive[0]

    def unit_at(self, x, y):
        for u in self.units:
            if u.x == x and u.y == y and u.alive:
                return u
        return None

    def max_fp_target(self):
        alive = self.alive_units()
        return max(alive, key=lambda u: u.fight_power) if alive else None


class FakeRng:
    def choice(self, seq):
        return seq[0]


class FakeLog:
    def __init__(self):
        self.events = []
        self.steps = []


class FakeEngine:
    def __init__(self, sides=None, big_round=1):
        self.sides = sides or {0: FakeSide([]), 1: FakeSide([])}
        self.log = FakeLog()
        self.soul_events = []
        self.extra_hits = []
        self.combos = []
        self.combo_reserves = []
        self.rng = FakeRng()
        self.current_big_round = big_round
        self.deaths = []

    def add_soul(self, team_id, delta, reason=""):
        self.soul_events.append((team_id, delta, reason))

    def enqueue_extra_hit(self, unit, count=1):
        self.extra_hits.append((unit.uid, count))

    def grant_combo(self, unit, source_id=None, **kw):
        self.combos.append((unit.uid, source_id))

    def grant_combo_reserve(self, unit, count=1):
        self.combo_reserves.append((unit.uid, count))

    def trigger_combo_reserve(self, unit):
        pass

    def _handle_true_deaths(self, units):
        self.deaths.extend(u.uid for u in units)


class FakeHit:
    def __init__(self, **kw):
        self.dodged = kw.get("dodged", False)
        self.immune = kw.get("immune", False)
        self.is_block = kw.get("is_block", False)
        self.is_crit = kw.get("is_crit", False)
        self.countered = kw.get("countered", False)
        self.to_hp = kw.get("to_hp", 100000.0)
        self.absorbed_att = kw.get("absorbed_att", 0.0)
        self.died = kw.get("died", False)
        self.target_uid = kw.get("target_uid")
        self.target_team = kw.get("target_team")
        self.kind = kw.get("kind", "attack")


def two_sides(a, b):
    return {0: FakeSide(a), 1: FakeSide(b)}


class TestRegistration(unittest.TestCase):
    def test_all_21_registered_to_own_handlers(self):
        for rid in ALL_IDS:
            h = get_handler_for_unit(rid)
            self.assertEqual(type(h).__module__, "engine.skills.lingchu_heroes",
                             f"{rid} 未注册到 lingchu_heroes")
            self.assertNotEqual(type(h).__name__, "BwikiAutoHandler")


class TestSkillSpecs(unittest.TestCase):
    def spec(self, rid, is_super):
        h = get_handler_for_unit(rid)
        return h.get_skill_spec(FakeEngine(), make_unit(race_id=rid), is_super)

    def test_xiluode(self):
        self.assertAlmostEqual(self.spec(6558, False).mult_pct, 200.0)
        self.assertAlmostEqual(self.spec(6558, True).mult_pct, 200.0)

    def test_zhugeliang(self):
        self.assertAlmostEqual(self.spec(6575, False).mult_pct, 200.0)
        self.assertAlmostEqual(self.spec(6575, True).mult_pct, 400.0)

    def test_minghuang_column_total(self):
        s = self.spec(6919, True)
        self.assertAlmostEqual(s.mult_pct, 300.0)
        self.assertTrue(s.total_share)
        self.assertEqual(s.target_mode, "col")

    def test_xiuer_300(self):
        self.assertAlmostEqual(self.spec(7257, False).mult_pct, 300.0)
        self.assertAlmostEqual(self.spec(7257, True).mult_pct, 300.0)

    def test_shikong_two_targets(self):
        s = self.spec(6840, False)
        self.assertAlmostEqual(s.mult_pct, 100.0)
        self.assertEqual(s.target_count, 2)

    def test_qiji_longyan_normal_max_fp(self):
        self.assertEqual(self.spec(127269, False).target_mode, "max_fp")


class TestXiluode(unittest.TestCase):
    def test_super_shield_and_first_ally(self):
        u = make_unit(race_id=6558, uid=1)
        ally = make_unit(race_id=1, uid=2, hp=200000.0)
        eng = FakeEngine(two_sides([u, ally], []))
        h = get_handler_for_unit(6558)
        u.shield_att = 0.0
        h.on_after_cast(eng, u, True, [])
        self.assertGreater(u.shield_att, 0)
        self.assertAlmostEqual(ally.shield_att, 300000.0)

    def test_being_hit_drops_soul_with_shield(self):
        u = make_unit(race_id=6558, uid=1)
        eng = FakeEngine(two_sides([u], []))
        u.shield_att = 5000.0
        get_handler_for_unit(6558).on_being_hit(eng, u, make_unit(uid=9, team_id=1), FakeHit(), False)
        self.assertIn((1, -1, f"{u.name}持灵盾受伤降魂"), eng.soul_events)


class TestZhugeliang(unittest.TestCase):
    def test_enter_lock_front(self):
        u = make_unit(race_id=6575, uid=1)
        front = make_unit(race_id=2, uid=2, team_id=1, x=0, y=0, resist_point=0.0, vigour=0)
        eng = FakeEngine(two_sides([u], [front]))
        get_handler_for_unit(6575).on_battle_enter(eng, u)
        self.assertTrue(front.has_status("灵力枷锁"))
        self.assertAlmostEqual(u.block_point, 400.0)

    def test_bagua_block_absorbs(self):
        u = make_unit(race_id=6575, uid=1)
        eng = FakeEngine(two_sides([u], []))
        h = get_handler_for_unit(6575)
        h.on_after_cast(eng, u, True, [])
        self.assertTrue(u.has_status("八卦迷阵"))
        h.on_being_hit(eng, u, make_unit(uid=9, team_id=1), FakeHit(is_block=True), False)
        self.assertFalse(u.has_status("八卦迷阵"))
        self.assertIn((0, 4, f"{u.name}八卦迷阵格挡吸魂"), eng.soul_events)

    def test_bagua_nonblock_drops_enemy(self):
        u = make_unit(race_id=6575, uid=1)
        eng = FakeEngine(two_sides([u], []))
        h = get_handler_for_unit(6575)
        h.on_after_cast(eng, u, True, [])
        h.on_being_hit(eng, u, make_unit(uid=9, team_id=1), FakeHit(is_block=False), False)
        self.assertIn((1, -4, f"{u.name}八卦迷阵降魂"), eng.soul_events)


class TestJiehuang(unittest.TestCase):
    def test_seal_row_highest_vigour(self):
        u = make_unit(race_id=6699, uid=1)
        t_low = make_unit(race_id=3, uid=2, team_id=1, x=0, y=1, vigour=100, resist_point=0.0)
        t_high = make_unit(race_id=3, uid=3, team_id=1, x=1, y=1, vigour=180, resist_point=0.0)
        eng = FakeEngine(two_sides([u], [t_low, t_high]))
        h = get_handler_for_unit(6699)
        h.on_after_cast(eng, u, True, [FakeHit(target_uid=2, target_team=1)])
        self.assertTrue(t_high.has_status("超杀封印"))
        self.assertFalse(t_low.has_status("超杀封印"))

    def test_seal_resist_downgrades_to_vigour(self):
        u = make_unit(race_id=6699, uid=1)
        t = make_unit(race_id=3, uid=2, team_id=1, x=0, y=1, vigour=180)
        t.resist_point = 200.0
        eng = FakeEngine(two_sides([u], [t]))
        get_handler_for_unit(6699).on_after_cast(eng, u, True, [FakeHit(target_uid=2, target_team=1)])
        self.assertAlmostEqual(t.resist_point, 68.0)  # 消耗132抵抗，效果降为-100气势
        self.assertEqual(t.vigour, 80)
        self.assertFalse(t.has_status("超杀封印"))

    def test_first_hit_soul(self):
        u = make_unit(race_id=6699, uid=1)
        eng = FakeEngine(two_sides([u], []))
        h = get_handler_for_unit(6699)
        h.on_being_hit(eng, u, make_unit(uid=9, team_id=1), FakeHit(), False)
        h.on_being_hit(eng, u, make_unit(uid=9, team_id=1), FakeHit(), False)
        self.assertEqual([e for e in eng.soul_events if e[0] == 0], [(0, 2, f"{u.name}首次受伤加魂")])

    def test_counter_hit_drop_soul(self):
        u = make_unit(race_id=6699, uid=1)
        eng = FakeEngine(two_sides([u], []))
        get_handler_for_unit(6699).on_after_hit(
            eng, u, make_unit(uid=9, team_id=1), FakeHit(countered=True), False)
        self.assertIn((1, -1, f"{u.name}克制降魂"), eng.soul_events)


class TestCangwuAres(unittest.TestCase):
    def test_accumulated_damage_grants_supply(self):
        u = make_unit(race_id=6790, uid=1, atk=100000.0)
        behind = make_unit(race_id=2, uid=2, y=1, hp=200000.0)
        eng = FakeEngine(two_sides([u, behind], []))
        h = get_handler_for_unit(6790)
        h.on_being_hit(eng, u, make_unit(uid=9, team_id=1), FakeHit(to_hp=700000.0), False)
        self.assertTrue(behind.has_status("生命补给"))
        self.assertTrue(eng.combos)


class TestShikong(unittest.TestCase):
    def test_full_hp_wide_strike(self):
        u = make_unit(race_id=6840, uid=1, hp=1000000.0, hp_max=1000000.0)
        eng = FakeEngine(two_sides([u], []))
        get_handler_for_unit(6840).on_before_cast(eng, u, True, [])
        self.assertTrue(u.has_status("广域打击"))

    def test_not_full_hp_no_wide(self):
        u = make_unit(race_id=6840, uid=1, hp=500000.0, hp_max=1000000.0)
        eng = FakeEngine(two_sides([u], []))
        get_handler_for_unit(6840).on_before_cast(eng, u, True, [])
        self.assertFalse(u.has_status("广域打击"))


class TestYuanhuang(unittest.TestCase):
    def test_first_hit_revenge(self):
        u = make_unit(race_id=6861, uid=1)
        att = make_unit(race_id=9, uid=2, team_id=1, resist_point=0.0)
        eng = FakeEngine(two_sides([u], [att]))
        get_handler_for_unit(6861).on_being_hit(eng, u, att, FakeHit(), False)
        self.assertTrue(att.has_status("隐身"))
        self.assertTrue(att.has_status("强化消除"))

    def test_super_qianghua_xiaochu_targets(self):
        u = make_unit(race_id=6861, uid=1)
        t = make_unit(race_id=9, uid=2, team_id=1)
        t.resist_point = 0.0
        eng = FakeEngine(two_sides([u], [t]))
        get_handler_for_unit(6861).on_after_cast(eng, u, True, [FakeHit(target_uid=2, target_team=1)])
        self.assertTrue(t.has_status("强化消除"))


class TestMinghuang(unittest.TestCase):
    def test_enter_crit_charge_when_high_crit(self):
        u = make_unit(race_id=6919, uid=1, base_crit_rate=1.45)
        eng = FakeEngine(two_sides([u], []))
        get_handler_for_unit(6919).on_battle_enter(eng, u)
        self.assertEqual(u.status_stacks("暴击蓄力"), 2)
        self.assertTrue(u.has_status("联袂闪避"))

    def test_super_destroy_called(self):
        u = make_unit(race_id=6919, uid=1)
        t = make_unit(race_id=9, uid=2, team_id=1, hp=500000.0)
        eng = FakeEngine(two_sides([u], [t]))
        calls = []
        orig = LH._destroy
        LH._destroy = lambda e, s, tg, pct: calls.append((tg.uid, pct)) or None
        try:
            get_handler_for_unit(6919).on_after_cast(eng, u, True, [FakeHit(target_uid=2, target_team=1)])
        finally:
            LH._destroy = orig
        self.assertEqual(calls, [(2, 200.0)])


class TestXuanhuang(unittest.TestCase):
    def test_enter_block_and_immunity_power(self):
        u = make_unit(race_id=7011, uid=1)
        eng = FakeEngine(two_sides([u], []))
        get_handler_for_unit(7011).on_battle_enter(eng, u)
        self.assertAlmostEqual(u.block_point, 800.0)
        self.assertTrue(u.has_status("免疫之力"))


class TestMoyanDusk(unittest.TestCase):
    def test_contract_immunity(self):
        u = make_unit(race_id=7067, uid=1)
        c = make_unit(race_id=7, uid=2, is_contract=True)
        eng = FakeEngine(two_sides([u, c], []))
        get_handler_for_unit(7067).on_battle_enter(eng, u)
        self.assertEqual(c.immunity, 1)


class TestMoyanBlaze(unittest.TestCase):
    def test_contract_full_boost(self):
        u = make_unit(race_id=7136, uid=1)
        c = make_unit(race_id=7, uid=2, is_contract=True)
        eng = FakeEngine(two_sides([u, c], []))
        get_handler_for_unit(7136).on_battle_enter(eng, u)
        self.assertGreaterEqual(c.get_total_full_boost(), 3000.0)

    def test_counter_destroy(self):
        u = make_unit(race_id=7136, uid=1)
        att = make_unit(race_id=9, uid=2, team_id=1)
        eng = FakeEngine(two_sides([u], [att]))
        calls = []
        orig = LH._destroy
        LH._destroy = lambda e, s, tg, pct: calls.append((tg.uid, pct)) or None
        try:
            h = get_handler_for_unit(7136)
            h.on_after_cast(eng, u, True, [])
            h.on_being_hit(eng, u, att, FakeHit(), False)
        finally:
            LH._destroy = orig
        self.assertEqual(calls, [(2, 400.0)])


class TestAnguiDishitian(unittest.TestCase):
    def test_select_prefers_actionable(self):
        u = make_unit(race_id=7152, uid=1)
        locked = make_unit(race_id=9, uid=2, team_id=1, x=0, y=0)
        locked.statuses.append(
            __import__("engine.models", fromlist=["StatusInstance"]).StatusInstance(name="灵力枷锁"))
        free = make_unit(race_id=9, uid=3, team_id=1, x=1, y=0)
        eng = FakeEngine(two_sides([u], [locked, free]))
        h = get_handler_for_unit(7152)
        targets = h.select_targets(eng, u, False, h.get_skill_spec(eng, u, False), eng.sides[1])
        self.assertEqual([t.uid for t in targets], [3])

    def test_first_super_lock_second_super_ally_boost(self):
        u = make_unit(race_id=7152, uid=1)
        t = make_unit(race_id=9, uid=2, team_id=1, x=0, y=0, resist_point=0.0)
        ally = make_unit(race_id=5, uid=3, role="神攻", speed=200.0)
        eng = FakeEngine(two_sides([u, ally], [t]))
        h = get_handler_for_unit(7152)
        h.on_after_cast(eng, u, True, [FakeHit(target_uid=2, target_team=1)])
        self.assertTrue(t.has_status("灵力枷锁"))
        h.on_after_cast(eng, u, True, [FakeHit(target_uid=2, target_team=1)])
        self.assertGreaterEqual(ally.get_total_full_boost(), 2500.0)

    def test_owner_death_transforms_ally(self):
        u = make_unit(race_id=7152, uid=1, name="[灵初]黯轨巡弋·帝释天")
        ally = make_unit(race_id=5, uid=2, y=1)
        eng = FakeEngine(two_sides([u, ally], []))
        get_handler_for_unit(7152).on_owner_death(eng, u)
        self.assertEqual(ally.name, "灵初神暗帝释天")
        self.assertTrue(eng.combo_reserves)


class TestYumingFantian(unittest.TestCase):
    def test_enter_full_boost_and_judgement(self):
        u = make_unit(race_id=7185, uid=1, crit_rate=0.5, x=1, y=1)
        victim = make_unit(race_id=9, uid=2, team_id=1, x=1, y=1, resist_point=0.0)
        eng = FakeEngine(two_sides([u], [victim]))
        get_handler_for_unit(7185).on_battle_enter(eng, u)
        self.assertAlmostEqual(u.get_total_full_boost(), 194.0)
        self.assertTrue(victim.has_status("命运审判"))
        self.assertTrue(victim.has_status("灵力枷锁"))

    def test_super_crit_fatigue_row_last(self):
        u = make_unit(race_id=7185, uid=1)
        first = make_unit(race_id=9, uid=2, team_id=1, x=0, y=1)
        last = make_unit(race_id=9, uid=3, team_id=1, x=2, y=1)
        eng = FakeEngine(two_sides([u], [first, last]))
        get_handler_for_unit(7185).on_after_cast(eng, u, True, [FakeHit(target_uid=2, target_team=1)])
        self.assertTrue(last.has_status("暴击乏力"))
        self.assertFalse(first.has_status("暴击乏力"))


class TestHankongXiuer(unittest.TestCase):
    def test_super_break_mark_on_highest_hp(self):
        u = make_unit(race_id=7257, uid=1)
        big = make_unit(race_id=9, uid=2, team_id=1, hp_max=2000000.0, hp=2000000.0)
        small = make_unit(race_id=9, uid=3, team_id=1, hp_max=800000.0, hp=800000.0)
        eng = FakeEngine(two_sides([u], [big, small]))
        h = get_handler_for_unit(7257)
        h.on_before_cast(eng, u, True, [big])
        self.assertTrue(big.has_status("断业标记"))
        self.assertFalse(small.has_status("断业标记"))
        self.assertAlmostEqual(u.pierce_rate, 1.0)
        self.assertTrue(u.has_status("无视格挡"))

    def test_longwei_full_turn_end(self):
        u = make_unit(race_id=7257, uid=1)
        eng = FakeEngine(two_sides([u], []))
        h = get_handler_for_unit(7257)
        h.on_after_cast(eng, u, True, [])
        self.assertTrue(u.has_status("龙威断业"))
        h.on_full_turn_end(eng, u, 0)
        self.assertIn((1, -2, f"{u.name}龙威断业降魂"), eng.soul_events)


class TestMiruke(unittest.TestCase):
    def test_super_heal_lowest_and_contract_reserve(self):
        u = make_unit(race_id=7282, uid=1)
        low = make_unit(race_id=5, uid=2, hp=100000.0, hp_max=1000000.0)
        c = make_unit(race_id=127269, uid=3, is_contract=True, enhance_point=300.0)
        eng = FakeEngine(two_sides([u, low, c], []))
        h = get_handler_for_unit(7282)
        h.on_after_cast(eng, u, True, [])
        self.assertGreater(low.hp, 100000.0)
        self.assertTrue(eng.combos)
        self.assertEqual(c.vigour_reserve, 100)

    def test_heal_limit_three(self):
        u = make_unit(race_id=7282, uid=1)
        low = make_unit(race_id=5, uid=2, hp=100000.0, hp_max=1000000.0)
        eng = FakeEngine(two_sides([u, low], []))
        h = get_handler_for_unit(7282)
        for _ in range(5):
            h.on_after_cast(eng, u, True, [])
        self.assertEqual(u.skill_budgets.get("miruke_heal"), 3)


class TestQijiNoah(unittest.TestCase):
    def test_five_miracle_gives_wuji(self):
        u = make_unit(race_id=127266, uid=1)
        mates = [make_unit(race_id=r, uid=10 + i) for i, r in enumerate(sorted(LH.MIRACLE_FIVE))]
        eng = FakeEngine(two_sides([u] + mates, []))
        get_handler_for_unit(127266).on_battle_enter(eng, u)
        for m in [u] + mates:
            self.assertEqual(m.attr, "27")

    def test_big_round_charge_and_revive(self):
        u = make_unit(race_id=127266, uid=1)
        eng = FakeEngine(two_sides([u], []), big_round=2)
        get_handler_for_unit(127266).on_big_round_start(eng, u, 2)
        self.assertTrue(u.has_status("暴击蓄力"))
        self.assertTrue(u.death_revives)


class TestQijiAnyingXiuer(unittest.TestCase):
    def test_block_reduction_and_dodge(self):
        u = make_unit(race_id=127268, uid=1)
        t = make_unit(race_id=9, uid=2, team_id=1, x=0, y=0)
        t.block_point = 500.0
        eng = FakeEngine(two_sides([u], [t]))
        h = get_handler_for_unit(127268)
        h.on_battle_enter(eng, u)
        h.on_before_cast(eng, u, True, [t])
        self.assertAlmostEqual(t.block_point, 300.0)
        h.on_after_cast(eng, u, True, [])
        self.assertTrue(u.has_status("闪避率提升"))


class TestQijiChihuang(unittest.TestCase):
    def test_life_supply_three_and_intent(self):
        u = make_unit(race_id=127269, uid=1)
        eng = FakeEngine(two_sides([u], []))
        h = get_handler_for_unit(127269)
        for _ in range(4):
            h.on_after_cast(eng, u, True, [])
        self.assertEqual(u.status_stacks("生命补给"), 3)
        h.on_before_cast(eng, u, True, [])
        self.assertGreaterEqual(u.get_battle_intent_bonus(), 500.0)


class TestQijiXingshu(unittest.TestCase):
    def test_element_change_and_soul(self):
        u = make_unit(race_id=127271, uid=1)
        mate = make_unit(race_id=127266, uid=2)
        eng = FakeEngine(two_sides([u, mate], []), big_round=1)
        h = get_handler_for_unit(127271)
        h.on_battle_enter(eng, u)
        h.on_big_round_start(eng, u, 1)
        self.assertTrue(mate.has_status("元素变化·进攻"))
        h.on_after_cast(eng, u, True, [])
        self.assertIn((1, -2, f"{u.name}超杀降魂"), eng.soul_events)


class TestQijiShiyuan(unittest.TestCase):
    def test_miracle_sky_first_round_only(self):
        u = make_unit(race_id=127274, uid=1)
        eng = FakeEngine(two_sides([u], []))
        h = get_handler_for_unit(127274)
        h.on_big_round_start(eng, u, 1)
        self.assertTrue(u.has_status("奇迹天穹"))
        _ = LH  # keep import used


if __name__ == "__main__":
    unittest.main()

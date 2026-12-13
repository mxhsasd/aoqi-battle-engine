"""灵初（P4）共鸣 12 只精灵专属 handler 单测。

依据：data/bwiki_pets_skills.json 官方技能文本。
覆盖：注册、技能倍率、入场状态、通灵钩子、跨横排/横排末位索敌、毁灭附加伤害、
      资源计数与降敌魂等。
"""
import random
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine.models import Unit  # noqa: E402
from engine.skills.registry import get_handler_for_unit  # noqa: E402


# ---------------------------------------------------------------------------
# 测试替身
# ---------------------------------------------------------------------------
def make_unit(**kw):
    base = dict(
        uid=kw.pop("uid", 1000),
        race_id=kw.pop("race_id", 6623),
        name=kw.pop("name", "[灵初]测试精灵"),
        team_id=kw.pop("team_id", 0),
        x=kw.pop("x", 0),
        y=kw.pop("y", 0),
        attr=kw.pop("attr", "23"),
    )
    for key in (
        "role", "crit_rate", "vigour", "block_point", "resist_point",
        "enhance_point", "atk", "base_hp_max", "hp_max", "hp", "speed",
    ):
        if key in kw:
            base[key] = kw.pop(key)
    base.setdefault("base_hp_max", 1_000_000.0)
    base.setdefault("hp_max", base["base_hp_max"])
    base.setdefault("hp", base["hp_max"])
    base.setdefault("atk", 100_000.0)
    base.update(kw)
    return Unit(**base)


class FakeSide:
    def __init__(self, units=None):
        self.units = list(units or [])
        self.dodge_spirit = 0

    def alive_units(self):
        return [u for u in self.units if u.alive]

    def default_primary_target(self, attacker=None):
        alive = sorted(self.alive_units(), key=lambda u: (u.y, u.x, u.uid))
        return alive[0] if alive else None


class FakeLog:
    def __init__(self):
        self.steps = []
        self.events = []


class FakeSoul:
    def __init__(self, name, pbid, threshold, owner_uid=None):
        self.rule = types.SimpleNamespace(name=name, pbid=pbid, threshold=threshold)
        self.owner_uid = owner_uid
        self.points = 0


class FakeEngine:
    def __init__(self, sides=None, souls=None, big_round=1):
        self.sides = sides or {0: FakeSide(), 1: FakeSide()}
        self.souls = souls or {}
        self.current_big_round = big_round
        self.rng = random.Random(42)
        self.log = FakeLog()
        self.soul_events = []
        self.combos = []
        self.focus = []
        self.deaths = []

    def add_soul(self, team_id, delta, reason=""):
        self.soul_events.append((team_id, delta, reason))

    def enqueue_extra_hit(self, unit, count=1):
        pass

    def grant_combo(self, unit, source_id=None, **kw):
        self.combos.append((unit.uid, source_id))

    def set_focus(self, unit, name, **kw):
        self.focus.append((unit.uid, name, kw))

    def find_unit_by_name(self, team_id, name):
        for u in self.sides[team_id].units:
            if u.name == name:
                return u
        return None

    def _handle_true_deaths(self, units):
        for u in units:
            self.deaths.append(u.uid)


def status_names(unit):
    return [s.name for s in unit.statuses]


# ---------------------------------------------------------------------------
# 注册
# ---------------------------------------------------------------------------
class TestRegistration(unittest.TestCase):
    EXPECTED = {
        6623: "ChuangjiQingxuanKunlunHandler",
        6701: "SebonaResonatorHandler",
        6705: "SebonaResonatorHandler",
        6890: "FanasiResonatorHandler",
        6898: "FanasiResonatorHandler",
        6964: "NvdiYuyuHandler",
        7028: "WuxianWeilaiHandler",
        7042: "WuxianWeilaiHandler",
        7115: "FuyaoResonatorHandler",
        7123: "FuyaoResonatorHandler",
        7190: "DianaResonatorHandler",
        7200: "DianaResonatorHandler",
    }

    def test_all_twelve_registered(self):
        for rid, cls_name in self.EXPECTED.items():
            h = get_handler_for_unit(rid)
            self.assertEqual(type(h).__name__, cls_name, f"race {rid}")

    def test_lingchu_spec_is_100(self):
        for rid in self.EXPECTED:
            h = get_handler_for_unit(rid)
            u = make_unit(race_id=rid)
            self.assertAlmostEqual(h.get_skill_spec(FakeEngine(), u, False).mult_pct, 100.0)
            self.assertAlmostEqual(h.get_skill_spec(FakeEngine(), u, True).mult_pct, 100.0)


# ---------------------------------------------------------------------------
# 6623 创迹清玄·昆仑
# ---------------------------------------------------------------------------
class TestKunlun6623(unittest.TestCase):
    def test_passive_flag(self):
        h = get_handler_for_unit(6623)
        u = make_unit(race_id=6623)
        h.on_battle_enter(FakeEngine(), u)
        self.assertIn("灵初被动", u.flags)

    def test_kunlun_power_first_round_two(self):
        h = get_handler_for_unit(6623)
        u = make_unit(race_id=6623)
        e = FakeEngine(souls={0: FakeSoul("危情时刻·昆仑", 220467, 12)})
        h.on_big_round_start(e, u, 1)
        self.assertEqual(u.skill_budgets.get("kunlun_power"), 2)
        h.on_big_round_start(e, u, 2)
        self.assertEqual(u.skill_budgets.get("kunlun_power"), 3)

    def test_kunlun_power_requires_soul(self):
        h = get_handler_for_unit(6623)
        u = make_unit(race_id=6623)
        e = FakeEngine(souls={0: FakeSoul("别的通灵技", 999999, 12)})
        h.on_big_round_start(e, u, 1)
        self.assertEqual(u.skill_budgets.get("kunlun_power", 0), 0)

    def test_after_hit_destroy_damage(self):
        h = get_handler_for_unit(6623)
        u = make_unit(race_id=6623)
        tgt = make_unit(uid=9001, team_id=1, hp_max=500000.0, hp=500000.0)
        e = FakeEngine()
        hr = types.SimpleNamespace(dodged=False, target=tgt.name, died=False)
        before = tgt.hp
        h.on_after_hit(e, u, tgt, hr, False)
        self.assertLess(tgt.hp, before)


# ---------------------------------------------------------------------------
# 6701 / 6705 瑟柏娜
# ---------------------------------------------------------------------------
class TestSebona(unittest.TestCase):
    def test_entry_flat_reduce(self):
        h = get_handler_for_unit(6701)
        u = make_unit(race_id=6701)
        h.on_battle_enter(FakeEngine(), u)
        st = next(s for s in u.statuses if s.name == "固伤降低")
        self.assertAlmostEqual(st.value, 1000.0)
        h2 = get_handler_for_unit(6705)
        u2 = make_unit(race_id=6705)
        h2.on_battle_enter(FakeEngine(), u2)
        st2 = next(s for s in u2.statuses if s.name == "固伤降低")
        self.assertAlmostEqual(st2.value, 2000.0)

    def test_first_resonance_rows(self):
        h = get_handler_for_unit(6701)
        u = make_unit(uid=1, race_id=6701, x=1, y=0)
        front_left = make_unit(uid=2, x=0, y=0)
        front_right = make_unit(uid=3, x=2, y=0)
        back_left = make_unit(uid=4, x=0, y=1)
        back_right = make_unit(uid=5, x=2, y=1)
        e = FakeEngine(sides={0: FakeSide([u, front_left, front_right, back_left, back_right]), 1: FakeSide()})
        h.on_resonance(e, u)
        self.assertIn("固伤降低", status_names(front_left))
        self.assertIn("暴伤提升", status_names(front_right))
        self.assertIn("固伤降低", status_names(back_left))
        self.assertIn("暴伤提升", status_names(back_right))
        bs = next(s for s in front_right.statuses if s.name == "暴伤提升")
        self.assertAlmostEqual(bs.value, 0.40)

    def test_first_resonance_fails_without_enhance(self):
        h = get_handler_for_unit(6701)
        u = make_unit(uid=1, race_id=6701, x=0, y=0)
        poor = make_unit(uid=2, x=1, y=0, enhance_point=50.0)
        e = FakeEngine(sides={0: FakeSide([u, poor]), 1: FakeSide()})
        h.on_resonance(e, u)
        # poor 排在首位（x 更大不是首位），但确保 50 强化不足以生效
        # 逐个检查：只有 enhancement>=100 的才挂上
        for ally in (u, poor):
            for s in ally.statuses:
                if s.name in ("固伤降低", "暴伤提升"):
                    self.assertGreaterEqual(ally.enhance_point + 0, 100.0)

    def test_later_resonance_barrier_by_role(self):
        h = get_handler_for_unit(6701)
        u = make_unit(uid=1, race_id=6701, role="神盾")
        shield = make_unit(uid=2, role="神盾")
        e = FakeEngine(sides={0: FakeSide([u, shield]), 1: FakeSide()})
        u.skill_budgets["sebona_reson"] = 1  # 非首次
        h.on_resonance(e, u)
        self.assertIn("逆鳞结界", status_names(u))

        u2 = make_unit(uid=10, race_id=6701, role="神盾")
        atk = make_unit(uid=11, role="神攻")
        e2 = FakeEngine(sides={0: FakeSide([u2, atk]), 1: FakeSide()})
        u2.skill_budgets["sebona_reson"] = 1
        h.on_resonance(e2, u2)
        self.assertIn("獠牙结界", status_names(u2))


# ---------------------------------------------------------------------------
# 6890 / 6898 法纳斯
# ---------------------------------------------------------------------------
class TestFanasi(unittest.TestCase):
    def test_entry_strategic_dodge(self):
        h = get_handler_for_unit(6890)
        u = make_unit(race_id=6890)
        h.on_battle_enter(FakeEngine(), u)
        self.assertIn("战略闪避", status_names(u))

    def test_resonance_combo_highest_vigour_last(self):
        h = get_handler_for_unit(6890)
        u = make_unit(uid=1, race_id=6890)
        low = make_unit(uid=2, vigour=130, x=1, y=0)
        high = make_unit(uid=3, vigour=200, x=0, y=0)
        tie = make_unit(uid=4, vigour=200, x=2, y=0)
        e = FakeEngine(sides={0: FakeSide([u, low, high, tie]), 1: FakeSide()})
        h.on_resonance(e, u)
        # 最高气势 200 有 high/tie，站位最后（x 更大）为 tie
        self.assertIn((4, 1), e.combos)


# ---------------------------------------------------------------------------
# 6964 女帝
# ---------------------------------------------------------------------------
class TestNvdi6964(unittest.TestCase):
    def test_entry_focus_and_immune(self):
        h = get_handler_for_unit(6964)
        u = make_unit(race_id=6964)
        e = FakeEngine()
        h.on_battle_enter(e, u)
        self.assertIn("灵初被动", u.flags)
        self.assertIn("免疫之力", status_names(u))
        self.assertTrue(any(name == "集中·全体" for _uid, name, _kw in e.focus))

    def test_resonance_capped_three_per_big_round(self):
        h = get_handler_for_unit(6964)
        u = make_unit(race_id=6964)
        e = FakeEngine(big_round=1)
        for _ in range(5):
            h.on_resonance(e, u)
        self.assertEqual(u.skill_budgets.get("nvyuyu_sm_1"), 3)
        sm_stacks = sum(s.stacks for s in u.statuses if s.name == "神命启示")
        self.assertEqual(sm_stacks, 3)


# ---------------------------------------------------------------------------
# 7028 / 7042 无限未来
# ---------------------------------------------------------------------------
class TestWuxianWeilai(unittest.TestCase):
    def test_entry_damage_red(self):
        h = get_handler_for_unit(7028)
        u = make_unit(race_id=7028)
        h.on_battle_enter(FakeEngine(), u)
        st = next(s for s in u.statuses if s.name == "受伤降低")
        self.assertAlmostEqual(st.value, 0.30)

    def test_select_row_last(self):
        h = get_handler_for_unit(7042)
        u = make_unit(race_id=7042)
        e1 = make_unit(uid=9001, team_id=1, x=0, y=0)
        e2 = make_unit(uid=9002, team_id=1, x=2, y=0)
        e3 = make_unit(uid=9003, team_id=1, x=5, y=1)
        side = FakeSide([e1, e2, e3])
        picked = h.select_targets(FakeEngine(), u, False, None, side)
        self.assertEqual([p.uid for p in picked], [9002])

    def test_resonance_then_before_cast_heal_decay_once(self):
        h = get_handler_for_unit(7028)
        u = make_unit(race_id=7028)
        tgt = make_unit(uid=9004, team_id=1)
        e = FakeEngine(big_round=1)
        h.on_resonance(e, u)
        h.on_before_cast(e, u, False, [tgt])
        self.assertEqual(status_names(tgt).count("疗愈衰减"), 1)
        st = next(s for s in tgt.statuses if s.name == "疗愈衰减")
        self.assertAlmostEqual(st.value, 1.20)
        # 同一大回合再次出手不再挂
        h.on_before_cast(e, u, False, [tgt])
        self.assertEqual(status_names(tgt).count("疗愈衰减"), 1)

    def test_no_resonance_no_heal_decay(self):
        h = get_handler_for_unit(7028)
        u = make_unit(race_id=7028)
        tgt = make_unit(uid=9005, team_id=1)
        e = FakeEngine(big_round=1)
        h.on_before_cast(e, u, False, [tgt])
        self.assertNotIn("疗愈衰减", status_names(tgt))


# ---------------------------------------------------------------------------
# 7115 / 7123 伏妖
# ---------------------------------------------------------------------------
class TestFuyao(unittest.TestCase):
    def test_entry_full_boost_amount(self):
        h = get_handler_for_unit(7115)
        u = make_unit(race_id=7115, crit_rate=0.35)
        h.on_battle_enter(FakeEngine(), u)
        st = next(s for s in u.statuses if s.name == "全伤提升")
        self.assertAlmostEqual(st.value, 0.35 * 388.0)

    def test_big_round_power_first_three(self):
        h = get_handler_for_unit(7115)
        u = make_unit(race_id=7115)
        e = FakeEngine(souls={0: FakeSoul("幽令·虚蚀镇域（伏妖）", 0, 12)})
        h.on_big_round_start(e, u, 1)
        self.assertEqual(u.skill_budgets.get("fuyao_power"), 1)
        self.assertEqual(u.skill_budgets.get("xuvoid_power"), 3)
        h.on_big_round_start(e, u, 4)
        self.assertEqual(u.skill_budgets.get("fuyao_power"), 1)

    def test_big_round_power_requires_soul(self):
        h = get_handler_for_unit(7115)
        u = make_unit(race_id=7115)
        e = FakeEngine(souls={0: FakeSoul("别的通灵技", 1, 12)})
        h.on_big_round_start(e, u, 1)
        self.assertEqual(u.skill_budgets.get("fuyao_power", 0), 0)


# ---------------------------------------------------------------------------
# 7190 / 7200 黛安娜
# ---------------------------------------------------------------------------
class TestDiana(unittest.TestCase):
    def test_after_cast_drops_enemy_soul(self):
        h = get_handler_for_unit(7190)
        u = make_unit(race_id=7190)
        e = FakeEngine()
        h.on_after_cast(e, u, False, [])
        self.assertIn((1, -1, f"{u.name}出手降敌魂"), e.soul_events)

        h2 = get_handler_for_unit(7200)
        u2 = make_unit(race_id=7200)
        e2 = FakeEngine()
        h2.on_after_cast(e2, u2, False, [])
        self.assertIn((1, -2, f"{u2.name}出手降敌魂"), e2.soul_events)

    def test_resonance_combo_and_seals(self):
        h = get_handler_for_unit(7200)
        u = make_unit(uid=1, race_id=7200)
        # 敌阵前排(x0,y0)为下一位出手者；神通灵师本体放在后排(y1)
        enemy_next = make_unit(uid=3, team_id=1, x=0, y=0, resist_point=0.0)
        enemy_reso = make_unit(uid=2, team_id=1, x=0, y=1, resist_point=0.0)
        e = FakeEngine(
            sides={0: FakeSide([u]), 1: FakeSide([enemy_next, enemy_reso])},
            souls={1: FakeSoul("敌阵通灵技", 220480, 14, owner_uid=2)},
        )
        h.on_resonance(e, u)
        self.assertIn((1, 1), e.combos)
        self.assertIn("灵力迷惑", status_names(enemy_reso))
        self.assertIn("超杀封印", status_names(enemy_next))

    def test_resonance_seal_resisted_by_default_resist(self):
        h = get_handler_for_unit(7200)
        u = make_unit(uid=1, race_id=7200)
        enemy = make_unit(uid=2, team_id=1, resist_point=264.0)
        e = FakeEngine(
            sides={0: FakeSide([u]), 1: FakeSide([enemy])},
            souls={1: FakeSoul("敌阵通灵技", 220480, 14, owner_uid=2)},
        )
        h.on_resonance(e, u)
        self.assertNotIn("灵力迷惑", status_names(enemy))


if __name__ == "__main__":
    unittest.main()

"""7390 [灵初]奥秘栖心·小亚咪 专属 handler 单测。

依据：data/bwiki_pets_skills.json「奥秘栖心·小亚咪」+ bwiki_glossary[奥秘灵力]。
"""
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine.models import Unit, check_attr_relation  # noqa: E402
from engine.skills.registry import get_handler_for_unit  # noqa: E402


def make_unit(**kw):
    base = dict(
        uid=kw.pop("uid", 3358),
        race_id=kw.pop("race_id", 7390),
        name=kw.pop("name", "[灵初]奥秘栖心·小亚咪"),
        team_id=kw.pop("team_id", 0),
        x=kw.pop("x", 0),
        y=kw.pop("y", 0),
        attr=kw.pop("attr", "23"),
        fight_power=kw.pop("fight_power", 3000000.0),
        base_hp_max=kw.pop("base_hp_max", 3886681.0),
        hp_max=kw.pop("hp_max", 3886681.0),
        hp=kw.pop("hp", 3886681.0),
    )
    base.update(kw)
    return Unit(**base)


class FakeSide:
    def __init__(self, units):
        self.units = list(units)

    def alive_units(self):
        return [u for u in self.units if u.alive]


class FakeLog:
    def __init__(self):
        self.steps = []


class FakeEngine:
    def __init__(self, sides=None):
        self.sides = sides or {0: FakeSide([]), 1: FakeSide([])}
        self.log = FakeLog()
        self.soul_events = []
        self.extra_hits = []
        self.combos = []

    def add_soul(self, team_id, delta, reason=""):
        self.soul_events.append((team_id, delta, reason))

    def enqueue_extra_hit(self, unit, count=1):
        self.extra_hits.append((unit.uid, count))

    def grant_combo(self, unit, source_id=None, **kw):
        self.combos.append((unit.uid, source_id))


class TestAomiHandler(unittest.TestCase):
    def test_registered_and_skin_fallback(self):
        h = get_handler_for_unit(7390)
        self.assertEqual(type(h).__name__, "AomiYamiHandler")
        # 7391 萌煮时光·小亚咪 是 7390 的皮肤，应惰性回退到本体 handler
        self.assertIs(get_handler_for_unit(7391), h)

    def test_spec_values(self):
        h = get_handler_for_unit(7390)
        u = make_unit()
        s0 = h.get_skill_spec(FakeEngine(), u, False)
        self.assertAlmostEqual(s0.mult_pct, 200.0)
        self.assertEqual(s0.target_mode, "front")
        s1 = h.get_skill_spec(FakeEngine(), u, True)
        self.assertAlmostEqual(s1.mult_pct, 400.0)
        self.assertEqual(s1.target_mode, "front")

    def test_prefers_countered_target(self):
        h = get_handler_for_unit(7390)
        u = make_unit(attr="23")
        # 找一个被 23 克制的属性
        countered_attr = next(a for a in ("21", "22", "24", "25", "26", "27", "28")
                              if check_attr_relation("23", a)[0])
        not_countered_attr = next(a for a in ("21", "22", "24", "25", "26", "27", "28")
                                  if not check_attr_relation("23", a)[0])
        e_counter = make_unit(uid=9001, team_id=1, attr=countered_attr, fight_power=9999999.0)
        e_other = make_unit(uid=9002, team_id=1, attr=not_countered_attr, fight_power=1.0)
        side = FakeSide([e_other, e_counter])
        picked = h.select_targets(FakeEngine(), u, False, None, side)
        self.assertEqual([p.uid for p in picked], [9001])

    def test_morph_attr_when_no_countered(self):
        h = get_handler_for_unit(7390)
        attrs = ("21", "22", "23", "24", "25", "26", "27", "28")
        # 找一个“可被某属性克制”的目标属性 T，再选一个不克制 T 的当前属性 U
        target_attr = next(t for t in attrs if any(check_attr_relation(a, t)[0] for a in attrs))
        u_attr = next(a for a in attrs if not check_attr_relation(a, target_attr)[0])
        u = make_unit(attr=u_attr)
        orig_attr = u.attr
        e = make_unit(uid=9003, team_id=1, attr=target_attr, fight_power=123.0)
        side = FakeSide([e])
        picked = h.select_targets(FakeEngine(), u, False, None, side)
        self.assertEqual([p.uid for p in picked], [9003])
        self.assertNotEqual(u.attr, orig_attr)
        self.assertTrue(check_attr_relation(u.attr, target_attr)[0])
        self.assertEqual(u.skill_budgets.get("aomi_orig_attr"), orig_attr)

    def test_super_before_cast_applies_heal_decay(self):
        h = get_handler_for_unit(7390)
        u = make_unit()
        tgt = make_unit(uid=9004, team_id=1, attr="21")
        h.on_before_cast(FakeEngine(), u, True, [tgt])
        names = [s.name for s in tgt.statuses]
        self.assertIn("疗愈衰减", names)
        st = next(s for s in tgt.statuses if s.name == "疗愈衰减")
        self.assertAlmostEqual(st.value, 0.45)
        # 普攻不挂
        tgt2 = make_unit(uid=9005, team_id=1, attr="21")
        h.on_before_cast(FakeEngine(), u, False, [tgt2])
        self.assertNotIn("疗愈衰减", [s.name for s in tgt2.statuses])

    def test_after_cast_counter_soul_and_combo_and_attr_restore(self):
        h = get_handler_for_unit(7390)
        u = make_unit(attr="23")
        countered_attr = next(a for a in ("21", "22", "24", "25", "26", "27", "28")
                              if check_attr_relation("23", a)[0])
        enemy = make_unit(uid=9006, team_id=1, attr=countered_attr)
        engine = FakeEngine({0: FakeSide([u]), 1: FakeSide([enemy])})
        res = types.SimpleNamespace(dodged=False, target_team=1, target_uid=9006)
        u.skill_budgets["aomi_orig_attr"] = "27"  # 模拟出手前变色
        u.attr = "23"
        h.on_after_cast(engine, u, True, [res])
        # 克制命中 -> 敌阵 -1 魂
        self.assertIn((1, -1, f"{u.name}克制降敌魂"), engine.soul_events)
        # 超杀 -> [连击] 1 次
        self.assertEqual(engine.extra_hits, [(3358, 1)])
        # 属性恢复
        self.assertEqual(u.attr, "27")

    def test_after_cast_non_counter_no_soul(self):
        h = get_handler_for_unit(7390)
        u = make_unit(attr="23")
        not_countered = next(a for a in ("21", "22", "24", "25", "26", "27", "28")
                             if not check_attr_relation("23", a)[0])
        enemy = make_unit(uid=9007, team_id=1, attr=not_countered)
        engine = FakeEngine({0: FakeSide([u]), 1: FakeSide([enemy])})
        res = types.SimpleNamespace(dodged=False, target_team=1, target_uid=9007)
        h.on_after_cast(engine, u, False, [res])
        self.assertEqual(engine.soul_events, [])
        self.assertEqual(engine.extra_hits, [])

    def test_lingli_layers_per_attribute_per_big_round(self):
        h = get_handler_for_unit(7390)
        u = make_unit()
        enemy_a = make_unit(uid=9101, team_id=1, attr="21")
        enemy_b = make_unit(uid=9102, team_id=1, attr="22")
        engine = FakeEngine({0: FakeSide([u]), 1: FakeSide([enemy_a, enemy_b])})
        h.on_battle_enter(engine, u)
        # 两个不同属性的敌人出手 -> 2 层 -> 吸敌阵 4 魂
        for actor in (enemy_a, enemy_b):
            engine.log.steps = [types.SimpleNamespace(team_id=1, actor_uid=actor.uid)]
            h.on_full_turn_end(engine, u, 1)
        self.assertEqual(u.skill_budgets["aomi_lingli"], 2)
        self.assertIn((1, -4, f"{u.name}奥秘灵力2层吸魂"), engine.soul_events)
        # 同一时刻己方回魂 +4
        self.assertIn((0, 4, f"{u.name}奥秘灵力2层回魂"), engine.soul_events)
        # 同属性再出手（新回合前）不重复计数
        engine.log.steps = [types.SimpleNamespace(team_id=1, actor_uid=enemy_a.uid)]
        h.on_full_turn_end(engine, u, 1)
        self.assertEqual(u.skill_budgets["aomi_lingli"], 2)
        # 第 3、4 层 -> 第 4 层发 [连携] + [回气储备]
        enemy_c = make_unit(uid=9103, team_id=1, attr="24")
        enemy_d = make_unit(uid=9104, team_id=1, attr="25")
        engine.sides[1] = FakeSide([enemy_a, enemy_b, enemy_c, enemy_d])
        for actor in (enemy_c, enemy_d):
            engine.log.steps = [types.SimpleNamespace(team_id=1, actor_uid=actor.uid)]
            h.on_full_turn_end(engine, u, 1)
        self.assertEqual(u.skill_budgets["aomi_lingli"], 4)
        self.assertEqual(engine.combos, [(3358, 3358)])
        self.assertEqual(u.vigour_reserve, 100)
        # 大回合开始清空
        h.on_big_round_start(engine, u, 2)
        self.assertEqual(u.skill_budgets["aomi_lingli"], 0)

    def test_no_lingli_from_own_team_or_dead(self):
        h = get_handler_for_unit(7390)
        u = make_unit()
        ally = make_unit(uid=9201, team_id=0, attr="21")
        engine = FakeEngine({0: FakeSide([u, ally]), 1: FakeSide([])})
        h.on_battle_enter(engine, u)
        engine.log.steps = [types.SimpleNamespace(team_id=0, actor_uid=ally.uid)]
        h.on_full_turn_end(engine, u, 0)
        self.assertEqual(u.skill_budgets["aomi_lingli"], 0)
        u.hp = 0.0
        engine.log.steps = [types.SimpleNamespace(team_id=1, actor_uid=9999)]
        h.on_full_turn_end(engine, u, 1)
        self.assertEqual(u.skill_budgets["aomi_lingli"], 0)


if __name__ == "__main__":
    unittest.main()

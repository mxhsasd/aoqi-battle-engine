"""灵初 P2 龙尊等 8 只精灵专属 SkillHandler 的注册与路由单测。

验证目标：
1. 8 个 race 都已显式注册进 REGISTRY（确定性的专属 handler，而非按名 fallback）；
2. 每个 handler 继承官方解析基座并绑定正确的官方名，互不串线；
3. get_handler_for_unit 对这些 race 返回专属实例；
4. 技能规格与战斗入场钩子在最小引擎环境下可正常执行。
"""
import random
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine.models import Unit  # noqa: E402
from engine.skills import lingchu_longzun_rest as mod  # noqa: E402
from engine.skills.bwiki_auto import BwikiAutoHandler  # noqa: E402
from engine.skills.registry import REGISTRY, get_handler_for_unit  # noqa: E402

PET_SPECS = [
    (7134, "湮灭守望·龙尊"),
    (7213, "煌耀璨金·龙尊"),
    (7237, "天刑圣裁·龙尊"),
    (7238, "天刑罪裁·龙尊"),
    (7264, "初启神源·斐希司"),
    (7514, "极耀涤穹·龙尊"),
    (166645, "御界次元·龙尊"),
    (7688, "万圣奇境·卡拉"),
]
RACE_IDS = [rid for rid, _ in PET_SPECS]


def make_unit(race_id, name, **kw):
    base = dict(
        uid=kw.pop("uid", 4100 + RACE_IDS.index(race_id)),
        race_id=race_id,
        name=name,
        team_id=kw.pop("team_id", 0),
        x=kw.pop("x", 0),
        y=kw.pop("y", 0),
        base_hp_max=kw.pop("base_hp_max", 1_000_000.0),
        hp_max=kw.pop("hp_max", 1_000_000.0),
        hp=kw.pop("hp", 1_000_000.0),
        skill_ids=kw.pop("skill_ids", {"normal": 0, "super": 0}),
    )
    base.update(kw)
    return Unit(**base)


def dummy_engine():
    return types.SimpleNamespace(
        log=types.SimpleNamespace(events=[]),
        rng=random.Random(20240101),
    )


class TestRegistration(unittest.TestCase):
    def test_all_eight_present_in_module(self):
        self.assertEqual(len(mod.DEDICATED_HANDLERS), 8)
        for rid in RACE_IDS:
            self.assertIn(rid, mod.DEDICATED_HANDLERS)

    def test_all_eight_registered_in_registry(self):
        for rid in RACE_IDS:
            self.assertIn(rid, REGISTRY)
            self.assertIsInstance(REGISTRY[rid], BwikiAutoHandler)

    def test_dedicated_type_matches_registry(self):
        for rid in RACE_IDS:
            cls = mod.DEDICATED_HANDLERS[rid]
            self.assertIsInstance(REGISTRY[rid], cls)

    def test_cname_binding(self):
        for rid, cname in PET_SPECS:
            self.assertEqual(REGISTRY[rid].cname, cname)
            self.assertEqual(REGISTRY[rid].dedicated_race_cname, cname)

    def test_no_cross_wiring_distinct_classes(self):
        classes = [mod.DEDICATED_HANDLERS[rid] for rid in RACE_IDS]
        self.assertEqual(len(set(classes)), 8)


class TestRouting(unittest.TestCase):
    def test_get_handler_for_unit_returns_dedicated(self):
        for rid, cname in PET_SPECS:
            h = get_handler_for_unit(rid)
            self.assertIs(h, REGISTRY[rid])
            self.assertIsInstance(h, mod.DEDICATED_HANDLERS[rid])
            self.assertEqual(h.cname, cname)

    def test_routing_is_stable(self):
        self.assertIs(get_handler_for_unit(7238), get_handler_for_unit(7238))


class TestBehaviorSmoke(unittest.TestCase):
    def test_battle_enter_runs_and_marks_lingchu_flag(self):
        eng = dummy_engine()
        for rid, cname in PET_SPECS:
            u = make_unit(rid, cname)
            REGISTRY[rid].on_battle_enter(eng, u)
            if getattr(REGISTRY[rid], "is_lingchu", False):
                self.assertIn("灵初被动", u.flags)

    def test_skill_spec_positive_for_normal_and_super(self):
        eng = dummy_engine()
        for rid, cname in PET_SPECS:
            u = make_unit(rid, cname)
            h = REGISTRY[rid]
            normal = h.get_skill_spec(eng, u, False)
            sup = h.get_skill_spec(eng, u, True)
            self.assertGreater(normal.mult_pct, 0.0)
            self.assertGreater(sup.mult_pct, 0.0)

    def test_super_spec_at_least_normal(self):
        eng = dummy_engine()
        for rid, cname in PET_SPECS:
            u = make_unit(rid, cname)
            h = REGISTRY[rid]
            normal = h.get_skill_spec(eng, u, False)
            sup = h.get_skill_spec(eng, u, True)
            self.assertGreaterEqual(sup.mult_pct, normal.mult_pct)


if __name__ == "__main__":
    unittest.main()

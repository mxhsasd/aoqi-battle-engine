import unittest

from engine.damage import DamageKind, HitResult
from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.registry import REGISTRY
from engine.soul import SoulState, get_resonance_rule


def make_unit(uid, race_id, name, team=0, *, x=0, y=0, hp=1_000_000.0,
              atk=100_000.0, attr="27", **kw):
    kw.setdefault("summoned_entered", True)
    return Unit(
        uid=uid, race_id=race_id, name=name, team_id=team, x=x, y=y, attr=attr,
        hp=hp, hp_max=kw.pop("hp_max", hp), base_hp_max=kw.pop("base_hp_max", hp),
        atk=atk, patk=atk, matk=atk, pdef=10_000.0, mdef=10_000.0,
        def_val=10_000.0, **kw,
    )


def make_engine(units, enemies):
    return BattleEngine(
        units, enemies,
        soul0=SoulState(0, get_resonance_rule(220483)),
        soul1=SoulState(1, get_resonance_rule(220489)),
    )


class ShenyunP22Tests(unittest.TestCase):
    def test_all_four_registered(self):
        for pid in (7238, 7744, 5503, 5993):
            self.assertIn(pid, REGISTRY)

    def test_7238_dragon_authority_and_super(self):
        unit = make_unit(1, 7238, "天刑罪裁·龙尊")
        dragon = make_unit(2, 9001, "龙尊友军")
        enemy = make_unit(101, 9001, "敌", team=1, vigour=200)
        engine = make_engine([unit, dragon], [enemy])
        handler = REGISTRY[7238]
        handler.on_battle_enter(engine, unit)
        self.assertIn("龙尊觉醒", unit.flags)
        handler.on_big_round_start(engine, unit, 1)
        self.assertTrue(unit.has_status("抢占先机"))
        handler.on_after_cast(engine, unit, True, [])
        self.assertLessEqual(enemy.hp, enemy.hp_max)

    def test_7744_blast_form_spec(self):
        unit = make_unit(1, 7744, "灵初敖九")
        engine = make_engine([unit], [])
        handler = REGISTRY[7744]
        handler.on_battle_enter(engine, unit)
        self.assertGreaterEqual(unit.hp_max, unit.base_hp_max)
        self.assertEqual(handler.get_skill_spec(engine, unit, True).mult_pct, 400.0)
        unit.flags.add("爆破形态")
        self.assertEqual(handler.get_skill_spec(engine, unit, True).mult_pct, 800.0)

    def test_5503_segments_and_authority(self):
        unit = make_unit(1, 5503, "神运光次")
        dragon = make_unit(2, 9001, "龙尊友军")
        enemy = make_unit(101, 9001, "敌", team=1)
        engine = make_engine([unit, dragon], [enemy])
        handler = REGISTRY[5503]
        handler.on_battle_enter(engine, unit)
        spec = handler.get_skill_spec(engine, unit, True)
        self.assertEqual(spec.segments, 4)
        self.assertEqual(spec.mult_pct, 75.0)
        handler.on_after_hit(engine, unit, enemy, type("H", (), {"died": True})(), True)
        self.assertLessEqual(engine.souls[1].points, 0)

    def test_5993_resonance_soul_spend(self):
        unit = make_unit(1, 5993, "神运钻石黛安娜")
        ally = make_unit(2, 9001, "神速友", team=0, role="神速")
        enemy = make_unit(101, 9001, "敌", team=1)
        engine = make_engine([unit, ally], [enemy])
        handler = REGISTRY[5993]
        handler.on_battle_enter(engine, unit)
        engine._last_soul_spent = 4
        handler.on_resonance(engine, unit)
        self.assertGreaterEqual(ally.vigour, 100)
        self.assertIn("通灵形态", unit.flags)

    def test_7250_crime_soul_destroy_followup(self):
        """7250 天刑罪裁皮肤：权能大回合初+3罪裁灵力，攻击后目标存活消耗1点
        造成自身200%双攻最大值毁灭伤害（04词条定义表）。"""
        unit = make_unit(1, 7250, "千愫结缘·双生", atk=100_000.0)
        enemy = make_unit(101, 9001, "敌", team=1, hp=10_000_000.0)
        engine = make_engine([unit], [enemy])
        handler = REGISTRY[7250]
        handler.on_battle_enter(engine, unit)
        unit.flags.add("龙尊权能")
        handler.on_big_round_start(engine, unit, 1)
        self.assertEqual(unit.skill_budgets["p22_7238_souls"], 3)
        hit_res = HitResult("a", "b", 200.0, kind=DamageKind.ATTACK)
        handler.on_after_hit(engine, unit, enemy, hit_res, False)
        self.assertEqual(unit.skill_budgets["p22_7238_souls"], 2)
        self.assertEqual(enemy.hp, 9_800_000.0)  # 200% * 100,000
        # 目标已死亡时不消耗、不触发
        enemy.hp = 0.0
        handler.on_after_hit(engine, unit, enemy, hit_res, False)
        self.assertEqual(unit.skill_budgets["p22_7238_souls"], 2)
        self.assertEqual(enemy.hp, 0.0)

    def test_7250_crime_soul_is_direct_destruction(self):
        unit = make_unit(1, 7250, "千愫结缘·双生", atk=100_000.0)
        enemy = make_unit(101, 9001, "敌", team=1, hp=10_000_000.0)
        enemy.flags.add("非直接伤害归零")
        engine = make_engine([unit], [enemy])
        handler = REGISTRY[7250]
        handler.on_battle_enter(engine, unit)
        unit.flags.add("龙尊权能")
        handler.on_big_round_start(engine, unit, 1)
        handler.on_after_hit(engine, unit, enemy,
                             HitResult("a", "b", 200.0, kind=DamageKind.ATTACK), False)
        self.assertEqual(enemy.hp, 9_800_000.0)


if __name__ == "__main__":
    unittest.main()

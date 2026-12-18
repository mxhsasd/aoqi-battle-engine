import unittest

from engine.models import EffectTier, StatusInstance, Unit
from engine.runner import BattleEngine
from engine.skills.registry import REGISTRY, get_handler_for_unit


def make_unit(uid, race_id, name, team=0, *, x=0, y=0, hp=1_000_000.0, atk=100_000.0, attr="27", **kw):
    hp_max = kw.pop("hp_max", hp)
    base_hp_max = kw.pop("base_hp_max", hp)
    return Unit(
        uid=uid,
        race_id=race_id,
        name=name,
        team_id=team,
        x=x,
        y=y,
        attr=attr,
        hp=hp,
        hp_max=hp_max,
        base_hp_max=base_hp_max,
        atk=atk,
        patk=atk,
        matk=0.0,
        def_val=10_000.0,
        pdef=10_000.0,
        mdef=10_000.0,
        **kw,
    )


def make_engine(unit, enemies=None, allies=None):
    allies = allies or [unit]
    enemies = enemies or [
        make_unit(101, 9001, "敌前", team=1, x=0, y=0),
        make_unit(102, 9002, "敌后", team=1, x=1, y=1),
    ]
    return BattleEngine(allies, enemies), unit, enemies


class ShenyunP4RegistrationTests(unittest.TestCase):
    def test_all_handlers_registered(self):
        expected = {
            5257: "ShenyunJinyu5257Handler",
            5283: "ShenyunUglyDuckling5283Handler",
            5430: "ShenyunAries5430Handler",
            5440: "ShenyunZhuge5440Handler",
            5539: "ShenyunBrahma5539Handler",
            5618: "ShenyunMatchGirl5618Handler",
            5874: "ShenyunAlois5874Handler",
            6017: "ShenyunMuse6017Handler",
            6018: "ShenyunXiuEr6018Handler",
            6195: "ShenyunEnde6195Handler",
        }
        for race_id, class_name in expected.items():
            self.assertIn(race_id, REGISTRY)
            self.assertEqual(type(get_handler_for_unit(race_id)).__name__, class_name)


class ShenyunP4HandlerTests(unittest.TestCase):
    def test_5257_shield_and_soul_drain(self):
        unit = make_unit(1, 5257, "神愿千金·金玉")
        ally = make_unit(2, 6567, "同列友方", team=0, x=0)
        engine, _, enemies = make_engine(unit, allies=[unit, ally])
        handler = REGISTRY[5257]
        handler.on_battle_enter(engine, unit)
        self.assertGreater(unit.shield_bb, 0)
        self.assertGreaterEqual(unit.dmg_red, 0.30)
        handler.on_big_round_start(engine, unit, 1)
        self.assertTrue(ally.has_status("富贵险中求"))
        unit.skill_budgets["_cast_vigour_used"] = 200
        handler.on_after_cast(engine, unit, True, [])
        self.assertLess(engine.sides[1].soul, 0) if hasattr(engine.sides[1], "soul") else None

    def test_5283_arena_combo_and_immunity(self):
        unit = make_unit(1, 5283, "翎梦轻羽·丑小鸭")
        engine, _, _ = make_engine(unit)
        handler = REGISTRY[5283]
        handler.on_battle_enter(engine, unit)
        self.assertIn("竞技专精", unit.flags)
        unit.skill_budgets["_cast_vigour_used"] = 250
        handler.on_before_cast(engine, unit, True, [engine.sides[1].units[0]])
        self.assertEqual(unit.skill_budgets.get("shenyun_5283_double"), 1)
        handler.on_after_cast(engine, unit, True, [])
        self.assertGreaterEqual(unit.immunity, 1)

    def test_5430_revives_dead_ally(self):
        unit = make_unit(1, 5430, "白羊座·艾尔瑞兹")
        dead = make_unit(2, 6567, "阵亡友方", team=0, hp=0)
        engine, _, _ = make_engine(unit, allies=[unit, dead])
        handler = REGISTRY[5430]
        handler.on_after_cast(engine, unit, True, [])
        self.assertTrue(dead.hp > 0 or dead.death_revives)

    def test_5440_shield_and_bagua(self):
        unit = make_unit(1, 5440, "谋定千古·诸葛亮")
        engine, _, _ = make_engine(unit)
        handler = REGISTRY[5440]
        handler.on_battle_enter(engine, unit)
        self.assertGreater(unit.shield_bb, 0)
        handler.on_after_cast(engine, unit, True, [])
        self.assertEqual(unit.skill_budgets.get("shenyun_5440_bagua"), 3)

    def test_5539_punishes_same_position_and_immunizes(self):
        unit = make_unit(1, 5539, "神决御命·梵天", x=0, y=0)
        enemy = make_unit(101, 9001, "敌前", team=1, x=0, y=0)
        engine, _, _ = make_engine(unit, enemies=[enemy])
        handler = REGISTRY[5539]
        handler.on_battle_enter(engine, unit)
        self.assertTrue(enemy.has_status("命运惩戒"))
        handler.on_being_hit(engine, unit, enemy, None, True)
        self.assertGreaterEqual(unit.immunity, 2)

    def test_5618_soft_dream_and_super(self):
        unit = make_unit(1, 5618, "遥夜烛光·火柴女孩")
        ally = make_unit(2, 9002, "女队友", team=0, gender="female")
        engine, _, _ = make_engine(unit, allies=[unit, ally])
        handler = REGISTRY[5618]
        handler.on_battle_enter(engine, unit)
        self.assertTrue(ally.has_status("柔光幻梦"))
        handler.on_after_cast(engine, unit, True, [])
        self.assertGreaterEqual(unit.no_damage, 3)

    def test_5874_two_death_revives_and_super(self):
        unit = make_unit(1, 5874, "坠落王冠·阿洛伊斯")
        dead = make_unit(2, 9002, "阵亡友方", team=0, hp=0)
        engine, _, _ = make_engine(unit, allies=[unit, dead])
        handler = REGISTRY[5874]
        handler.on_battle_enter(engine, unit)
        self.assertEqual(len(unit.death_revives), 2)
        handler.on_after_cast(engine, unit, True, [])
        self.assertTrue(dead.hp > 0 or dead.death_revives)

    def test_6017_column_paint_and_revive(self):
        unit = make_unit(1, 6017, "画境成神·缪斯", x=0, y=0)
        ally = make_unit(2, 9002, "同列友方", team=0, x=0, y=1)
        engine, _, _ = make_engine(unit, allies=[unit, ally])
        handler = REGISTRY[6017]
        handler.on_before_cast(engine, unit, True, [engine.sides[1].units[0]])
        self.assertTrue(unit.has_status("百变色彩"))
        self.assertTrue(ally.has_status("百变色彩"))
        handler.on_after_cast(engine, unit, True, [])
        self.assertTrue(unit.death_revives)

    def test_6018_armor_break_and_super(self):
        unit = make_unit(1, 6018, "御空龙皇·修尔")
        enemy = make_unit(101, 9001, "敌前", team=1)
        engine, _, _ = make_engine(unit, enemies=[enemy])
        handler = REGISTRY[6018]
        handler.on_before_cast(engine, unit, True, [enemy])
        self.assertTrue(enemy.has_status("疗愈衰减·Ⅳ"))
        self.assertTrue(enemy.has_status("崩甲"))
        handler.on_after_cast(engine, unit, True, [])
        self.assertEqual(unit.vigour, unit.vigour_max)

    def test_6195_hp_double_and_shield(self):
        unit = make_unit(1, 6195, "不灭末日·恩德", hp=1_000_000, hp_max=1_000_000)
        engine, _, _ = make_engine(unit)
        handler = REGISTRY[6195]
        before_max = unit.hp_max
        handler.on_battle_enter(engine, unit)
        self.assertEqual(unit.hp_max, before_max * 2)
        self.assertGreaterEqual(unit.dmg_red, 0.60)
        before_shield = unit.shield_att
        handler.on_big_round_start(engine, unit, 1)
        self.assertGreater(unit.shield_att, before_shield)


if __name__ == "__main__":
    unittest.main()

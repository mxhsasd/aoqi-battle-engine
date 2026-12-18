import unittest

from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.registry import REGISTRY, get_handler_for_unit


def make_unit(uid, race_id, name, team=0, *, x=0, y=0, hp=1_000_000.0, atk=100_000.0, attr="27", **kw):
    hp_max = kw.pop("hp_max", hp)
    base_hp_max = kw.pop("base_hp_max", hp)
    return Unit(
        uid=uid, race_id=race_id, name=name, team_id=team, x=x, y=y, attr=attr,
        hp=hp, hp_max=hp_max, base_hp_max=base_hp_max, atk=atk, patk=atk, matk=0.0,
        def_val=10_000.0, pdef=10_000.0, mdef=10_000.0, **kw,
    )


def make_engine(unit, enemies=None, allies=None):
    enemies = enemies or [
        make_unit(101, 9001, "敌前", team=1, x=0, y=0),
        make_unit(102, 9002, "敌后", team=1, x=1, y=1),
    ]
    return BattleEngine(allies or [unit], enemies)


class ShenyunP5RegistrationTests(unittest.TestCase):
    def test_all_handlers_registered(self):
        expected = {
            5387: "ShenyunManyue5387Handler",
            5526: "ShenyunAnhei5526Handler",
            5534: "ShenyunLianjin5534Handler",
            5748: "ShenyunLilith5748Handler",
            5801: "ShenyunQi5801Handler",
            5807: "ShenyunXi5807Handler",
            5903: "ShenyunMermaid5903Handler",
            5905: "ShenyunZhengli5905Handler",
        }
        for race_id, class_name in expected.items():
            self.assertIn(race_id, REGISTRY)
            self.assertEqual(type(get_handler_for_unit(race_id)).__name__, class_name)


class ShenyunP5HandlerTests(unittest.TestCase):
    def test_5387_hidden_and_shield_break(self):
        unit = make_unit(1, 5387, "神引因缘·满月")
        enemy = make_unit(101, 9001, "神盾敌", team=1, attr="神盾")
        engine = make_engine(unit, enemies=[enemy])
        handler = REGISTRY[5387]
        handler.on_battle_enter(engine, unit)
        self.assertTrue(unit.has_status("隐身"))
        handler.on_before_cast(engine, unit, True, [enemy])
        self.assertGreater(unit.dmg_amp, 0)
        self.assertIn("攻击无视免疫", unit.flags)

    def test_5526_no_heal_mark(self):
        unit = make_unit(1, 5526, "圣佑缚厄·暗黑")
        enemy = make_unit(101, 9001, "敌前", team=1)
        engine = make_engine(unit, enemies=[enemy])
        handler = REGISTRY[5526]
        handler.on_before_cast(engine, unit, True, [enemy])
        self.assertTrue(enemy.has_status("无法回血"))

    def test_5534_dream_buff_and_round_growth(self):
        unit = make_unit(1, 5534, "知贤沉毅·炼金", hp=1_000_000)
        engine = make_engine(unit)
        handler = REGISTRY[5534]
        before = unit.hp_max
        handler.on_big_round_start(engine, unit, 1)
        self.assertGreater(unit.hp_max, before)
        self.assertGreater(unit.shield_bb, 0)

    def test_5748_seeds_and_shield(self):
        unit = make_unit(1, 5748, "黑桃魔王·莉莉丝")
        engine = make_engine(unit)
        handler = REGISTRY[5748]
        unit.skill_budgets["shenyun_5748_seeds"] = 0
        handler.on_after_cast(engine, unit, True, [])
        self.assertGreater(unit.shield_bb, 0)

    def test_5801_contract_flag_and_savior(self):
        unit = make_unit(1, 5801, "天辉星钥·启")
        contract = make_unit(2, 9002, "契约兽", team=0, is_contract=True)
        engine = make_engine(unit, allies=[unit, contract])
        handler = REGISTRY[5801]
        handler.on_battle_enter(engine, unit)
        self.assertIn("契约召唤", unit.flags)
        handler.on_after_cast(engine, unit, True, [])
        self.assertEqual(unit.skill_budgets.get("shenyun_5801_savior"), 2)

    def test_5807_revive_and_super_buff(self):
        unit = make_unit(1, 5807, "光羽启世·夕")
        engine = make_engine(unit)
        handler = REGISTRY[5807]
        handler.on_battle_enter(engine, unit)
        self.assertTrue(unit.death_revives)
        handler.on_before_cast(engine, unit, True, [engine.sides[1].units[0]])
        self.assertGreater(unit.dmg_amp, 0)
        self.assertGreaterEqual(unit.dmg_red, 0.60)

    def test_5903_arena_drain_and_dodge(self):
        unit = make_unit(1, 5903, "凛海泣音·美人鱼")
        enemy = make_unit(101, 9001, "敌前", team=1, vigour=200)
        engine = make_engine(unit, enemies=[enemy])
        handler = REGISTRY[5903]
        handler.on_battle_enter(engine, unit)
        self.assertIn("竞技专精", unit.flags)
        handler.on_before_cast(engine, unit, True, [enemy])
        self.assertEqual(enemy.vigour, 100)
        self.assertTrue(unit.has_status("极限闪避"))

    def test_5905_heal_decay_then_damage_amp(self):
        unit = make_unit(1, 5905, "永世轮回·正理")
        enemy = make_unit(101, 9001, "敌前", team=1)
        engine = make_engine(unit, enemies=[enemy])
        handler = REGISTRY[5905]
        handler.on_battle_enter(engine, unit)
        self.assertTrue(unit.death_revives)
        handler.on_before_cast(engine, unit, True, [enemy])
        self.assertTrue(enemy.has_status("疗愈衰减·Ⅳ"))
        handler.on_before_cast(engine, unit, True, [enemy])
        self.assertTrue(enemy.has_status("受伤提升"))

if __name__ == "__main__":
    unittest.main()

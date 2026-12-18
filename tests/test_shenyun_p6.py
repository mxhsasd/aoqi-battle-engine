import unittest

from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.registry import REGISTRY, get_handler_for_unit
from engine.soul import SoulState, get_resonance_rule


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
    return BattleEngine(
        allies or [unit], enemies,
        soul0=SoulState(0, get_resonance_rule(220483)),
        soul1=SoulState(1, get_resonance_rule(220489)),
    )


class ShenyunP6RegistrationTests(unittest.TestCase):
    def test_all_handlers_registered(self):
        expected = {
            5914: "ShenyunYueying5914Handler",
            5923: "ShenyunElizabeth5923Handler",
            5930: "ShenyunScorpio5930Handler",
            5966: "ShenyunQinglong5966Handler",
            5967: "ShenyunSagittarius5967Handler",
            5974: "ShenyunPandora5974Handler",
            6049: "ShenyunGabriel6049Handler",
            6225: "ShenyunXuanwu6225Handler",
        }
        for race_id, class_name in expected.items():
            self.assertIn(race_id, REGISTRY)
            self.assertEqual(type(get_handler_for_unit(race_id)).__name__, class_name)


class ShenyunP6HandlerTests(unittest.TestCase):
    def test_5914_contract_stacks(self):
        unit = make_unit(1, 5914, "影寂极夜·月影王")
        contract = make_unit(2, 9002, "契约兽", team=0, is_contract=True)
        engine = make_engine(unit, allies=[unit, contract])
        handler = REGISTRY[5914]
        handler.on_battle_enter(engine, unit)
        handler.on_after_cast(engine, unit, False, [])
        self.assertEqual(unit.skill_budgets.get("shenyun_5914_stacks"), 1)
        self.assertGreaterEqual(unit.dodge_rate, 0.60)

    def test_5923_decay_and_revive(self):
        unit = make_unit(1, 5923, "拾光流年·伊丽莎白")
        ally = make_unit(2, 6236, "神运王者修尔", team=0, x=1, y=0)
        enemy = make_unit(101, 9001, "敌前", team=1)
        engine = make_engine(unit, enemies=[enemy], allies=[unit, ally])
        handler = REGISTRY[5923]
        handler.on_battle_enter(engine, unit)
        self.assertTrue(ally.death_revives)
        handler.on_before_cast(engine, unit, False, [enemy])
        self.assertTrue(enemy.has_status("疗愈衰减·Ⅳ"))

    def test_5930_hunt_revives(self):
        unit = make_unit(1, 5930, "天蝎座·丝可碧")
        engine = make_engine(unit)
        handler = REGISTRY[5930]
        handler.on_battle_enter(engine, unit)
        self.assertIn("狩猎专精", unit.flags)
        self.assertEqual(len(unit.death_revives), 2)
        self.assertTrue(unit.has_status("蚀骨还魂"))

    def test_5966_after_cast_soul_and_last_enemies(self):
        unit = make_unit(1, 5966, "玄冥影逆·青龙")
        enemy = make_unit(101, 9001, "敌前", team=1, y=0)
        last = make_unit(102, 9002, "敌后", team=1, y=3)
        engine = make_engine(unit, enemies=[enemy, last])
        handler = REGISTRY[5966]
        before = engine.souls[unit.team_id].points
        handler.on_after_cast(engine, unit, False, [])
        self.assertEqual(engine.souls[unit.team_id].points, before + 2)
        self.assertTrue(last.has_status("额外伤害·Ⅱ"))

    def test_5967_hunt_stun_and_extra(self):
        unit = make_unit(1, 5967, "射手座·塞吉塔")
        enemy = make_unit(101, 9001, "敌前", team=1)
        engine = make_engine(unit, enemies=[enemy])
        handler = REGISTRY[5967]
        handler.on_battle_enter(engine, unit)
        handler.on_after_cast(engine, unit, False, [])
        self.assertTrue(enemy.has_status("眩晕"))
        self.assertTrue(enemy.has_status("毁灭伤害·Ⅱ"))

    def test_5974_front_guard_buff(self):
        unit = make_unit(1, 5974, "梦蝶初绽·潘多拉", x=1, y=2)
        guard = make_unit(2, 9002, "神盾前排", team=0, x=1, y=1, attr="神盾")
        ares = make_unit(3, 9003, "神运王者阿瑞斯", team=0, x=0, y=0)
        engine = make_engine(unit, allies=[unit, guard, ares])
        handler = REGISTRY[5974]
        handler.on_battle_enter(engine, unit)
        self.assertGreater(unit.dmg_amp, 0)
        self.assertGreaterEqual(ares.dmg_red, 0.60)
        self.assertTrue(unit.has_status("抢占先机"))

    def test_6049_hp_double_and_shield(self):
        unit = make_unit(1, 6049, "神谕圣女·伽百璃")
        ally = make_unit(2, 9002, "友方", team=0, x=1, y=0)
        engine = make_engine(unit, allies=[unit, ally])
        handler = REGISTRY[6049]
        before = unit.hp_max
        handler.on_battle_enter(engine, unit)
        self.assertEqual(unit.hp_max, before * 2)
        handler.on_after_cast(engine, unit, False, [])
        self.assertTrue(ally.death_revives or ally.hp > 0)

    def test_6225_shield_and_revives(self):
        unit = make_unit(1, 6225, "玄天铁甲·玄武", attr="神盾")
        ally = make_unit(2, 9002, "神盾友方", team=0, x=1, y=0, attr="神盾")
        enemy = make_unit(101, 9001, "敌前", team=1)
        engine = make_engine(unit, enemies=[enemy], allies=[unit, ally])
        handler = REGISTRY[6225]
        handler.on_battle_enter(engine, unit)
        self.assertGreaterEqual(unit.block_rate, 0.60)
        handler.on_after_cast(engine, unit, False, [])
        self.assertEqual(len(unit.death_revives), 3)


if __name__ == "__main__":
    unittest.main()

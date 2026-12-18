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
        hp=hp, hp_max=hp_max, base_hp_max=base_hp_max, atk=atk, patk=atk, matk=atk,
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


class ShenyunP7RegistrationTests(unittest.TestCase):
    def test_all_handlers_registered(self):
        expected = {
            5389: "ShenyunSnowQueen5389Handler",
            5395: "ShenyunMixixi5395Handler",
            5516: "ShenyunNuwa5516Handler",
            5524: "ShenyunJiujiu5524Handler",
            5794: "ShenyunAishi5794Handler",
            5873: "ShenyunLibra5873Handler",
            6222: "ShenyunGuangyao6222Handler",
            6260: "ShenyunEmperor6260Handler",
        }
        for race_id, class_name in expected.items():
            self.assertIn(race_id, REGISTRY)
            self.assertEqual(type(get_handler_for_unit(race_id)).__name__, class_name)


class ShenyunP7HandlerTests(unittest.TestCase):
    def test_5389_after_cast_buff(self):
        unit = make_unit(1, 5389, "魔镜媚影·白雪皇后")
        engine = make_engine(unit)
        handler = REGISTRY[5389]
        handler.on_battle_enter(engine, unit)
        handler.on_after_cast(engine, unit, False, [])
        self.assertTrue(unit.has_status("连击"))
        self.assertTrue(unit.has_status("免疫"))

    def test_5395_first_cast_support(self):
        unit = make_unit(1, 5395, "光年信使·蜜西西")
        ally = make_unit(2, 9002, "友方", team=0, x=1, y=0)
        engine = make_engine(unit, allies=[unit, ally])
        handler = REGISTRY[5395]
        handler.on_battle_enter(engine, unit)
        handler.on_after_cast(engine, unit, False, [])
        self.assertTrue(unit.has_status("连击"))
        self.assertTrue(unit.death_revives or ally.death_revives)

    def test_5516_combo_and_kill_reset(self):
        unit = make_unit(1, 5516, "仙荒地皇·女娲")
        enemy = make_unit(101, 9001, "敌前", team=1)
        engine = make_engine(unit, enemies=[enemy])
        handler = REGISTRY[5516]
        handler.on_battle_enter(engine, unit)
        handler.on_after_cast(engine, unit, False, [])
        self.assertTrue(unit.has_status("二段连击"))
        enemy.hp = 0
        handler.on_after_hit(engine, unit, enemy, None, False)
        self.assertEqual(unit.vigour, unit.vigour_max)

    def test_5524_element_combo(self):
        unit = make_unit(1, 5524, "阵法相生·九九", attr="神草")
        ally = make_unit(2, 9002, "神草友方", team=0, attr="神草")
        ally2 = make_unit(3, 9003, "神草友方2", team=0, attr="神草")
        engine = make_engine(unit, allies=[unit, ally, ally2])
        handler = REGISTRY[5524]
        handler.on_after_cast(engine, unit, False, [])
        self.assertTrue(unit.has_status("二段连击"))
        self.assertTrue(unit.has_status("连击"))

    def test_5794_before_cast_debuff(self):
        unit = make_unit(1, 5794, "冥羽终灭·艾希")
        enemy = make_unit(101, 9001, "神盾敌", team=1, attr="神盾")
        engine = make_engine(unit, enemies=[enemy])
        handler = REGISTRY[5794]
        handler.on_before_cast(engine, unit, False, [enemy])
        self.assertTrue(enemy.has_status("疗愈衰减·Ⅳ"))
        self.assertGreater(unit.dmg_amp, 0)

    def test_5873_hunt_revives(self):
        unit = make_unit(1, 5873, "天秤座·丽布娜")
        ally = make_unit(2, 9002, "友方", team=0, x=1, y=0)
        engine = make_engine(unit, allies=[unit, ally])
        handler = REGISTRY[5873]
        handler.on_battle_enter(engine, unit)
        handler.on_before_cast(engine, unit, False, [])
        self.assertTrue(unit.death_revives)
        self.assertTrue(ally.death_revives)

    def test_6222_double_hp_and_power(self):
        unit = make_unit(1, 6222, "御金耀世·光耀圣龙", attr="神盾")
        engine = make_engine(unit)
        handler = REGISTRY[6222]
        before = unit.hp_max
        handler.on_battle_enter(engine, unit)
        self.assertEqual(unit.hp_max, before * 2)
        handler.on_after_cast(engine, unit, False, [])
        self.assertTrue(unit.has_status("光耀之力"))

    def test_6260_flags_and_revive(self):
        unit = make_unit(1, 6260, "寒星骁骥·帝释天")
        engine = make_engine(unit)
        handler = REGISTRY[6260]
        handler.on_battle_enter(engine, unit)
        self.assertIn("圣王力量", unit.flags)
        self.assertTrue(unit.death_revives)
        self.assertGreaterEqual(unit.dmg_red, 0.60)


if __name__ == "__main__":
    unittest.main()

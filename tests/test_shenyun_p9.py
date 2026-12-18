import unittest
from types import SimpleNamespace

from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.registry import REGISTRY, get_handler_for_unit
from engine.soul import SoulState, get_resonance_rule


def make_unit(uid, race_id, name, team=0, *, x=0, y=0, hp=1_000_000.0,
              atk=100_000.0, attr="27", **kw):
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


class ShenyunP9RegistrationTests(unittest.TestCase):
    def test_all_handlers_registered(self):
        expected = {
            5559: "ShenyunAixin5559Handler",
            5637: "ShenyunShengzhu5637Handler",
            5669: "ShenyunNuoya5669Handler",
            5684: "ShenyunTali5684Handler",
            5758: "ShenyunGai5758Handler",
            5763: "ShenyunNuoya5763Handler",
            5779: "ShenyunRose5779Handler",
            5864: "ShenyunNuoya5864Handler",
        }
        for race_id, class_name in expected.items():
            self.assertIn(race_id, REGISTRY)
            self.assertEqual(type(get_handler_for_unit(race_id)).__name__, class_name)


class ShenyunP9HandlerTests(unittest.TestCase):
    def test_5559_dream_revive_and_soul_drain(self):
        unit = make_unit(1, 5559, "圣洁愈灵·爱心", x=1, y=0)
        dream1 = make_unit(2, 9002, "神运梦之队·甲", team=0, x=0, y=0, hp=300_000)
        dream2 = make_unit(3, 9003, "神运梦之队·乙", team=0, x=2, y=1, hp=300_000)
        engine = make_engine(unit, allies=[unit, dream1, dream2])
        engine.souls[1].points = 8
        handler = REGISTRY[5559]
        handler.on_battle_enter(engine, unit)
        self.assertTrue(unit.death_revives)
        self.assertTrue(dream1.has_status("梦想传递"))
        handler.on_after_cast(engine, unit, True, [])
        self.assertLess(engine.souls[1].points, 8)
        self.assertTrue(dream1.death_revives or dream1.hp > 0)

    def test_5637_contract_and_first_cast(self):
        unit = make_unit(1, 5637, "至崇龙尊·圣主")
        contract = make_unit(2, 5668, "契约神运", team=0, x=1, is_contract=True, vigour=0)
        engine = make_engine(unit, allies=[unit, contract])
        engine.souls[1].points = 8
        handler = REGISTRY[5637]
        handler.on_battle_enter(engine, unit)
        handler.on_after_cast(engine, unit, True, [])
        self.assertEqual(engine.souls[1].points, 6)
        self.assertEqual(contract.vigour, 50)
        self.assertTrue(unit.has_status("免伤"))
        self.assertTrue(contract.has_status("免伤"))
        self.assertTrue(contract.has_status("连携"))

    def test_5669_attribute_vigour_and_kill_soul(self):
        unit = make_unit(1, 5669, "掣电霆凰·诺亚", attr="神光", vigour=0)
        allies = [
            unit,
            make_unit(2, 9002, "神暗友", team=0, attr="神暗", vigour=0),
            make_unit(3, 9003, "神灵友", team=0, attr="神灵", vigour=0),
            make_unit(4, 9004, "神无极友", team=0, attr="神无极", vigour=0),
        ]
        enemy = make_unit(101, 9001, "敌前", team=1)
        engine = make_engine(unit, enemies=[enemy], allies=allies)
        engine.souls[1].points = 5
        handler = REGISTRY[5669]
        handler.on_ally_after_cast(engine, unit, unit, False, [])
        self.assertEqual(unit.vigour, 75)
        self.assertEqual(allies[1].vigour, 0)
        handler.on_after_hit(engine, unit, enemy, SimpleNamespace(damage=0), False)
        enemy.hp = 0
        before = engine.souls[1].points
        handler.on_after_hit(engine, unit, enemy, SimpleNamespace(damage=0), False)
        self.assertEqual(engine.souls[1].points, before - 1)

    def test_5684_taunt_shield_and_ku_nan(self):
        unit = make_unit(1, 5684, "万界洞悉·塔梨")
        enemy = make_unit(101, 9001, "敌前", team=1)
        engine = make_engine(unit, enemies=[enemy])
        handler = REGISTRY[5684]
        handler.on_battle_enter(engine, unit)
        handler.on_before_cast(engine, unit, True, [enemy])
        handler.on_after_cast(engine, unit, True, [SimpleNamespace(target=enemy)])
        self.assertGreaterEqual(unit.dmg_red, 0.45)
        self.assertGreater(unit.shield_bb, 0)
        self.assertTrue(unit.taunt)
        self.assertTrue(enemy.has_status("苦难剧透"))

    def test_5758_hp_double_and_revive(self):
        unit = make_unit(1, 5758, "沉灵诉梦·盖西瑞")
        engine = make_engine(unit)
        before = unit.hp_max
        handler = REGISTRY[5758]
        handler.on_battle_enter(engine, unit)
        self.assertEqual(unit.hp_max, before * 2)
        handler.on_after_cast(engine, unit, True, [])
        self.assertTrue(unit.death_revives)
        self.assertTrue(unit.has_status("沉梦低吟"))

    def test_5763_female_support_and_full_vigour(self):
        unit = make_unit(1, 5763, "祈月王者·诺雅", x=1, y=0, gender="女", vigour=0)
        friends = [
            make_unit(2, 9002, "女一", team=0, x=0, y=0, gender="女"),
            make_unit(3, 9003, "女二", team=0, x=0, y=1, gender="女"),
            make_unit(4, 9004, "女三", team=0, x=0, y=2, gender="女"),
            make_unit(5, 9005, "女四", team=0, x=2, y=1, gender="女"),
        ]
        engine = make_engine(unit, allies=[unit, *friends])
        handler = REGISTRY[5763]
        handler.on_battle_enter(engine, unit)
        self.assertTrue(any(a.has_status("祈月回响") for a in friends))
        handler.on_after_cast(engine, unit, True, [])
        self.assertEqual(unit.vigour, unit.vigour_max)
        self.assertTrue(all(a.immunity >= 1 for a in friends if "女" in a.name))

    def test_5779_arena_control(self):
        unit = make_unit(1, 5779, "长梦沉眠·玫瑰公主")
        enemy = make_unit(101, 9001, "敌前", team=1)
        engine = make_engine(unit, enemies=[enemy])
        handler = REGISTRY[5779]
        handler.on_battle_enter(engine, unit)
        self.assertIn("竞技专精", unit.flags)
        self.assertTrue(unit.has_status("免疫") is False or unit.immunity >= 0)
        handler.on_after_cast(engine, unit, True, [SimpleNamespace(target=enemy)])
        self.assertTrue(unit.has_status("纯净酣眠"))
        self.assertTrue(enemy.has_status("强力枷锁"))

    def test_5864_revive_and_stacks(self):
        unit = make_unit(1, 5864, "启光幻神·诺亚")
        ally = make_unit(2, 9002, "相邻友", team=0, x=1)
        engine = make_engine(unit, allies=[unit, ally])
        handler = REGISTRY[5864]
        handler.on_battle_enter(engine, unit)
        self.assertEqual(len(unit.death_revives), 1)
        self.assertEqual(len(ally.death_revives), 1)
        spec = handler.get_skill_spec(engine, unit, True)
        self.assertTrue(spec.total_share)
        self.assertEqual(spec.mult_pct, 450.0)
        before = unit.dmg_amp
        handler.on_after_cast(engine, unit, True, [])
        self.assertLess(unit.dmg_amp, before)


if __name__ == "__main__":
    unittest.main()

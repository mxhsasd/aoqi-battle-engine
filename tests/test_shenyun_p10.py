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


class ShenyunP10RegistrationTests(unittest.TestCase):
    def test_all_handlers_registered(self):
        expected = {
            5882: "ShenyunHuanyue5882Handler",
            5886: "ShenyunKala5886Handler",
            5931: "ShenyunLonghuang5931Handler",
            5986: "ShenyunLucyfa5986Handler",
            6013: "ShenyunLongzun6013Handler",
            6198: "ShenyunNuoya6198Handler",
            6312: "ShenyunDishitian6312Handler",
            6330: "ShenyunAiling6330Handler",
        }
        for race_id, class_name in expected.items():
            self.assertIn(race_id, REGISTRY)
            self.assertEqual(type(get_handler_for_unit(race_id)).__name__, class_name)


class ShenyunP10HandlerTests(unittest.TestCase):
    def test_5882_mark_and_combo(self):
        unit = make_unit(1, 5882, "幻月花庭·诺雅", x=0, y=0, attr="神幻")
        ally = make_unit(2, 9002, "神幻友", team=0, x=1, y=0, attr="神幻", vigour=40)
        enemy = make_unit(101, 9001, "敌前", team=1, x=0, y=0, attr="神火")
        engine = make_engine(unit, [enemy], [unit, ally])
        handler = REGISTRY[5882]
        handler.on_battle_enter(engine, unit)
        handler.on_after_cast(engine, unit, True, [])
        self.assertTrue(ally.combo_ready)
        handler.on_being_hit(engine, unit, enemy, SimpleNamespace(countered=False), False)
        self.assertTrue(enemy.has_status("幻月印记"))
        unit.vigour = 0
        handler.on_after_cast(engine, unit, True, [])
        self.assertGreaterEqual(ally.vigour, 40)

    def test_5886_carnival_drain(self):
        unit = make_unit(1, 5886, "万圣绮夜·卡拉", attr="神幻")
        allies = [unit] + [
            make_unit(i, 9000 + i, "神幻友", team=0, attr="神幻", x=i, y=0)
            for i in (2, 3)
        ]
        enemy = make_unit(101, 9001, "敌前", team=1, x=0, y=0, vigour=100)
        engine = make_engine(unit, [enemy], allies)
        engine.souls[1].points = 8
        handler = REGISTRY[5886]
        handler.on_battle_enter(engine, unit)
        self.assertEqual(enemy.vigour, 65)
        handler.on_after_cast(engine, unit, True, [])
        self.assertTrue(unit.death_revives)
        self.assertTrue(unit.has_status("迷幻舞会"))
        handler.on_big_round_start(engine, unit, 1)
        self.assertLess(engine.souls[1].points, 8)

    def test_5931_multi_hit_and_stealth(self):
        unit = make_unit(1, 5931, "圣元龙皇·诺亚")
        enemy1 = make_unit(101, 9001, "敌前", team=1, x=0, y=0)
        enemy2 = make_unit(102, 9002, "敌后", team=1, x=1, y=0)
        engine = make_engine(unit, [enemy1, enemy2])
        handler = REGISTRY[5931]
        spec = handler.get_skill_spec(engine, unit, True)
        self.assertEqual(spec.segments, 3)
        self.assertEqual(len(handler.select_targets(engine, unit, True, spec, engine.sides[1])), 2)
        engine.souls[1].points = 8
        handler.on_after_cast(engine, unit, True, [SimpleNamespace(died=True)])
        self.assertEqual(engine.souls[1].points, 5)
        handler.on_being_hit(engine, unit, enemy1, SimpleNamespace(), False)
        self.assertTrue(unit.has_status("隐身"))

    def test_5986_stun_and_debuff(self):
        unit = make_unit(1, 5986, "血咒堕天·路西法", attr="神火")
        allies = [unit] + [
            make_unit(i, 9000 + i, "神火友", team=0, attr="神火", x=i, y=0)
            for i in (2, 3)
        ]
        enemy = make_unit(101, 9001, "敌前", team=1, x=0, y=0, block_rate=1.0, dodge_rate=1.0)
        engine = make_engine(unit, [enemy], allies)
        handler = REGISTRY[5986]
        handler.on_battle_enter(engine, unit)
        self.assertTrue(enemy.has_status("眩晕"))
        handler.on_before_cast(engine, unit, True, [enemy])
        self.assertLess(enemy.block_rate, 1.0)
        handler.on_after_cast(engine, unit, True, [SimpleNamespace(target=enemy)])
        self.assertEqual(enemy.status_stacks("眩晕"), 2)

    def test_6013_contract_and_extra_damage(self):
        unit = make_unit(1, 6013, "辉照璨金·龙尊")
        contract = make_unit(2, 9002, "龙尊契约", team=0, is_contract=True,
                             summoned_entered=False)
        contract.flags.add("龙尊权能")
        enemy = make_unit(101, 9001, "敌前", team=1, x=0, y=0)
        engine = make_engine(unit, [enemy], [unit, contract])
        handler = REGISTRY[6013]
        handler.on_battle_enter(engine, unit)
        self.assertTrue(contract.summoned_entered)
        self.assertTrue(unit.combo_ready)
        self.assertEqual(unit.no_damage, 1)
        self.assertIn("最速之矛", unit.flags)
        handler.on_after_cast(engine, unit, True, [SimpleNamespace(target=enemy)])
        self.assertTrue(enemy.has_status("额外伤害·Ⅱ"))

    def test_6198_immunity_and_death_trigger(self):
        unit = make_unit(1, 6198, "双生并耀·诺雅", attr="神幻")
        ally = make_unit(2, 9002, "神运神幻龙皇诺雅", team=0, attr="神幻", x=1, y=0)
        engine = make_engine(unit, allies=[unit, ally])
        handler = REGISTRY[6198]
        handler.on_battle_enter(engine, unit)
        handler.on_after_cast(engine, unit, True, [])
        self.assertGreaterEqual(unit.immunity, 1)
        self.assertGreaterEqual(ally.immunity, 1)
        handler.on_owner_death(engine, unit)
        self.assertTrue(ally.death_revives or ally.combo_ready)

    def test_6312_transform_and_full_vigour(self):
        unit = make_unit(1, 6312, "星极龙皇·帝释天", vigour=100)
        enemy = make_unit(101, 9001, "敌前", team=1, x=0, y=0, role="神攻")
        engine = make_engine(unit, [enemy])
        engine.souls[0].points = 8
        handler = REGISTRY[6312]
        handler.on_battle_enter(engine, unit)
        self.assertEqual(enemy.vigour, 30)
        handler.on_big_round_start(engine, unit, 1)
        self.assertEqual(engine.souls[0].points, 10)
        handler.on_before_cast(engine, unit, True, [enemy])
        handler.on_after_cast(engine, unit, True, [])
        self.assertIn("神运超神龙", unit.flags)
        self.assertEqual(unit.name, "神运超神龙")

    def test_6330_full_hp_boost_and_resonance(self):
        unit = make_unit(1, 6330, "并灵誓约·爱灵")
        enemy = make_unit(101, 9001, "满血敌", team=1, x=0, y=0)
        engine = make_engine(unit, [enemy])
        handler = REGISTRY[6330]
        before_amp, before_pierce = unit.dmg_amp, unit.pierce_rate
        handler.on_before_cast(engine, unit, False, [enemy])
        self.assertGreater(unit.dmg_amp, before_amp)
        handler.on_after_cast(engine, unit, False, [])
        self.assertAlmostEqual(unit.dmg_amp, before_amp)
        unit.hp = unit.hp_max * 0.2
        unit.statuses.append(SimpleNamespace(name="眩晕"))
        handler.on_resonance(engine, unit)
        self.assertEqual(unit.hp, unit.hp_max)
        self.assertIn("通灵形态", unit.flags)


if __name__ == "__main__":
    unittest.main()

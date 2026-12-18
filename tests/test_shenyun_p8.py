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


class ShenyunP8RegistrationTests(unittest.TestCase):
    def test_all_handlers_registered(self):
        expected = {
            5261: "ShenyunCapricorn5261Handler",
            5297: "ShenyunYinzhi5297Handler",
            5317: "ShenyunYixiduo5317Handler",
            5431: "ShenyunPinocchio5431Handler",
            5443: "ShenyunLongyan5443Handler",
            5461: "ShenyunXiaYin5461Handler",
            5466: "ShenyunWangzhe5466Handler",
            5555: "ShenyunChaoneng5555Handler",
        }
        for race_id, class_name in expected.items():
            self.assertIn(race_id, REGISTRY)
            self.assertEqual(type(get_handler_for_unit(race_id)).__name__, class_name)


class ShenyunP8HandlerTests(unittest.TestCase):
    def test_5261_behind_vigour(self):
        unit = make_unit(1, 5261, "摩羯座·卡帕莉娅", x=1, y=0)
        behind = make_unit(2, 9002, "后排友方", team=0, x=1, y=1, vigour=0)
        engine = make_engine(unit, allies=[unit, behind])
        handler = REGISTRY[5261]
        before = behind.vigour
        handler.on_after_cast(engine, unit, False, [])
        self.assertGreater(behind.vigour, before)
        self.assertTrue(unit.has_status("连击"))

    def test_5297_taunt_and_reduction(self):
        unit = make_unit(1, 5297, "乐律之神·音织")
        engine = make_engine(unit)
        handler = REGISTRY[5297]
        handler.on_battle_enter(engine, unit)
        self.assertTrue(unit.has_status("嘲讽"))
        self.assertGreaterEqual(unit.dmg_red, 0.45)

    def test_5317_super_combo_and_contract(self):
        unit = make_unit(1, 5317, "玄黑之子·伊西多")
        contract = make_unit(2, 9002, "契约兽", team=0, is_contract=True)
        enemy = make_unit(101, 9001, "敌前", team=1)
        engine = make_engine(unit, enemies=[enemy], allies=[unit, contract])
        handler = REGISTRY[5317]
        handler.on_after_cast(engine, unit, True, [])
        self.assertTrue(unit.has_status("连击"))
        handler.on_after_cast(engine, unit, True, [])
        self.assertTrue(contract.has_status("连携"))

    def test_5431_arena_nose(self):
        unit = make_unit(1, 5431, "虚言偶影·匹诺曹")
        enemy = make_unit(101, 9001, "敌前", team=1)
        engine = make_engine(unit, enemies=[enemy])
        handler = REGISTRY[5431]
        handler.on_battle_enter(engine, unit)
        handler.on_before_cast(engine, unit, False, [enemy])
        self.assertTrue(unit.has_status("谎言鼻尖"))
        self.assertGreater(unit.dmg_amp, 0)

    def test_5443_hp_double_and_lock(self):
        unit = make_unit(1, 5443, "烬狮王者·龙炎")
        enemy = make_unit(101, 9001, "敌前", team=1)
        engine = make_engine(unit, enemies=[enemy])
        handler = REGISTRY[5443]
        before = unit.hp_max
        handler.on_battle_enter(engine, unit)
        self.assertEqual(unit.hp_max, before * 2)
        handler.on_after_cast(engine, unit, False, [type("R", (), {"target": enemy})()])
        self.assertTrue(enemy.has_status("强力枷锁"))

    def test_5461_contract_revive(self):
        unit = make_unit(1, 5461, "曦日希望·夏因")
        contract = make_unit(2, 9002, "契约兽", team=0, is_contract=True, hp=0)
        engine = make_engine(unit, allies=[unit, contract])
        handler = REGISTRY[5461]
        handler.on_battle_enter(engine, unit)
        handler.on_after_cast(engine, unit, False, [])
        self.assertTrue(contract.hp > 0 or contract.death_revives)

    def test_5466_round_formations(self):
        unit = make_unit(1, 5466, "无罪冠冕·王者", summoned_entered=True)
        ally = make_unit(2, 9002, "友方", team=0, x=1, y=0, summoned_entered=True)
        engine = make_engine(unit, allies=[unit, ally])
        handler = REGISTRY[5466]
        handler.on_battle_enter(engine, unit)
        handler.on_big_round_start(engine, unit, 1)
        self.assertTrue(unit.has_status("凡骨化灵"))
        handler.on_after_cast(engine, unit, False, [])
        self.assertTrue(unit.death_revives)

    def test_5555_dream_and_combo(self):
        unit = make_unit(1, 5555, "超凡傲宇·超能")
        dream = make_unit(2, 9002, "神运梦之队", team=0, x=1, y=0)
        engine = make_engine(unit, allies=[unit, dream])
        handler = REGISTRY[5555]
        handler.on_battle_enter(engine, unit)
        self.assertIn("梦想无限·超能", unit.flags)
        handler.on_after_cast(engine, unit, False, [])
        self.assertTrue(unit.has_status("连击"))


if __name__ == "__main__":
    unittest.main()

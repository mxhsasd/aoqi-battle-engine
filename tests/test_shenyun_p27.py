import unittest
from types import SimpleNamespace

from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.registry import REGISTRY
from engine.soul import SoulState, get_resonance_rule


def make_unit(uid, race_id, name, team=0, *, x=0, y=0, hp=1_000_000.0,
              atk=100_000.0, attr="神光", role="", alive=True, **kw):
    kw.setdefault("summoned_entered", True)
    unit = Unit(
        uid=uid, race_id=race_id, name=name, team_id=team, x=x, y=y,
        hp=hp, hp_max=kw.pop("hp_max", hp), base_hp_max=kw.pop("base_hp_max", hp),
        atk=atk, patk=atk, matk=atk, pdef=10_000.0, mdef=10_000.0,
        attr=attr, role=role, **kw,
    )
    if not alive:
        unit.hp = 0
    return unit


def make_engine(units, enemies):
    return BattleEngine(
        units, enemies,
        soul0=SoulState(0, get_resonance_rule(220483)),
        soul1=SoulState(1, get_resonance_rule(220489)),
    )


class ShenyunP27Tests(unittest.TestCase):
    def test_batch_forms_registered(self):
        for pid in (5262, 5263, 5284):
            self.assertIn(pid, REGISTRY)
        for pid in (6576, 6577, 6580, 6584, 6587, 6592, 6599, 6670, 6677,
                    7166, 7611):
            self.assertIn(pid, REGISTRY)

    def test_5262_entry_layers_and_void(self):
        unit = make_unit(1, 5262, "不朽天命·我自不休")
        soul_owner = make_unit(101, 9001, "敌通灵师", team=1, role="神通灵师")
        engine = make_engine([unit], [soul_owner])
        engine.souls[1].owner_uid = soul_owner.uid
        handler = REGISTRY[5262]
        handler.on_battle_enter(engine, unit)
        self.assertEqual(len(unit.death_revives), 3)
        self.assertIn("命运维度·空", unit.flags)
        handler.on_big_round_start(engine, unit, 1)
        self.assertTrue(soul_owner.has_status("命运渺远"))

    def test_5262_super_grants_combo_and_vigour(self):
        unit = make_unit(1, 5262, "不朽天命·我自不休")
        target = make_unit(101, 9001, "敌", team=1)
        engine = make_engine([unit], [target])
        REGISTRY[5262].on_after_cast(engine, unit, True, [])
        self.assertTrue(unit.combo_ready)
        self.assertEqual(unit.vigour, 130)

    def test_5262_no_soul_revives_dead_ally(self):
        unit = make_unit(1, 5262, "不朽天命·我自不休")
        dead = make_unit(2, 9002, "死友", x=1, alive=False, hp=0, hp_max=100_000.0)
        engine = make_engine([unit, dead], [make_unit(101, 9001, "敌", team=1)])
        handler = REGISTRY[5262]
        handler.on_battle_enter(engine, unit)
        handler.on_owner_death(engine, unit)
        self.assertEqual(len(dead.death_revives), 1)

    def test_6576_entry_flags(self):
        unit = make_unit(1, 6576, "无尽天命·我自不休")
        engine = make_engine([unit], [make_unit(101, 9001, "敌", team=1)])
        REGISTRY[6576].on_battle_enter(engine, unit)
        self.assertIn("灵初被动", unit.flags)
        self.assertIn("龙尊觉醒", unit.flags)
        self.assertIn("气运纵横", unit.flags)
        self.assertAlmostEqual(unit.dmg_red, 0.3)
        self.assertAlmostEqual(unit.atk_boost, 0.5)

    def test_6576_super_shields_balance_owner(self):
        unit = make_unit(1, 6576, "无尽天命·我自不休")
        owner = make_unit(2, 9002, "神盾灵", x=1, role="神盾")
        engine = make_engine([unit, owner], [make_unit(101, 9001, "敌", team=1)])
        engine.souls[0].owner_uid = owner.uid
        REGISTRY[6576].on_after_cast(engine, unit, True, [])
        self.assertGreater(owner.shield_att, 0.0)

    def test_6576_super_boosts_attack_owner(self):
        unit = make_unit(1, 6576, "无尽天命·我自不休")
        owner = make_unit(2, 9002, "神攻灵", x=1, role="神攻")
        engine = make_engine([unit, owner], [make_unit(101, 9001, "敌", team=1)])
        engine.souls[0].owner_uid = owner.uid
        REGISTRY[6576].on_after_cast(engine, unit, True, [])
        self.assertTrue(owner.has_status("全伤提升"))

    def test_6576_super_counter_attr(self):
        unit = make_unit(1, 6576, "无尽天命·我自不休", attr="神光")
        target = make_unit(101, 9001, "敌", team=1, attr="神火")
        engine = make_engine([unit], [target])
        unit.flags.add("龙尊权能")
        handler = REGISTRY[6576]
        handler.on_before_cast(engine, unit, True, [target])
        self.assertEqual(unit.attr, "神水")


if __name__ == "__main__":
    unittest.main()

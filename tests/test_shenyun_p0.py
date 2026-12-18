import random
import types
import unittest

from engine.damage import strike
from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.registry import REGISTRY, get_handler_for_unit


def make_unit(uid: int, race_id: int, name: str, team: int = 0, *, x=0, y=0,
              hp=1_000_000.0, atk=100_000.0, **kw) -> Unit:
    return Unit(
        uid=uid,
        race_id=race_id,
        name=name,
        team_id=team,
        x=x,
        y=y,
        hp=hp,
        hp_max=hp,
        base_hp_max=hp,
        atk=atk,
        patk=atk,
        matk=0.0,
        def_val=10_000.0,
        pdef=10_000.0,
        mdef=10_000.0,
        **kw,
    )


def hit(target: Unit):
    return types.SimpleNamespace(target_uid=target.uid, target_team=target.team_id)


class ShenyunP0RegistrationTests(unittest.TestCase):
    def test_p0_races_are_registered(self):
        self.assertIn(5322, REGISTRY)
        self.assertIn(6274, REGISTRY)
        self.assertEqual(type(get_handler_for_unit(5322)).__name__, "FeinanaShenyunHandler")
        self.assertEqual(type(get_handler_for_unit(6274)).__name__, "XingjiangShenyunHandler")


class FeinanaShenyunTests(unittest.TestCase):
    def _engine(self):
        fei = make_unit(1, 5322, "紫晖圣女·菲娜娜")
        e1 = make_unit(2, 9001, "敌1", team=1, x=2, y=0)
        e2 = make_unit(3, 9002, "敌2", team=1, x=1, y=0)
        e3 = make_unit(4, 9003, "敌3", team=1, x=1, y=1)
        return BattleEngine([fei], [e1, e2, e3]), fei, [e1, e2, e3]

    def test_super_targets_front_of_each_row(self):
        engine, fei, enemies = self._engine()
        handler = REGISTRY[5322]
        targets = handler.select_targets(engine, fei, True, handler.get_skill_spec(engine, fei, True), engine.sides[1])
        self.assertEqual([t.uid for t in targets], [3, 4])

    def test_200_vigour_applies_no_revive_and_133pct_heal_decay(self):
        engine, fei, enemies = self._engine()
        handler = REGISTRY[5322]
        fei.skill_budgets["_cast_vigour_used"] = 200
        handler.on_before_cast(engine, fei, True, enemies)
        self.assertTrue(enemies[0].has_status("无法复活"))
        decay = next(s for s in enemies[0].statuses if s.name == "疗愈衰减")
        self.assertEqual(decay.value, 1.33)
        self.assertEqual(decay.source_base_hp, fei.base_hp_max)
        handler.on_after_cast(engine, fei, True, [hit(t) for t in enemies])
        self.assertFalse(enemies[0].has_status("无法复活"))
        self.assertTrue(enemies[0].has_status("疗愈衰减"))

    def test_250_vigour_marks_attack_as_ignoring_protection(self):
        engine, fei, enemies = self._engine()
        handler = REGISTRY[5322]
        fei.skill_budgets["_cast_vigour_used"] = 250
        target = enemies[0]
        target.no_damage = 1
        target.shield_att = 2_000_000.0
        target.shield_bb = 2_000_000.0
        target.dodge_rate = 1.0
        handler.on_before_cast(engine, fei, True, [target])
        result = strike(fei, target, 100.0, rng=random.Random(1), force_dodge=True)
        self.assertFalse(result.dodged)
        self.assertFalse(result.immune)
        self.assertGreater(result.to_hp, 0)
        self.assertEqual(result.absorbed_att, 0)
        handler.on_after_cast(engine, fei, True, [hit(target)])
        self.assertNotIn("无视保命", fei.flags)


class XingjiangShenyunTests(unittest.TestCase):
    def _engine(self):
        xj = make_unit(1, 6274, "璨境星冕·星绛", fight_power=1000,
                       skill_ids={"normal": 106274, "super": 206274})
        a2 = make_unit(2, 9001, "友2", x=1, y=0)
        a3 = make_unit(3, 9002, "友3", x=2, y=1)
        e1 = make_unit(4, 9003, "敌前", team=1, x=0, y=0)
        e2 = make_unit(5, 9004, "敌中", team=1, x=1, y=0)
        e3 = make_unit(6, 9005, "敌后", team=1, x=2, y=1)
        return BattleEngine([xj, a2, a3], [e1, e2, e3]), xj, a2, a3, e1, e2, e3

    def test_enter_transforms_front_and_last_allies_and_enemies(self):
        engine, xj, a2, a3, e1, e2, e3 = self._engine()
        engine._phase_battle_enter()
        self.assertTrue(xj.has_status("璨境星象·福"))
        self.assertEqual(a3.race_id, 6274)
        self.assertTrue(a3.has_status("璨境星象·福"))
        self.assertEqual(e1.race_id, 713)
        self.assertEqual(e1.name, "小天")
        self.assertTrue(e1.has_status("璨境星象·祸"))
        self.assertEqual(e3.race_id, 713)
        self.assertEqual(e2.race_id, 9004)
        self.assertEqual(xj.no_damage, 1)

    def test_super_grants_pierce_drains_soul_and_restores_vigour_at_250(self):
        engine, xj, *_ = self._engine()
        handler = REGISTRY[6274]
        xj.skill_budgets["_cast_vigour_used"] = 250
        handler.on_before_cast(engine, xj, True, [])
        self.assertEqual(xj.pierce_rate, 1.20)
        rec = []
        engine.add_soul = lambda tid, delta, reason="": rec.append((tid, delta))
        handler.on_after_cast(engine, xj, True, [])
        self.assertIn((1, -3), rec)
        self.assertEqual(xj.vigour, xj.vigour_max)
        self.assertTrue(xj.combo_ready)

    def test_forms_restore_after_one_full_turn(self):
        engine, xj, a2, a3, e1, e2, e3 = self._engine()
        engine._phase_battle_enter()
        handler = REGISTRY[6274]
        handler.on_full_turn_end(engine, xj, 0)
        self.assertEqual(a3.race_id, 9002)
        self.assertFalse(a3.has_status("璨境星象·福"))
        handler.on_full_turn_end(engine, xj, 1)
        self.assertEqual(e1.race_id, 9003)
        self.assertFalse(e1.has_status("璨境星象·祸"))


if __name__ == "__main__":
    unittest.main()

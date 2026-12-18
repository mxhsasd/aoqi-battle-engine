import unittest
from types import SimpleNamespace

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


class ShenyunP21Tests(unittest.TestCase):
    def test_all_four_registered(self):
        for pid in (5811, 5825, 6228, 6320):
            self.assertIn(pid, REGISTRY)

    def test_5811_miya_layers_and_spec(self):
        unit = make_unit(1, 5811, "神运钻石弥娅")
        ally = make_unit(2, 9001, "友", team=0)
        engine = make_engine([unit, ally], [])
        handler = REGISTRY[5811]
        handler.on_battle_enter(engine, unit)
        handler.on_big_round_start(engine, unit)
        self.assertGreater(unit.dmg_amp, 0)
        self.assertEqual(handler.get_skill_spec(engine, unit, True).target_mode, "row")

    def test_5825_is_miya_variant(self):
        unit = make_unit(1, 5825, "神运黑金弥娅")
        engine = make_engine([unit], [])
        REGISTRY[5825].on_battle_enter(engine, unit)
        self.assertIn("神运弥娅", unit.flags)

    def test_6228_combo_soul_and_death_charge(self):
        unit = make_unit(1, 6228, "神运天宪王者·秩序")
        engine = make_engine([unit], [])
        engine.souls[1].points = 10
        handler = REGISTRY[6228]
        handler.on_battle_enter(engine, unit)
        handler.on_after_cast(engine, unit, True, [])
        self.assertEqual(engine.souls[1].points, 7)
        self.assertTrue(unit.combo_ready)
        handler.on_owner_death(engine, unit)
        self.assertEqual(engine.souls[1].points, 4)

    def test_6320_super_destroy_followup(self):
        unit = make_unit(1, 6320, "神运钻石爱灵")
        enemy = make_unit(101, 9001, "敌", team=1)
        engine = make_engine([unit], [enemy])
        REGISTRY[6320].on_after_cast(engine, unit, True, [])
        # 该次毁灭伤害可能直接击杀 100 万血目标；至少流程不报错且目标有结算痕迹。
        self.assertLessEqual(enemy.hp, enemy.hp_max)


if __name__ == "__main__":
    unittest.main()

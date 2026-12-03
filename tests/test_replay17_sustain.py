import unittest

from engine.models import EffectTier, StatusInstance, Unit
from engine.runner import BattleEngine
from engine.skills.registry import get_handler_for_unit


class Replay17SustainTests(unittest.TestCase):
    def test_bogaqiu_full_turn_heal_can_revive_dead_ally(self):
        bogaqiu = Unit(
            uid=1, race_id=6764, name="薄伽丘", team_id=1, x=0, y=0,
            hp=1_000_000, hp_max=1_000_000, base_hp_max=1_000_000,
        )
        bogaqiu.statuses.append(StatusInstance("骸笔成界"))
        dead_ally = Unit(
            uid=2, race_id=9001, name="阵亡队友", team_id=1, x=0, y=1,
            hp=0, hp_max=2_000_000, base_hp_max=2_000_000,
        )
        living_ally = Unit(
            uid=3, race_id=9002, name="存活队友", team_id=1, x=0, y=2,
            hp=1_000_000, hp_max=1_000_000, base_hp_max=1_000_000,
        )
        engine = BattleEngine([Unit(4, 9003, "对手", 0, 0, 0)], [bogaqiu, dead_ally, living_ally])

        get_handler_for_unit(6764, bogaqiu.name).on_full_turn_end(engine, bogaqiu, ended_team_id=0)

        self.assertEqual(dead_ally.hp, 300_000)
        self.assertEqual(living_ally.hp, 1_000_000)

    def test_yi_enters_with_one_base_death_revive(self):
        yi = Unit(
            uid=1, race_id=7546, name="圣意解神·亦", team_id=0, x=0, y=0,
            hp=1_000_000, hp_max=1_000_000, base_hp_max=1_000_000,
        )
        enemy = Unit(2, 9001, "对手", 1, 0, 0)
        engine = BattleEngine([yi], [enemy])

        get_handler_for_unit(7546, yi.name).on_battle_enter(engine, yi)

        self.assertEqual(len(yi.death_revives), 1)
        self.assertEqual(yi.death_revives[0].pct, 0.50)

    def test_marked_super_grants_controller_revive_and_one_lingli(self):
        controller = Unit(1, 7546, "解神", 0, 0, 0, base_hp_max=1_000_000)
        attacker = Unit(2, 9001, "标记者", 1, 0, 0)
        controller.statuses.append(StatusInstance("解神掌控", source_unit_id=1))
        attacker.statuses.append(StatusInstance("解神印记", source_unit_id=1))
        engine = BattleEngine([controller], [attacker])
        engine._phase_battle_enter()

        from engine.skills.core_pets import jieshen_before_marked_super
        jieshen_before_marked_super(engine, attacker)

        self.assertEqual(controller.skill_budgets["jieshen_lingli"], 1)
        self.assertEqual([charge.pct for charge in controller.death_revives], [0.50, 1.0])

    def test_marked_death_grants_two_lingli_and_turn_end_applies_next_cast_confusion(self):
        controller = Unit(1, 7546, "解神", 0, 0, 0, vigour=0)
        controller.statuses.append(StatusInstance("解神掌控", source_unit_id=1))
        marked = Unit(2, 9001, "标记者", 1, 0, 0, hp=0)
        marked.statuses.append(StatusInstance("解神印记", source_unit_id=1))
        ally = Unit(3, 9002, "队友", 1, 0, 1, resist_point=0)
        engine = BattleEngine([controller], [marked, ally])
        engine._phase_battle_enter()

        engine._handle_true_deaths([marked])
        self.assertEqual(controller.skill_budgets["jieshen_lingli"], 2)
        self.assertEqual([charge.pct for charge in controller.death_revives], [0.50, 1.0])

        engine._settle_jieshen_lingli(team_id=0)
        self.assertEqual(controller.skill_budgets["jieshen_lingli"], 0)
        self.assertEqual(engine._jieshen_confuse_pending, {1})
        engine._execute_cast(ally, fbs=False, pr=1)

        self.assertFalse(engine._jieshen_confuse_pending)
        self.assertTrue(any(hit.target_uid == ally.uid for step in engine.log.steps for hit in step.hits))


if __name__ == "__main__":
    unittest.main()

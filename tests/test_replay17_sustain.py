import unittest

from engine.models import ReviveCharge, StatusInstance, Unit
from engine.replay_compare import simulated_actions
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

    def test_bogaqiu_heals_before_the_enemy_turn_status_ticks(self):
        for fresh, second_hp in ((False, 300_000), (True, 600_000)):
            with self.subTest(fresh=fresh):
                opponent = Unit(1, 9000, "对手", 0, 0, 0)
                bogaqiu = Unit(2, 6764, "薄伽丘", 1, 0, 0, base_hp_max=1_000_000)
                ally = Unit(3, 9001, "队友", 1, 0, 1, hp=0, hp_max=2_000_000)
                engine = BattleEngine([opponent], [bogaqiu, ally])
                bogaqiu.add_status(StatusInstance(
                    "骸笔成界", remaining_turns=1, timing_unit="enemy_pr",
                    just_applied_this_turn=fresh,
                ))

                engine._complete_full_turn(0, opponent, opponent.uid)
                self.assertEqual(ally.hp, 300_000)
                self.assertEqual(bogaqiu.has_status("骸笔成界"), fresh)
                engine._complete_full_turn(1, bogaqiu, bogaqiu.uid)
                self.assertEqual(ally.hp, 300_000)
                engine._complete_full_turn(0, opponent, opponent.uid)
                self.assertEqual(ally.hp, second_hp)
                self.assertFalse(bogaqiu.has_status("骸笔成界"))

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

    def test_marked_revive_is_not_a_kill_and_grants_no_lingli_or_confusion(self):
        # 口径收紧：仅打出复生（hr.revived）不算击杀，解神不应获得灵力、
        # 不应降敌魂、不应触发下次出手迷惑。真正击杀另见 test_marked_enemy_kill_grants_two_lingli。
        controller = Unit(1, 7546, "解神", 0, 0, 0, vigour=0, atk=1_000_000)
        controller.statuses.append(StatusInstance("解神掌控", source_unit_id=1))
        marked = Unit(2, 9001, "标记者", 1, 0, 0, hp=10_000, hp_max=10_000)
        marked.statuses.append(StatusInstance("解神印记", source_unit_id=1))
        marked.death_revives.append(ReviveCharge("死亡复生", source_base_hp=100_000))
        other_controller = Unit(4, 7545, "另一位解神", 0, 0, 1)
        other_controller.statuses.append(StatusInstance("解神掌控", source_unit_id=4))
        marked.statuses.append(StatusInstance("解神印记", source_unit_id=4))
        ally = Unit(3, 9002, "队友", 1, 0, 1, resist_point=0, combo_reserve=1)
        engine = BattleEngine([controller, other_controller], [marked, ally])
        engine._phase_battle_enter()

        engine._run_full_turn(0, controller)
        self.assertTrue(engine.log.steps[-1].hits[0].revived)
        self.assertFalse(marked.first_death_paid)
        # 复生不计击杀：无灵力、无额外复生、无迷惑待结算。
        self.assertEqual(controller.skill_budgets.get("jieshen_lingli", 0), 0)
        self.assertEqual([charge.pct for charge in controller.death_revives], [0.50])
        self.assertNotIn("jieshen_lingli", other_controller.skill_budgets)
        self.assertFalse(engine._jieshen_confuse_pending)

        engine._run_full_turn(1, ally)
        self.assertFalse(engine._jieshen_confuse_pending)
        self.assertFalse(ally.has_status("灵力迷惑"))

    def test_marked_unit_defeating_itself_grants_only_marked_super_reward(self):
        controller = Unit(1, 7546, "解神", 0, 0, 0)
        controller.statuses.append(StatusInstance("解神掌控", source_unit_id=1))
        marked = Unit(2, 9001, "标记者", 1, 0, 0, hp=10_000, hp_max=10_000,
                      resist_point=0, vigour=100, atk=1_000_000)
        marked.statuses.append(StatusInstance("解神印记", source_unit_id=1))
        engine = BattleEngine([controller], [marked])
        engine._phase_battle_enter()
        engine._jieshen_confuse_pending.add(1)

        engine._run_full_turn(1, marked)

        self.assertTrue(marked.first_death_paid)
        self.assertEqual(controller.skill_budgets["jieshen_lingli"], 1)
        self.assertFalse(engine._jieshen_confuse_pending)

    def test_marked_enemy_kill_grants_two_lingli(self):
        controller = Unit(1, 7546, "解神", 0, 0, 0, vigour=0, atk=1_000_000)
        controller.statuses.append(StatusInstance("解神掌控", source_unit_id=1))
        marked = Unit(2, 9001, "标记者", 1, 0, 0, hp=10_000, hp_max=10_000)
        marked.statuses.append(StatusInstance("解神印记", source_unit_id=1))
        engine = BattleEngine([controller], [marked])
        engine._phase_battle_enter()

        engine._execute_cast(controller)

        self.assertTrue(marked.first_death_paid)
        self.assertEqual(controller.skill_budgets["jieshen_lingli"], 2)
        self.assertEqual([charge.pct for charge in controller.death_revives], [0.50, 1.0])

    def test_revived_unit_takes_its_remaining_slot_and_locked_action_is_counted(self):
        opponent = Unit(1, 9000, "对手", 0, 0, 1, hp=1_000_000, atk=100)
        bogaqiu = Unit(2, 6764, "薄伽丘", 1, 0, 0, base_hp_max=1_000_000, atk=100)
        bogaqiu.statuses.append(StatusInstance("骸笔成界"))
        revived = Unit(3, 9001, "待复活队友", 1, 0, 1, hp=0, hp_max=1_000_000, vigour=100)
        revived.skill_ids["super"] = 209001
        revived.statuses.append(StatusInstance("灵力枷锁", timing_unit="casts"))
        engine = BattleEngine([opponent], [bogaqiu, revived], team0_speed=2, team1_speed=1,
                              max_big_rounds=1, trace_states=True)

        log = engine.run()
        actions = simulated_actions(log)

        self.assertEqual([action["actor"] for action in actions], [[0, 1], [1, 2], [1, 3]])
        self.assertEqual(log.steps[0].state_after["1:3"]["hp"], 0)
        self.assertEqual(actions[0]["state_after"]["1:3"]["hp"], 300_000)
        self.assertEqual(actions[-1]["notes"], ["被控制跳过行动"])
        self.assertEqual(actions[-1]["skill_id"], 209001)
        self.assertEqual(actions[-1]["targets"], [])
        self.assertEqual(actions[-1]["state_after"]["1:3"]["vigour"], 100)

    def test_all_hidden_targets_keep_same_row_priority(self):
        attacker = Unit(1, 9000, "攻击者", 0, 0, 1)
        first = Unit(2, 9001, "首位", 1, 0, 0)
        same_row = Unit(3, 9002, "同排", 1, 0, 1)
        same_row.statuses.append(StatusInstance("隐身"))
        engine = BattleEngine([attacker], [first, same_row])
        side = engine.sides[1]

        self.assertIs(side.default_primary_target(attacker), first)
        first.statuses.append(StatusInstance("隐身"))
        self.assertIs(side.default_primary_target(attacker), same_row)


if __name__ == "__main__":
    unittest.main()

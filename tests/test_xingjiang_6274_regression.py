"""Regression coverage for the four open engine side of 6274's manual clauses.

These are local, deterministic checks of the engine contract, not official
replay sign-off.  They pin pierce duration/refresh, enemy-side soul drain and
the actual 250-vigour follow-up cast.
"""

import random

import unittest

from engine.runner import BattleEngine
from engine.soul import SoulState, get_resonance_rule
from tests.test_shenyun_p0 import make_unit


def make_duel(*, team=0, vigour=250, enemy_soul=8, pierce=0.35):
    """One Xingjiang against one durable target, placed on the requested side."""
    uid = 11 if team else 1
    foe_uid = 21 if team else 2
    xj = make_unit(
        uid, 6274, "璨境星冕·星绛", team=team,
        hp=10_000_000.0, atk=100_000.0, fight_power=1000,
        skill_ids={"normal": 106274, "super": 206274}, vigour=vigour,
    )
    xj.pierce_rate = pierce
    foe = make_unit(
        foe_uid, 9001, "靶", team=1 - team,
        hp=20_000_000.0, atk=1_000.0,
    )
    rule = get_resonance_rule(220489)
    souls = [
        SoulState(0, rule, owner_uid=10),
        SoulState(1, rule, owner_uid=20),
    ]
    souls[1 - team].points = enemy_soul
    sides = ([foe], [xj]) if team else ([xj], [foe])
    engine = BattleEngine(
        *sides, soul0=souls[0], soul1=souls[1], rng=random.Random(1),
    )
    engine.current_big_round = 1
    return engine, xj, foe, souls


def _entry_duel(order="xj-first", ally_fight_power=5000):
    """Two-slot side with the ally at the back slot, plus two enemy slots."""
    xj = make_unit(
        1, 6274, "璨境星冕·星绛", team=0, x=0, y=0, fight_power=1000,
        skill_ids={"normal": 106274, "super": 206274},
    )
    ally = make_unit(
        2, 9001, "后排友方", team=0, x=1, y=0,
        fight_power=ally_fight_power,
    )
    e_front = make_unit(4, 9003, "敌方前排", team=1, x=0, y=0)
    e_back = make_unit(5, 9004, "敌方后排", team=1, x=1, y=0)
    team = [xj, ally] if order == "xj-first" else [ally, xj]
    engine = BattleEngine(team, [e_front, e_back], rng=random.Random(1))
    engine._phase_battle_enter()
    return xj, ally, e_front, e_back


class XingjiangRegressionTests(unittest.TestCase):
    def test_pierce_gain_starts_before_first_super_and_lasts_two_big_rounds(self):
        engine, xj, _foe, _souls = make_duel(vigour=150)
        engine._run_full_turn(0, xj)

        self.assertEqual(len(engine.log.steps), 1)
        self.assertTrue(engine.log.steps[0].is_super)
        self.assertEqual(engine.log.steps[0].skill_id, 206274)
        self.assertAlmostEqual(xj.pierce_rate, 1.55)
        self.assertEqual(xj.skill_budgets["xingjiang_pierce_turns"], 2)
        self.assertIn("xingjiang_pierce_active", xj.flags)

        # The casting round and the following big round are covered.  At the start
        # of the second following round the temporary +1.20 is removed.
        engine._phase_big_round_start(2)
        self.assertAlmostEqual(xj.pierce_rate, 1.55)
        self.assertEqual(xj.skill_budgets["xingjiang_pierce_turns"], 1)
        self.assertIn("xingjiang_pierce_active", xj.flags)

        engine._phase_big_round_start(3)
        self.assertAlmostEqual(xj.pierce_rate, 0.35)
        self.assertNotIn("xingjiang_pierce_turns", xj.skill_budgets)
        self.assertNotIn("xingjiang_pierce_active", xj.flags)


    def test_repeated_super_refreshes_window_but_never_stacks_pierce(self):
        engine, xj, _foe, _souls = make_duel(vigour=250)
        engine._run_full_turn(0, xj)
        # The 250-vigour super itself is followed by a combo super: two hooks.
        self.assertEqual(len(engine.log.steps), 2)
        self.assertAlmostEqual(xj.pierce_rate, 1.55)
        self.assertEqual(xj.skill_budgets["xingjiang_pierce_turns"], 2)

        engine._phase_big_round_start(2)
        self.assertEqual(xj.skill_budgets["xingjiang_pierce_turns"], 1)
        self.assertIn("xingjiang_pierce_active", xj.flags)

        # Recharge and cast again during the still-active second round.  This
        # refreshes the budget, rather than adding another +1.20 or expiring on
        # the old schedule.
        engine.current_big_round = 2
        xj.vigour = 250
        engine._run_full_turn(0, xj)
        self.assertEqual(len(engine.log.steps), 4)
        self.assertAlmostEqual(xj.pierce_rate, 1.55)
        self.assertEqual(xj.skill_budgets["xingjiang_pierce_turns"], 2)
        self.assertIn("xingjiang_pierce_active", xj.flags)

        engine._phase_big_round_start(3)
        self.assertAlmostEqual(xj.pierce_rate, 1.55)
        self.assertEqual(xj.skill_budgets["xingjiang_pierce_turns"], 1)
        engine._phase_big_round_start(4)
        self.assertAlmostEqual(xj.pierce_rate, 0.35)
        self.assertNotIn("xingjiang_pierce_turns", xj.skill_budgets)
        self.assertNotIn("xingjiang_pierce_active", xj.flags)


    def test_normal_cast_grants_no_pierce_no_soul_drain_and_no_combo(self):
        engine, xj, _foe, souls = make_duel(vigour=50)
        engine._run_full_turn(0, xj)

        self.assertEqual(len(engine.log.steps), 1)
        self.assertTrue(not engine.log.steps[0].is_super)
        self.assertEqual(engine.log.steps[0].skill_id, 106274)
        self.assertAlmostEqual(xj.pierce_rate, 0.35)
        self.assertNotIn("xingjiang_pierce_turns", xj.skill_budgets)
        self.assertNotIn("xingjiang_pierce_active", xj.flags)
        self.assertEqual(souls[1].points, 8)
        self.assertTrue(not xj.combo_ready and not engine._combo_queue)


    def test_super_drains_enemy_only_on_either_side_and_clamps_at_zero(self):
        for team in (0, 1):
            engine, xj, _foe, souls = make_duel(
                team=team, vigour=150, enemy_soul=2,
            )
            enemy = souls[1 - team]
            engine._run_full_turn(team, xj)

            self.assertEqual(len(engine.log.steps), 1)
            self.assertTrue(engine.log.steps[0].is_super)
            self.assertEqual(engine.log.steps[0].team_id, team)
            self.assertEqual(enemy.points, 0)
            self.assertEqual(enemy.log, [f"T{1 - team} 魂 2->0 (-3: {xj.name}超杀降魂)"])


    def test_super_at_250_gets_real_combo_cast_and_each_cast_drains_three(self):
        engine, xj, _foe, souls = make_duel(team=0, vigour=250, enemy_soul=8)
        engine._run_full_turn(0, xj)

        self.assertEqual(len(engine.log.steps), 2)
        first, second = engine.log.steps
        self.assertEqual((first.actor_uid, second.actor_uid), (xj.uid, xj.uid))
        self.assertTrue(first.pr == second.pr == 1)
        self.assertTrue(first.is_super and second.is_super)
        self.assertTrue(first.skill_id == second.skill_id == 206274)
        self.assertTrue(first.hits and second.hits)
        self.assertGreater(second.hits[0].to_hp, 0)
        # Both real casts reduced 3; the follow-up does not refill vigour or grant
        # another combo (exactly two steps, not an unbounded chain).
        self.assertEqual(souls[1].points, 2)
        self.assertEqual(souls[1].log, [
            "T1 魂 8->5 (-3: 璨境星冕·星绛超杀降魂)",
            "T1 魂 5->2 (-3: 璨境星冕·星绛超杀降魂)",
        ])
        self.assertEqual(xj.vigour, 0)
        self.assertTrue(not xj.combo_ready and not engine._combo_queue)


    def test_below_250_super_still_drains_but_gets_no_refill_or_combo(self):
        for vigour in (150, 249):
            engine, xj, _foe, souls = make_duel(vigour=vigour, enemy_soul=8)
            engine._run_full_turn(0, xj)

            self.assertEqual(len(engine.log.steps), 1)
            self.assertTrue(engine.log.steps[0].is_super)
            self.assertEqual(xj.vigour, 0)
            self.assertTrue(not xj.combo_ready and not engine._combo_queue)
            self.assertEqual(souls[1].points, 5)


    def test_transformed_ally_gets_passive_once_without_releasing_blessing_again(self):
        for order in ("xj-first", "ally-first"):
            for power in (0, 1000, 5000):
                with self.subTest(order=order, power=power):
                    self._check_transformation(order, power)

    def _check_transformation(self, order, ally_fight_power):
        """Rear ally transformed during entry must behave the same in either order.

        In particular, its old fight_power must not make the newly transformed
        unit run the release branch a second time when the entry loop reaches it.
        """
        xj, ally, e_front, e_back = _entry_duel(order, ally_fight_power)

        self.assertEqual(ally.race_id, 6274)
        self.assertEqual(ally.name, xj.name)
        self.assertEqual(xj.no_damage, 1)
        self.assertEqual(ally.no_damage, 1)
        self.assertEqual(xj.skill_budgets["bumie_yinshen"], 1)
        self.assertEqual(ally.skill_budgets["bumie_yinshen"], 1)
        self.assertEqual([s.name for s in xj.statuses], ["璨境星象·福"])
        self.assertEqual([s.name for s in ally.statuses], ["璨境星象·福"])
        self.assertEqual(ally.statuses[0].source_unit_id, xj.uid)
        self.assertEqual([s.name for s in e_front.statuses], ["璨境星象·祸"])
        self.assertEqual([s.name for s in e_back.statuses], ["璨境星象·祸"])
        self.assertEqual(e_front.statuses[0].source_unit_id, xj.uid)
        self.assertEqual(e_back.statuses[0].source_unit_id, xj.uid)
        self.assertTrue(e_front.race_id == e_back.race_id == 713)


    def test_mutual_shenyun_keeps_blessings_but_suppresses_havoc_on_both_sides(self):
        xj0 = make_unit(
            1, 6274, "璨境星冕·星绛", team=0, x=0, y=0, fight_power=1000,
            skill_ids={"normal": 106274, "super": 206274},
        )
        ally0 = make_unit(2, 9001, "甲阵后排", team=0, x=1, y=0, fight_power=10)
        xj1 = make_unit(
            11, 6274, "璨境星冕·星绛", team=1, x=0, y=0, fight_power=1000,
            skill_ids={"normal": 106274, "super": 206274},
        )
        ally1 = make_unit(12, 9002, "乙阵后排", team=1, x=1, y=0, fight_power=10)
        engine = BattleEngine([xj0, ally0], [xj1, ally1], rng=random.Random(1))
        engine._phase_battle_enter()

        self.assertTrue(ally0.race_id == ally1.race_id == 6274)
        self.assertTrue(xj0.race_id == xj1.race_id == 6274)
        self.assertEqual([s.name for s in ally0.statuses], ["璨境星象·福"])
        self.assertEqual([s.name for s in ally1.statuses], ["璨境星象·福"])
        self.assertTrue(xj0.no_damage == xj1.no_damage == ally0.no_damage == ally1.no_damage == 1)
        for unit in (xj0, ally0, xj1, ally1):
            self.assertEqual(unit.name, "璨境星冕·星绛")
            self.assertTrue(not any(s.name == "璨境星象·祸" for s in unit.statuses))
        self.assertTrue(not any(
            s.name == "璨境星象·祸"
            for side in engine.sides.values() for unit in side.units for s in unit.statuses
        ))


if __name__ == "__main__":
    unittest.main()

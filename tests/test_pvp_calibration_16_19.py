import random
import unittest

from engine.data_loader import load_battle_from_replay
from engine.models import EffectTier, StatusInstance, Unit
from engine.replay_compare import simulated_actions
from engine.runner import BattleEngine


class PvpCalibration1619Tests(unittest.TestCase):
    def test_replay19_preemptive_turn_grants_official_two_soul(self):
        replay = load_battle_from_replay(r"F:\奥奇传说\replays\战斗回放19.json", 0)
        engine = BattleEngine(
            replay.team0_units,
            replay.team1_units,
            replay.soul0,
            replay.soul1,
            team0_speed=replay.team0_speed,
            team1_speed=replay.team1_speed,
            challenge=replay.challenge,
            rng=random.Random(42),
            trace_states=True,
            hero_skills=replay.hero_skills,
        )

        engine._phase_battle_enter()
        engine._phase_big_round_start(1)

        official_rl4 = replay.raw_br["fr"][0]["rl"][4]
        soul_change = official_rl4["prl"][0]["tn"]["rl"][0]
        self.assertEqual((soul_change["prob"], soul_change["vc"], soul_change["proa"]), (0, 2, 2))
        self.assertEqual(engine.souls[0].points, 2)
        self.assertIn("究回合末神无极+2魂", engine.souls[0].log[-1])

    def test_replay19_nuoya_cast_and_death_both_reduce_enemy_soul(self):
        replay = load_battle_from_replay(r"F:\奥奇传说\replays\战斗回放19.json", 0)
        engine = BattleEngine(
            replay.team0_units,
            replay.team1_units,
            replay.soul0,
            replay.soul1,
            team0_speed=replay.team0_speed,
            team1_speed=replay.team1_speed,
            challenge=replay.challenge,
            rng=random.Random(42),
            trace_states=True,
            hero_skills=replay.hero_skills,
        )

        log = engine.run()

        soul_log = engine.souls[0].log
        self.assertTrue(any("幻月绽星·诺雅出手后降魂" in entry for entry in soul_log))
        self.assertTrue(any("幻月绽星·诺雅受击后降魂" in entry for entry in soul_log))

    def test_replay19_full_team_death_stops_resonance_chain(self):
        replay = load_battle_from_replay(r"F:\奥奇传说\replays\战斗回放19.json", 0)
        engine = BattleEngine(
            replay.team0_units,
            replay.team1_units,
            replay.soul0,
            replay.soul1,
            team0_speed=replay.team0_speed,
            team1_speed=replay.team1_speed,
            challenge=replay.challenge,
            rng=random.Random(42),
            trace_states=True,
            hero_skills=replay.hero_skills,
        )

        log = engine.run()

        self.assertEqual(log.winner, 1)
        self.assertNotIn("jiu_resonated", next(u for u in engine.sides[0].units if u.uid == 3352).flags)
        self.assertFalse(any("触发通灵[万灵神冕·究]" in entry for entry in engine.souls[0].log))
        self.assertEqual((log.steps[6].actor_uid, log.steps[6].skill_id), (3384, 207580))

    def test_preemptive_full_turn_advances_pr_and_ticks_pr_statuses(self):
        preemptive = Unit(uid=1, race_id=9001, name="先机", team_id=0, x=0, y=0)
        focused = Unit(uid=2, race_id=9002, name="集中者", team_id=1, x=0, y=0)
        preemptive.add_status(StatusInstance("抢占先机"))
        preemptive.add_status(StatusInstance("自身PR计时", remaining_turns=2, timing_unit="own_pr"))
        focused.add_status(StatusInstance("敌阵PR计时", remaining_turns=2, timing_unit="enemy_pr"))
        engine = BattleEngine([preemptive], [focused], rng=random.Random(42))
        engine._phase_battle_enter()
        engine.set_focus(focused, "集中·全体", enemy_pr_turns=2)

        engine._phase_big_round_start(1)

        self.assertEqual(engine.pr_counter[0], 1)
        self.assertEqual(engine.log.steps[-1].pr, 1)
        self.assertEqual(next(s.remaining_turns for s in preemptive.statuses
                              if s.name == "自身PR计时"), 1)
        self.assertEqual(next(s.remaining_turns for s in focused.statuses
                              if s.name == "敌阵PR计时"), 1)
        self.assertEqual(focused.focus_enemy_pr_left, 1)

    def test_replay19_dragon_super_is_not_redirected_after_two_enemy_prs(self):
        replay = load_battle_from_replay(r"F:\奥奇传说\replays\战斗回放19.json", 0)
        engine = BattleEngine(
            replay.team0_units,
            replay.team1_units,
            replay.soul0,
            replay.soul1,
            team0_speed=replay.team0_speed,
            team1_speed=replay.team1_speed,
            challenge=replay.challenge,
            rng=random.Random(42),
            trace_states=True,
            hero_skills=replay.hero_skills,
        )

        log = engine.run()

        dragon_super = next(step for step in log.steps if step.skill_id == 207238)
        self.assertEqual([hit.target_uid for hit in dragon_super.hits], [3258, 3399])
        little_luyin = next(unit for unit in engine.sides[1].units if unit.uid == 3400)
        self.assertIsNone(little_luyin.focus)
        self.assertIsNone(little_luyin.focus_enemy_pr_left)

    def test_jieshen_longzun_super_has_two_extra_attacks(self):
        replay = load_battle_from_replay(r"F:\奥奇传说\replays\战斗回放17.json", 0)
        for race_id, uid, super_id, normal_id in (
            (7546, 3378, 207546, 107546),
            (7545, 3377, 207545, 107545),
        ):
            with self.subTest(race_id=race_id):
                engine = BattleEngine(
                    replay.team0_units,
                    replay.team1_units,
                    replay.soul0,
                    replay.soul1,
                    team0_speed=replay.team0_speed,
                    team1_speed=replay.team1_speed,
                    challenge=replay.challenge,
                    rng=random.Random(42),
                    trace_states=True,
                    hero_skills=replay.hero_skills,
                )
                engine._phase_battle_enter()
                attacker = next(u for u in engine.sides[0].units if u.uid == uid)
                self.assertEqual(attacker.race_id, race_id)
                self.assertIn("龙尊权能", attacker.flags)
                attacker.vigour = 100

                engine._execute_cast(attacker, pr=1)
                engine._drain_pr_queues(attacker.uid, team_id=attacker.team_id,
                                        pr=1, is_resonance=False)

                casts = [step.skill_id for step in engine.log.steps if step.actor_uid == uid]
                self.assertEqual(casts, [super_id, normal_id, normal_id])

    def test_yi_without_longzun_has_no_conditional_double_hit(self):
        replay = load_battle_from_replay(r"F:\奥奇传说\replays\战斗回放17.json", 0)
        engine = BattleEngine(
            replay.team0_units,
            replay.team1_units,
            replay.soul0,
            replay.soul1,
            team0_speed=replay.team0_speed,
            team1_speed=replay.team1_speed,
            challenge=replay.challenge,
            rng=random.Random(42),
            trace_states=True,
            hero_skills=replay.hero_skills,
        )
        engine._phase_battle_enter()
        yi = next(u for u in engine.sides[0].units if u.uid == 3378)
        yi.flags.discard("龙尊权能")
        yi.vigour = 100

        engine._execute_cast(yi, pr=1)

        self.assertFalse(any(u.uid == yi.uid for u in engine._extra_hit_queue))

    def test_jieshen_priority_ignores_focus_redirection(self):
        replay = load_battle_from_replay(r"F:\奥奇传说\replays\战斗回放17.json", 0)
        engine = BattleEngine(
            replay.team0_units,
            replay.team1_units,
            replay.soul0,
            replay.soul1,
            team0_speed=replay.team0_speed,
            team1_speed=replay.team1_speed,
            challenge=replay.challenge,
            rng=random.Random(42),
            trace_states=True,
            hero_skills=replay.hero_skills,
        )
        engine._phase_battle_enter()
        attacker = next(u for u in engine.sides[1].units if u.uid == 3258)
        control = next(u for u in engine.sides[0].units if u.uid == 3378)
        focused = next(u for u in engine.sides[0].units if u.uid == 3377)
        attacker.statuses.append(StatusInstance("解神印记", source_unit_id=777))
        control.statuses.append(StatusInstance("解神掌控", source_unit_id=777))
        engine.set_focus(focused, "集中·全体")
        attacker.vigour = 100

        engine._execute_cast(attacker, pr=1)

        opening = engine.log.steps[-1]
        self.assertEqual(opening.hits[0].target_uid, 3378)

    def test_datian_shi_206853_is_a_targetless_support_cast(self):
        replay = load_battle_from_replay(r"F:\奥奇传说\replays\战斗回放18.json", 0)
        engine = BattleEngine(
            replay.team0_units,
            replay.team1_units,
            replay.soul0,
            replay.soul1,
            team0_speed=replay.team0_speed,
            team1_speed=replay.team1_speed,
            challenge=replay.challenge,
            rng=random.Random(42),
            trace_states=True,
            hero_skills=replay.hero_skills,
        )
        engine._phase_battle_enter()
        angel = next(u for side in engine.sides.values() for u in side.units if u.race_id == 6853)
        angel.vigour = 100
        enemy_hp = {u.uid: u.hp for u in engine.sides[1 - angel.team_id].units}

        engine._execute_cast(angel, pr=1)

        step = engine.log.steps[-1]
        self.assertEqual(step.skill_id, 206853)
        self.assertTrue(step.support_only)
        self.assertEqual(step.hits, [])
        self.assertEqual(enemy_hp, {u.uid: u.hp for u in engine.sides[1 - angel.team_id].units})
        self.assertTrue(all(any(s.name == "暴击蓄力" and s.value == 0.40 for s in u.statuses)
                            for u in engine.sides[angel.team_id].alive_units() if u.uid != angel.uid))
        self.assertTrue(any(a["skill_id"] == 206853 and not a["targets"]
                            for a in simulated_actions(engine.log)))


if __name__ == "__main__":
    unittest.main()

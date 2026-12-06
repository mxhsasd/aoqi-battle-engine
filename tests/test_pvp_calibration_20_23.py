from pathlib import Path
import unittest

from engine.damage import strike
from engine.data_loader import load_battle_from_replay
from engine.models import Unit
from engine.runner import BattleEngine
from engine.soul import SoulState, get_resonance_rule


def make_unit(uid, *, team=0, race=9000, x=0, y=0, **kwargs):
    return Unit(uid, race, f"unit-{uid}", team, x, y, **kwargs)


class PvpCalibration2023Tests(unittest.TestCase):
    def test_tulus_normal_gains_natural_and_row_support_vigour(self):
        tulus = make_unit(3182, race=6236, y=1, vigour=50)
        fox = make_unit(3152, y=0, vigour=100)
        back = make_unit(3, x=1, y=1, vigour=20)
        enemy = make_unit(4, team=1)
        engine = BattleEngine([back, tulus, fox], [enemy])

        engine._phase_battle_enter()
        engine._execute_cast(tulus)

        step = engine.log.steps[-1]
        self.assertFalse(step.is_super)
        self.assertTrue(step.support_only)
        self.assertEqual(step.hits, [])
        self.assertEqual((tulus.vigour, fox.vigour, back.vigour), (130, 130, 20))
        self.assertEqual(enemy.hp, enemy.hp_max)

    def test_tulus_super_is_support_with_three_shield_grants(self):
        tulus = make_unit(3182, race=6236, y=1, vigour=130, matk=400_000)
        ally = make_unit(2, vigour=100)
        enemy = make_unit(3, team=1)
        engine = BattleEngine([ally, tulus], [enemy])

        for _ in range(4):
            tulus.vigour = 130
            engine._execute_cast(tulus)

        self.assertTrue(all(step.is_super and step.support_only for step in engine.log.steps))
        self.assertEqual((tulus.vigour, ally.vigour), (50, 130))
        self.assertEqual((tulus.shield_att, ally.shield_att), (2_100_000, 2_100_000))

    def test_huguang_super_absorbs_from_killed_target(self):
        fox = make_unit(3152, race=5992, vigour=130, atk=1_000_000, crit_rate=0)
        target = make_unit(2552, team=1, vigour=100, hp=100_000, dodge_rate=0)
        soul = SoulState(0, get_resonance_rule(220483), points=3)
        engine = BattleEngine([fox], [target], soul0=soul)

        engine._execute_cast(fox)

        self.assertTrue(engine.log.steps[-1].hits[0].died)
        self.assertEqual((fox.vigour, target.vigour), (100, 0))
        self.assertEqual(soul.points, 5)

    def test_huguang_super_absorbs_only_target_actual_vigour(self):
        """官方口径：吸收量 = min(目标当前气势, 吸收值)，目标气势不足时吸多少算多少。

        依据 commit 81b87c0（Q49）：狐光超杀 vigour_absorb=100，官方实测「目标气势0
        仍凭空得100」是偏差，改为按目标实际气势转移。战报证据 战斗回放22.json
        rec0 fr0 si=205992：目标 2552 tn.avg=0 且 ab_vgs=-1_-100_4（目标气势已被
        清零、无 -100 可扣），攻击方 cn.avg 仍为 100 —— 说明攻击方得的是目标实有
        气势而非固定满额。原断言「fox.vigour==100、target.vigour==25」属于 Q49 之前
        的旧预期，与上述官方帧冲突，已同步更新。
        """
        for initial in (0, 25):
            with self.subTest(initial=initial):
                fox = make_unit(3152, race=5992, vigour=130, crit_rate=0)
                target = make_unit(2906, team=1, vigour=initial, dodge_rate=0)
                engine = BattleEngine([fox], [target])

                engine._execute_cast(fox)

                self.assertTrue(target.alive)
                # 攻击方只拿到目标实有气势：initial=0 时 0，initial=25 时 25。
                self.assertEqual(fox.vigour, initial)
                # 目标先被吸干，再按普通受击回气 +25。
                self.assertEqual(target.vigour, 25)

    def test_q56_datianshi_healing_budget_waits_for_threshold_and_is_used_once(self):
        angel = make_unit(1, race=6853)
        observer = make_unit(2, hp=400_000)
        dead1 = make_unit(3, hp=0)
        dead2 = make_unit(4)
        engine = BattleEngine([angel, observer, dead1, dead2], [make_unit(5, team=1)])

        def cast_super():
            angel.vigour = 130
            observer.statuses.clear()
            engine._execute_cast(angel)
            self.assertAlmostEqual(observer.get_crit_charge(), 0.40)

        cast_super()
        self.assertEqual(angel.skill_budgets.get("datianshi_super_heal", 0), 0)
        dead2.hp = 0
        cast_super()
        self.assertEqual(angel.skill_budgets["datianshi_super_heal"], 1)
        # Check the one-use budget independently of the unresolved revive HP and target selection.
        dead1.hp = dead2.hp = 0
        observer.hp = 400_000
        cast_super()
        self.assertEqual(angel.skill_budgets["datianshi_super_heal"], 1)
        self.assertEqual(observer.hp, 400_000)

    def test_q54_replay25_tulus_shield_adds_to_remaining_shield_before_overflow(self):
        tulus = make_unit(3182, race=6236, hp_max=1_000_000, matk=353_884, y=1)
        ally = make_unit(3046, hp=303_359)
        enemy = make_unit(3070, team=1)
        engine = BattleEngine([ally, tulus], [enemy])

        def grant():
            tulus.vigour = 130
            engine._execute_cast(tulus)

        def hit(amount):
            enemy.atk = amount
            result = strike(enemy, ally, 100, force_crit=False, force_block=False, force_dodge=False)
            return result.absorbed_att, result.to_hp

        # Replay 25 #3 fr[0].rl[7], [8], [13], [17], [18], [23]: no ordinary shield.
        grant()
        self.assertEqual(ally.shield_att, 676_942)
        self.assertEqual(hit(216_284), (216_284, 0))
        self.assertEqual(hit(403_487), (403_487, 0))
        grant()
        self.assertEqual(hit(403_487), (403_487, 0))
        self.assertEqual(ally.shield_att, 330_626)
        self.assertEqual(hit(403_487), (330_626, 72_861))
        self.assertEqual((ally.shield_att, ally.hp), (0, 230_498))

    def test_q28_replay21_and_26_observed_preemptive_openers(self):
        replay_dir = Path(__file__).resolve().parents[2]
        for number, count, start, sides in ((21, 9, 4, (0, 1)), (26, 8, 5, (0,))):
            path = replay_dir / "replays" / f"\u6218\u6597\u56de\u653e{number}.json"
            if not path.is_file():
                path = replay_dir / f"\u6218\u6597\u56de\u653e{number}.json"
            if not path.is_file():
                self.skipTest(f"Missing source replay: {path}")
            expected = [(side, 3337, 107238, 1) for side in sides]
            for index in range(count):
                with self.subTest(replay=number, index=index):
                    replay = load_battle_from_replay(str(path), index)
                    engine = BattleEngine(
                        replay.team0_units, replay.team1_units, replay.soul0, replay.soul1,
                        team0_speed=replay.team0_speed, team1_speed=replay.team1_speed,
                        challenge=replay.challenge, hero_skills=replay.hero_skills,
                    )
                    actions = replay.raw_br["fr"][0]["rl"][start:start + len(sides)]
                    self.assertEqual([(a["cti"], a["cci"], a["si"], a["pr"]) for a in actions], expected)
                    engine._phase_battle_enter()
                    engine._phase_big_round_start(1)
                    self.assertEqual([
                        (step.team_id, step.actor_uid, step.skill_id, step.pr)
                        for step in engine.log.steps if not step.fbs
                    ], expected)

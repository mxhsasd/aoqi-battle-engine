import unittest

from engine.models import EffectTier, StatusInstance, Unit
from engine.runner import BattleEngine
from engine.skills.registry import REGISTRY, get_handler_for_unit
from engine.soul import SoulState, get_resonance_rule


def make_unit(uid: int, race_id: int, name: str, team: int = 0, *, x=0, y=0,
              hp=1_000_000.0, atk=100_000.0, attr="27", **kw) -> Unit:
    return Unit(
        uid=uid,
        race_id=race_id,
        name=name,
        team_id=team,
        x=x,
        y=y,
        attr=attr,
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


class TulusHandlerTests(unittest.TestCase):
    def _engine(self, *, binding=False):
        tulus = make_unit(1, 6236, "真理刻识·图鲁斯", attr="26", role="英雄")
        if binding:
            tulus.flags.add("真理铭刻·绑定")
        allies = [
            make_unit(2, 9001, "低血A", hp=100),
            make_unit(3, 9002, "低血B", hp=200),
            make_unit(4, 9003, "中血", hp=500),
            make_unit(5, 9004, "高血", hp=900),
        ]
        enemies = [
            make_unit(10, 9101, "敌一", team=1, hp=100),
            make_unit(11, 9102, "敌二", team=1, hp=200),
            make_unit(12, 9103, "敌三", team=1, hp=300),
            make_unit(13, 9104, "敌四", team=1, hp=400),
            make_unit(14, 9105, "敌五", team=1, hp=500),
            make_unit(15, 9106, "敌六", team=1, hp=900),
        ]
        return BattleEngine([tulus, *allies], enemies), tulus, allies, enemies

    def test_registered(self):
        self.assertEqual(type(get_handler_for_unit(6236)).__name__, "TulusHandler")

    def test_truth_inscription_targets_lowest_and_is_independent_by_default(self):
        engine, tulus, allies, enemies = self._engine()
        handler = REGISTRY[6236]
        handler.on_battle_enter(engine, tulus)

        self.assertEqual([c.name for c in allies[0].death_revives], ["复生·Ⅲ"])
        self.assertEqual([c.name for c in allies[1].death_revives], ["复生·Ⅲ"])
        self.assertEqual([c.name for c in allies[2].death_revives], [])
        self.assertAlmostEqual(allies[0].death_revives[0].pct, 1.0)
        self.assertEqual(allies[0].death_revives[0].source_base_hp, tulus.base_hp_max)

        marked = [e for e in enemies if any(s.name == "毁灭伤害·Ⅱ" for s in e.statuses)]
        self.assertEqual([e.uid for e in marked], [10, 11, 12, 13])
        self.assertFalse(any(s.name == "毁灭伤害·Ⅱ" for s in enemies[5].statuses))

        before = len(allies[0].death_revives)
        handler.on_big_round_start(engine, tulus, 2)
        self.assertEqual(len(allies[0].death_revives), before)

    def test_binding_repeats_truth_for_three_rounds(self):
        engine, tulus, allies, _ = self._engine(binding=True)
        handler = REGISTRY[6236]
        handler.on_battle_enter(engine, tulus)
        handler.on_big_round_start(engine, tulus, 2)
        handler.on_big_round_start(engine, tulus, 3)
        handler.on_big_round_start(engine, tulus, 4)
        self.assertEqual(len(allies[0].death_revives), 3)

    def test_hit_marks_attacker_and_drains_two_souls(self):
        engine, tulus, _, enemies = self._engine()
        handler = REGISTRY[6236]
        handler.on_battle_enter(engine, tulus)
        engine.souls[1] = SoulState(1, get_resonance_rule(9999))
        engine.souls[1].points = 5
        attacker = enemies[0]
        attacker.hp = attacker.hp_max = 1_000_000.0
        before_hp = attacker.hp
        handler.on_being_hit(engine, tulus, attacker, None, False)
        # 受击只挂[毁灭伤害·Ⅱ]，不即时掉血；出手后才结算。
        self.assertEqual(attacker.hp, before_hp)
        self.assertTrue(attacker.has_status("毁灭伤害·Ⅱ"))
        self.assertEqual(engine.souls[1].points, 3)

    def test_hit_marker_settles_50pct_after_attacker_turn(self):
        engine, tulus, _, enemies = self._engine()
        attacker = enemies[0]
        attacker.hp = attacker.hp_max = 1_000_000.0
        # 本次行动会实际攻击图鲁斯，受击钩子会自动施加一层。
        self.assertFalse(attacker.has_status("毁灭伤害·Ⅱ"))
        before = attacker.hp
        engine._run_full_turn(1, attacker)
        self.assertEqual(before - attacker.hp, 0.50 * max(tulus.atk, tulus.patk, tulus.matk))
        self.assertFalse(attacker.has_status("毁灭伤害·Ⅱ"))

    def test_existing_and_new_marks_settle_independently(self):
        engine, tulus, _, enemies = self._engine()
        attacker = enemies[0]
        attacker.hp = attacker.hp_max = 1_000_000.0
        REGISTRY[6236].on_being_hit(engine, tulus, attacker, None, False)
        self.assertTrue(attacker.has_status("毁灭伤害·Ⅱ"))
        before = attacker.hp
        engine._run_full_turn(1, attacker)
        self.assertEqual(before - attacker.hp, max(tulus.atk, tulus.patk, tulus.matk))
        self.assertFalse(attacker.has_status("毁灭伤害·Ⅱ"))


    def test_same_source_hit_refreshes_truth_mark_once(self):
        engine, tulus, _, enemies = self._engine()
        handler = REGISTRY[6236]
        attacker = enemies[0]
        handler.on_battle_enter(engine, tulus)
        attacker.hp = attacker.hp_max = 75_000.0
        self.assertTrue(attacker.has_status("毁灭伤害·Ⅱ"))

        engine._run_full_turn(1, attacker)

        self.assertEqual(attacker.hp, 25_000.0)
        self.assertFalse(attacker.has_status("毁灭伤害·Ⅱ"))

    def test_truth_mark_from_other_caster_is_preserved(self):
        engine, tulus, _, enemies = self._engine()
        other = make_unit(8, 6236, "另一位图鲁斯")
        engine.sides[0].units.append(other)
        handler = REGISTRY[6236]
        attacker = enemies[0]
        handler.on_battle_enter(engine, tulus)
        handler.on_battle_enter(engine, other)
        attacker.hp = attacker.hp_max = 1_000_000.0

        handler.on_being_hit(engine, tulus, attacker, None, False)

        pending = [s for s in attacker.statuses if s.name == "毁灭伤害·Ⅱ"]
        self.assertEqual(sorted(s.source_unit_id for s in pending), [tulus.uid, other.uid])
        self.assertTrue(any(s.source_unit_id == other.uid and s.meta.get("tulus_truth_inscription")
                            for s in pending))
        self.assertTrue(any(s.source_unit_id == tulus.uid and not s.meta.get("tulus_truth_inscription")
                            for s in pending))

    def test_truth_mark_still_settles_without_retaliation(self):
        engine, tulus, _, enemies = self._engine()
        attacker = enemies[0]
        REGISTRY[6236].on_battle_enter(engine, tulus)
        attacker.hp = attacker.hp_max = 75_000.0

        engine._apply_extra_damage_statuses(attacker)

        self.assertEqual(attacker.hp, 25_000.0)
        self.assertFalse(attacker.has_status("毁灭伤害·Ⅱ"))

    def test_destroy_status_uses_destroy_damage_and_is_consumed(self):
        engine, tulus, _, enemies = self._engine()
        target = enemies[0]
        target.statuses.append(
            StatusInstance(
                name="毁灭伤害·Ⅱ",
                value=0.50,
                tier=EffectTier.LINGCHU,
                polarity="lingchu_neg",
                source_unit_id=tulus.uid,
                source_team_id=tulus.team_id,
                remaining_turns=1,
                timing_unit="own_full_turn",
                independent=True,
                meta={"pct": 0.50, "source_uid": tulus.uid},
            )
        )
        before = target.hp
        engine._apply_extra_damage_statuses(target)
        self.assertLess(target.hp, before)
        self.assertFalse(any(s.name == "毁灭伤害·Ⅱ" for s in target.statuses))


if __name__ == "__main__":
    unittest.main()

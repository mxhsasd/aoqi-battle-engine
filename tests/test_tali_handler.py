import random
import unittest
from types import SimpleNamespace

from engine.damage import HitResult
from engine.models import StatusInstance, Unit
from engine.runner import BattleEngine
from engine.skills.bwiki_auto import BwikiAutoHandler, get_bwiki_auto_handler


def unit(uid, team, race_id=90000, name=None, x=0, y=0, **kwargs):
    values = dict(
        uid=uid,
        race_id=race_id,
        name=name or f"U{team}:{uid}",
        team_id=team,
        x=x,
        y=y,
        hp=10_000_000,
        hp_max=10_000_000,
        base_hp_max=10_000_000,
        atk=100_000,
        vigour=0,
        crit_rate=0,
        anti_crit_rate=10,
        hit_rate=10,
        dodge_rate=0,
        block_rate=0,
        pierce_rate=0,
    )
    values.update(kwargs)
    return Unit(**values)


class FixedRandom:
    def __init__(self, value):
        self.value = value

    def random(self):
        return self.value


class TaliHandlerTests(unittest.TestCase):
    def test_super_instant_kill_uses_the_configured_probability(self):
        handler = get_bwiki_auto_handler("万界寻观·塔梨")
        self.assertIsInstance(handler, BwikiAutoHandler)
        actor = unit(1, 0, race_id=7346, name="[灵初]万界寻观·塔梨")

        for roll, expected in ((0.74, 3_999_999.0), (0.75, 0.0), (0.99, 0.0)):
            with self.subTest(roll=roll):
                engine = SimpleNamespace(rng=FixedRandom(roll))
                spec = handler.get_skill_spec(engine, actor, True)
                self.assertEqual(spec.instant_kill_flat, expected)

        self.assertEqual(handler.super_spec.instant_kill_flat, 0.0)

    def test_super_prefers_the_frontmost_stealth_target(self):
        handler = get_bwiki_auto_handler("万界寻观·塔梨")
        actor = unit(1, 0, race_id=7346, name="[灵初]万界寻观·塔梨")
        visible = unit(2, 1, x=0, y=0)
        stealth_far = unit(3, 1, x=2, y=1)
        stealth_near = unit(4, 1, x=1, y=0)
        stealth_far.add_status(StatusInstance("隐身"))
        stealth_near.add_status(StatusInstance("隐身"))
        engine = BattleEngine([actor], [visible, stealth_far, stealth_near], rng=random.Random(42))

        spec = handler.get_skill_spec(engine, actor, True)
        selected = handler.select_targets(engine, actor, True, spec, engine.sides[1])
        self.assertEqual([target.uid for target in selected], [stealth_near.uid])

    def test_focus_last_three_enemy_turns_and_stops_after_three_casts(self):
        handler = get_bwiki_auto_handler("万界寻观·塔梨")
        actor = unit(1, 0, race_id=7346, name="[灵初]万界寻观·塔梨")
        enemy = unit(2, 1)
        engine = BattleEngine([actor], [enemy], rng=random.Random(42))
        handler.on_battle_enter(engine, actor)

        for _ in range(3):
            handler.on_after_cast(engine, actor, True, [])
        self.assertEqual(actor.focus, "集中·全体")
        self.assertEqual(actor.focus_enemy_pr_left, 3)
        self.assertEqual(actor.skill_budgets["bwiki_focus_all_uses"], 3)
        self.assertEqual(actor.shield_att, 3 * actor.base_hp_max)

        handler.on_after_cast(engine, actor, True, [])
        self.assertEqual(actor.skill_budgets["bwiki_focus_all_uses"], 3)
        self.assertEqual(actor.focus_enemy_pr_left, 3)
        self.assertEqual(actor.shield_att, 3 * actor.base_hp_max)

    def test_crisis_signal_removes_immunity_then_no_damage_then_block(self):
        handler = get_bwiki_auto_handler("万界寻观·塔梨")
        tali = unit(1, 0, race_id=7346, name="[灵初]万界寻观·塔梨", x=1, y=1)
        marked = unit(2, 1, x=1, y=1, immunity=1, no_damage=1, block_point=900)
        decoy = unit(3, 1, x=2, y=1, immunity=1, no_damage=1, block_point=900)
        engine = BattleEngine([tali], [marked, decoy], rng=random.Random(42))
        hit = HitResult("attacker", tali.name, 100, to_hp=1, absorbed_att=0)

        for expected in ((0, 1, 900), (0, 0, 900), (0, 0, 500)):
            handler.on_being_hit(engine, tali, engine.sides[1].units[0], hit, False)
            self.assertEqual(
                (marked.immunity, marked.no_damage, marked.block_point), expected,
            )

        self.assertEqual((decoy.immunity, decoy.no_damage, decoy.block_point), (1, 1, 900))
        self.assertEqual(tali.skill_budgets["bwiki_crisis_signal_uses"], 3)

    def test_crisis_signal_requires_damage_mirror_target_and_stops_after_five(self):
        handler = get_bwiki_auto_handler("万界寻观·塔梨")
        tali = unit(1, 0, race_id=7346, name="[灵初]万界寻观·塔梨", x=1, y=1)
        marked = unit(2, 1, x=1, y=1, block_point=2200)
        other_slot = unit(3, 1, x=1, y=2, block_point=2200)
        engine = BattleEngine([tali], [marked, other_slot], rng=random.Random(42))
        no_damage = HitResult("attacker", tali.name, 100)
        handler.on_being_hit(engine, tali, engine.sides[1].units[0], no_damage, False)
        self.assertEqual(tali.skill_budgets.get("bwiki_crisis_signal_uses", 0), 0)
        self.assertEqual(marked.block_point, 2200)

        hit = HitResult("attacker", tali.name, 100, absorbed_att=1)
        for _ in range(6):
            handler.on_being_hit(engine, tali, engine.sides[1].units[0], hit, False)

        self.assertEqual(marked.block_point, 200)
        self.assertEqual(other_slot.block_point, 2200)
        self.assertEqual(tali.skill_budgets["bwiki_crisis_signal_uses"], 5)


if __name__ == "__main__":
    unittest.main()

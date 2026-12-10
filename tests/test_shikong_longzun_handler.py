import random
import unittest

from engine.models import StatusInstance, Unit
from engine.runner import BattleEngine
from engine.skills.core_pets import ShikongLongzunHandler
from engine.skills.registry import get_handler_for_unit


def make_unit(uid, team, **kwargs):
    values = dict(
        uid=uid,
        race_id=90000 + uid,
        name=f"U{uid}",
        team_id=team,
        x=0,
        y=0,
        atk=100_000,
        patk=100_000,
        pdef=100_000,
        mdef=100_000,
        hp=1_000_000,
        hp_max=1_000_000,
        base_hp_max=1_000_000,
    )
    values.update(kwargs)
    return Unit(**values)


class ShikongLongzunHandlerTests(unittest.TestCase):
    def test_registered_handler_uses_official_multipliers(self):
        handler = get_handler_for_unit(5307, "[神运]绝域时空·龙尊")
        self.assertIsInstance(handler, ShikongLongzunHandler)
        self.assertEqual(handler.get_skill_spec(None, None, False).mult_pct, 200.0)
        self.assertEqual(handler.get_skill_spec(None, None, True).mult_pct, 300.0)

    def test_precast_adds_three_nonnegative_armour_break_stacks_up_to_six(self):
        actor = make_unit(1, 0)
        target = make_unit(2, 1)
        handler = ShikongLongzunHandler()
        engine = BattleEngine([actor], [target], rng=random.Random(42))

        handler.on_before_cast(engine, actor, False, [target])
        self.assertEqual(target.status_stacks("崩甲"), 3)
        self.assertAlmostEqual(actor.effective_atk_and_def(target, "physical")[1], 70_000)

        handler.on_before_cast(engine, actor, True, [target])
        self.assertEqual(target.status_stacks("崩甲"), 6)
        self.assertAlmostEqual(actor.effective_atk_and_def(target, "physical")[1], 40_000)
        self.assertAlmostEqual(actor.effective_atk_and_def(target, "magical")[1], 40_000)

        handler.on_before_cast(engine, actor, True, [target])
        self.assertEqual(target.status_stacks("崩甲"), 6)

    def test_armour_break_does_not_use_negative_immunity_filter(self):
        target = make_unit(2, 1)
        target.flags.add("灵初被动")
        target.add_status(StatusInstance("崩甲", stacks=3, polarity="other"))
        self.assertEqual(target.status_stacks("崩甲"), 3)


if __name__ == "__main__":
    unittest.main()

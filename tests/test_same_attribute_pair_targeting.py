import random
import unittest

from engine.field import Side
from engine.models import StatusInstance, Unit
from engine.runner import BattleEngine
from engine.skills.registry import DEFAULT_HANDLER, SkillSpec


def make_unit(
    uid, team, *, x=0, y=0, attr="23", skill_ids=None, hp=1_000_000,
    summoned_entered=True,
):
    return Unit(
        uid=uid,
        race_id=90000 + uid,
        name=f"U{uid}",
        team_id=team,
        x=x,
        y=y,
        attr=attr,
        hp=hp,
        hp_max=1_000_000,
        base_hp_max=1_000_000,
        skill_ids=skill_ids or {},
        summoned_entered=summoned_entered,
    )


class SameAttributePairTargetingTests(unittest.TestCase):
    def setUp(self):
        self.actor = make_unit(1, 0, skill_ids={"normal": 105328, "super": 205328})

    def select(self, enemies, *, is_super=False):
        engine = BattleEngine([self.actor], enemies, rng=random.Random(42))
        return DEFAULT_HANDLER.select_targets(
            engine,
            self.actor,
            is_super,
            SkillSpec(mult_pct=150.0),
            Side(1, "enemy", enemies),
        )

    def test_exactly_two_attackable_same_attribute_targets_expand(self):
        primary = make_unit(2, 1, x=0, y=0)
        secondary = make_unit(3, 1, x=1, y=1)
        different_attr = make_unit(4, 1, x=2, y=0, attr="25")

        selected = self.select([primary, secondary, different_attr])

        self.assertEqual([target.uid for target in selected], [primary.uid, secondary.uid])

    def test_three_same_attribute_targets_keep_only_primary(self):
        enemies = [
            make_unit(2, 1, x=0, y=0),
            make_unit(3, 1, x=1, y=0),
            make_unit(4, 1, x=2, y=1),
        ]

        selected = self.select(enemies, is_super=True)

        self.assertEqual([target.uid for target in selected], [2])

    def test_hidden_or_different_attribute_units_do_not_count_as_pair(self):
        primary = make_unit(2, 1, x=0, y=0)
        hidden_same_attr = make_unit(3, 1, x=1, y=0)
        hidden_same_attr.add_status(StatusInstance("隐身"))
        visible_other_attr = make_unit(4, 1, x=2, y=1, attr="25")

        selected = self.select([primary, hidden_same_attr, visible_other_attr])

        self.assertEqual([target.uid for target in selected], [primary.uid])

    def test_non_matching_skill_and_unentered_units_keep_default_targeting(self):
        self.actor.skill_ids["normal"] = 105327
        primary = make_unit(2, 1, x=0, y=0)
        secondary = make_unit(3, 1, x=1, y=0)
        unentered = make_unit(4, 1, x=2, y=1, summoned_entered=False)

        selected = self.select([primary, secondary, unentered])

        self.assertEqual([target.uid for target in selected], [primary.uid])


if __name__ == "__main__":
    unittest.main()

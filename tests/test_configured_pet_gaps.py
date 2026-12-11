import unittest

from engine.models import Unit
from engine.runner import BattleEngine
from engine.soul import SoulState, get_resonance_rule
from engine.skills.registry import get_handler_for_unit


def make_unit(uid, team, name, race_id, *, attr="27", hp=1_000_000,
              hp_max=1_000_000, x=0, y=0, role=""):
    return Unit(
        uid=uid,
        team_id=team,
        name=name,
        race_id=race_id,
        attr=attr,
        hp=hp,
        hp_max=hp_max,
        base_hp_max=hp_max,
        atk=100_000,
        x=x,
        y=y,
        role=role,
    )


def make_engine(ally, enemy, *, own_soul=0, enemy_soul=0):
    return BattleEngine(
        [ally],
        [enemy],
        soul0=SoulState(0, get_resonance_rule(220483), points=own_soul),
        soul1=SoulState(1, get_resonance_rule(220489), points=enemy_soul),
    )


class TestBogaqiu7342ConfiguredAbsorb(unittest.TestCase):
    def test_super_absorbs_soul_independently_of_three_shield_uses(self):
        actor = make_unit(1, 0, "[灵初]渊尽诡述·薄伽丘", 7342, hp_max=10)
        enemy = make_unit(2, 1, "敌人", 9000)
        engine = make_engine(actor, enemy, enemy_soul=5)
        handler = get_handler_for_unit(actor.race_id, actor.name)

        self.assertEqual(handler.super_absorb_soul, 2)
        for _ in range(4):
            handler.on_after_cast(engine, actor, True, [])

        self.assertEqual(actor.shield_att, 15)
        self.assertEqual(actor.skill_budgets["bwiki_super_cnt"], 3)
        self.assertEqual(engine.souls[0].points, 5)
        self.assertEqual(engine.souls[1].points, 0)

    def test_super_absorb_transfers_only_available_enemy_soul(self):
        actor = make_unit(11, 0, "[灵初]渊尽诡述·薄伽丘", 7342)
        enemy = make_unit(12, 1, "敌人", 9000)
        engine = make_engine(actor, enemy, own_soul=3, enemy_soul=1)
        handler = get_handler_for_unit(actor.race_id, actor.name)

        handler.on_after_cast(engine, actor, True, [])

        self.assertEqual(engine.souls[0].points, 4)
        self.assertEqual(engine.souls[1].points, 0)


if __name__ == "__main__":
    unittest.main()

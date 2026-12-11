import unittest

from engine.models import Unit
from engine.runner import BattleEngine
from engine.soul import SoulState, get_resonance_rule
from engine.skills.bwiki_auto import get_bwiki_auto_handler


def make_unit(uid, race_id, name, team=0, **kwargs):
    return Unit(
        uid=uid,
        race_id=race_id,
        name=name,
        team_id=team,
        x=uid % 3,
        y=0,
        hp=kwargs.pop("hp", 1_000_000),
        hp_max=kwargs.pop("hp_max", 1_000_000),
        base_hp_max=kwargs.pop("base_hp_max", 1_000_000),
        **kwargs,
    )


class XiHandlerTests(unittest.TestCase):
    def test_super_grants_conditional_focus_for_two_enemy_turns(self):
        xi = make_unit(1, 7410, "[灵初]圣翎启世·夕")
        ally = make_unit(2, 8002, "ally")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([xi, ally], [enemy])
        handler = get_bwiki_auto_handler("圣翎启世·夕")

        handler.on_after_cast(engine, xi, is_super=True, results=[])
        self.assertEqual(xi.focus, "集中·全体")
        self.assertEqual(xi.focus_enemy_pr_left, 2)

        engine._tick_statuses_on_full_turn_end(1)
        self.assertEqual(xi.focus_enemy_pr_left, 1)
        self.assertEqual(xi.focus, "集中·全体")
        engine._tick_statuses_on_full_turn_end(1)
        self.assertIsNone(xi.focus)
        self.assertIsNone(xi.focus_enemy_pr_left)

    def test_existing_living_ally_focus_blocks_new_focus_but_dead_focus_does_not(self):
        xi = make_unit(1, 7410, "[灵初]圣翎启世·夕")
        ally = make_unit(2, 8002, "ally", focus="集中·横向")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([xi, ally], [enemy])
        handler = get_bwiki_auto_handler("圣翎启世·夕")

        handler.on_after_cast(engine, xi, is_super=True, results=[])
        self.assertIsNone(xi.focus)

        ally.hp = 0
        handler.on_after_cast(engine, xi, is_super=True, results=[])
        self.assertEqual(xi.focus, "集中·全体")
        self.assertEqual(xi.focus_enemy_pr_left, 2)

    def test_shield_is_capped_at_three_super_casts_and_soul_is_gained_each_time(self):
        xi = make_unit(1, 7410, "[灵初]圣翎启世·夕")
        enemy = make_unit(9, 9000, "enemy", team=1)
        soul = SoulState(0, get_resonance_rule(220459))
        engine = BattleEngine([xi], [enemy], soul0=soul)
        handler = get_bwiki_auto_handler("圣翎启世·夕")

        for _ in range(4):
            handler.on_after_cast(engine, xi, is_super=True, results=[])

        self.assertEqual(xi.shield_att, 1_500_000)
        self.assertEqual(soul.points, 16)
        self.assertEqual(xi.skill_budgets["bwiki_super_cnt"], 3)


if __name__ == "__main__":
    unittest.main()

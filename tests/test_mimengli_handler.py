import unittest

from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.bwiki_auto import get_bwiki_auto_handler


def make_unit(uid, race_id, name, team=0):
    return Unit(
        uid=uid,
        race_id=race_id,
        name=name,
        team_id=team,
        x=0,
        y=0,
        hp=1_000_000,
        hp_max=1_000_000,
        base_hp_max=1_000_000,
    )


class MimengliHandlerTests(unittest.TestCase):
    def test_shared_destiny_cycle_triggers_every_three_own_full_turns(self):
        cases = (
            (6531, "[灵初]溯游忆梦·弥梦离", "溯游忆梦·弥梦离"),
            (6532, "[灵初]溯游洄梦·弥梦离", "溯游洄梦·弥梦离"),
        )
        for race_id, name, canonical in cases:
            with self.subTest(race_id=race_id):
                body = make_unit(1, race_id, name)
                enemy = make_unit(9, 9000, "enemy", team=1)
                engine = BattleEngine([body], [enemy])
                handler = get_bwiki_auto_handler(canonical)
                handler.on_battle_enter(engine, body)

                handler.on_full_turn_end(engine, body, ended_team_id=1)
                handler.on_full_turn_end(engine, body, ended_team_id=0)
                handler.on_full_turn_end(engine, body, ended_team_id=0)
                self.assertAlmostEqual(body.get_total_dmg_red(), 0.30)

                handler.on_full_turn_end(engine, body, ended_team_id=0)
                self.assertAlmostEqual(body.get_total_dmg_red(), 0.45)

                for _ in range(3):
                    handler.on_full_turn_end(engine, body, ended_team_id=0)
                self.assertAlmostEqual(body.get_total_dmg_red(), 0.60)

                for _ in range(3):
                    handler.on_full_turn_end(engine, body, ended_team_id=0)
                self.assertAlmostEqual(body.get_total_dmg_red(), 0.60)
                self.assertAlmostEqual(body.get_total_atk_boost(), 0.60)

    def test_dead_body_does_not_advance_personal_cycle(self):
        body = make_unit(1, 6531, "[灵初]溯游忆梦·弥梦离")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([body], [enemy])
        handler = get_bwiki_auto_handler("溯游忆梦·弥梦离")
        body.hp = 0

        handler.on_full_turn_end(engine, body, ended_team_id=0)

        self.assertEqual(body.skill_budgets.get("mimengli_periodic_turns", 0), 0)


if __name__ == "__main__":
    unittest.main()

import json
import random
import tempfile
import unittest
from pathlib import Path

from engine.data_loader import load_battle_from_replay
from engine.models import StatusInstance, Unit
from engine.runner import BattleEngine


class ReplayOpeningTests(unittest.TestCase):
    def test_later_contract_death_is_not_an_opening_absence(self):
        alive_at_entry = {"id": 7, "raceId": 999991, "name": "active",
                          "maxHp": 500_000, "hp": 500_000, "ics": True}
        not_entered = {"id": 8, "raceId": 999992, "name": "waiting",
                       "maxHp": 500_000, "hp": 500_000, "ics": True}
        target = {"id": 1, "raceId": 999993, "name": "opponent",
                  "maxHp": 500_000, "hp": 500_000}
        report = {
            "or": {"team": [
                {"id": 0, "players": [{"cts": [target]}]},
                {"id": 1, "players": [{"cts": [alive_at_entry, not_entered]}]},
            ]},
            "fr": [{"rl": [
                {"orrt": 2, "trl": [
                    {"tti": 1, "tci": 7, "tn": {"ahp": 500_000, "avg": 130}},
                    {"tti": 1, "tci": 8, "tn": {"ahp": 0, "avg": 0}},
                ]},
                {"orrt": 1, "cci": 1, "si": 1999993, "trl": []},
                {"orrt": 2, "trl": [
                    {"tti": 1, "tci": 7, "tn": {"ahp": 0, "avg": 0}},
                ]},
            ]}],
        }
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "replay.json"
            path.write_text(json.dumps(report), encoding="utf-8")
            bundle = load_battle_from_replay(str(path))
        units = {unit.uid: unit for unit in bundle.team1_units}
        self.assertFalse(units[7].has_summon_on_cast_starwheel)
        self.assertTrue(units[8].has_summon_on_cast_starwheel)

    def test_preemptive_casts_follow_team_speed_and_keep_side_order(self):
        def unit(uid, team, column):
            result = Unit(uid, 999991 + uid, str(uid), team, column, 0,
                          hp=10_000_000, hp_max=10_000_000)
            result.add_status(StatusInstance("\u62a2\u5360\u5148\u673a"))
            return result

        for team1_speed, expected in ((200, [3, 4, 1, 2]), (100, [1, 2, 3, 4])):
            with self.subTest(team1_speed=team1_speed):
                battle = BattleEngine(
                    [unit(1, 0, 0), unit(2, 0, 1)],
                    [unit(3, 1, 0), unit(4, 1, 1)],
                    team0_speed=100, team1_speed=team1_speed, rng=random.Random(42),
                )
                battle._phase_big_round_start(1)
                self.assertEqual([step.actor_uid for step in battle.log.steps], expected)
                self.assertTrue(all(not step.is_super for step in battle.log.steps))

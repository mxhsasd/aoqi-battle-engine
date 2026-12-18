import json
import tempfile
import unittest
from pathlib import Path

from engine.data_loader import load_battle_from_replay
from engine.trial_stats import calculate_trial_build, load_trial_builds


class ReplayTrialPresetMatchingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = load_trial_builds(all_lingchu=True)

    def _entry(self, uid, rid, x):
        record = self.records[str(rid)]
        stats = calculate_trial_build(record)
        return {"id": uid, "raceId": rid, "name": record["name"],
                "lvl": int(record["level"]), "maxHp": stats["生命"] + 50_000,
                "hp": stats["生命"] + 50_000, "vigour": stats["气势"], "x": x, "y": 0}

    def _replay(self, opponent_changes=None, allied_changes=None, *, infer_trial_panels=True):
        team0 = [self._entry(1, 7319, 0), self._entry(2, 7355, 1)]
        team1 = [self._entry(1, 7546, 0), self._entry(2, 6874, 1)]
        if opponent_changes:
            opponent_changes(team1)
        if allied_changes:
            allied_changes(team0)
        report = {"pve": False, "or": {"sn": "default", "team": [
            {"id": 0, "players": [{"hs": 307605, "cts": team0}]},
            {"id": 1, "players": [{"hs": 307616, "cts": team1}]},
        ]}, "fr": []}
        with tempfile.TemporaryDirectory() as temp:
            file = Path(temp) / "opening.json"
            file.write_text(json.dumps(report), encoding="utf-8")
            return load_battle_from_replay(str(file), infer_trial_panels=infer_trial_panels), team0

    def test_updates_only_matching_panels_and_keeps_opening_observations(self):
        def add_unmatched(team):
            units = self._entry(3, 7616, 2)
            units["hp"] += 1
            units["maxHp"] += 1
            team.append(units)

        bundle, opening = self._replay(allied_changes=add_unmatched)
        unit = bundle.team0_units[0]
        self.assertIn("stats_swf_replay_match", unit.flags)
        self.assertIn("stats_swf_replay_match", bundle.team1_units[0].flags)
        self.assertNotIn("stats_swf_replay_match", bundle.team0_units[2].flags)
        self.assertNotIn("trial_damage_pool", unit.flags)
        self.assertEqual((unit.hp, unit.hp_max, unit.vigour),
                         (opening[0]["hp"], opening[0]["maxHp"], opening[0]["vigour"]))
        expected = calculate_trial_build(self.records["7319"])
        self.assertEqual(unit.anti_crit_rate, expected["防暴率"])
        self.assertEqual(unit.patk, expected["超物攻"] + 50_000)

    def test_single_side_match_preserves_both_cached_panels(self):
        def mismatched_vigour(team):
            team[1]["vigour"] -= 1

        bundle, _ = self._replay(opponent_changes=mismatched_vigour)
        self.assertTrue(all("stats_swf_replay_match" not in u.flags
                            for u in bundle.team0_units + bundle.team1_units))

    def test_two_instances_of_one_race_are_not_independent_matches(self):
        def repeat_race(team):
            team[1] = self._entry(2, 7546, 1)

        bundle, _ = self._replay(opponent_changes=repeat_race)
        self.assertTrue(all("stats_swf_replay_match" not in u.flags
                            for u in bundle.team0_units + bundle.team1_units))

    def test_default_does_not_infer_panels(self):
        bundle, _ = self._replay(infer_trial_panels=False)
        self.assertTrue(all("stats_swf_replay_match" not in u.flags
                            for u in bundle.team0_units + bundle.team1_units))

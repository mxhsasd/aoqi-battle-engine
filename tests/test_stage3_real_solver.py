"""Account stats, identity and fail-closed checks for the stage-three solver."""
import copy
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from tools import solve_stage3_targeted as solver


LINEUP = [
    ("万灵神冕·究", (0, 0)),
    ("恒规秩序·龙尊", (0, 2)),
    ("断界终湮·路因加德", (1, 1)),
    ("壮志承运·青云", (2, 0)),
    ("万始归终·极", (2, 1)),
    ("天鹰守域·阿瑞斯", (2, 2)),
    ("时朔天神·诺亚", (0, 1)),
]


class Stage3RealSolverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = solver.load_real_pet_stats()
        cls.pets = cls.db["pets"]
        cls.rids = solver.resolve_real_race_map(cls.db)

    def test_real_team_never_uses_trial_or_full_star_panels(self):
        original_build = solver.base.build_unit
        with patch.object(solver.base, "_get_swf_trial_builds", side_effect=AssertionError("trial stats used")), \
             patch.object(solver.base, "apply_trial_build", side_effect=AssertionError("trial override used")), \
             patch.object(solver.base, "build_player_side", side_effect=AssertionError("unsafe builder used")), \
             patch.object(solver.base, "build_unit", wraps=original_build) as build:
            team, soul, companion = solver.build_player_team(LINEUP, self.pets, self.rids)
        self.assertEqual(soul.rule.pbid, 220483)
        self.assertIsNotNone(companion)
        self.assertTrue(all(c.kwargs["full_stars"] is False and c.kwargs["use_swf_trial"] is False
                            for c in build.call_args_list))
        for unit in team:
            stats = self.pets[solver.canonical_name(unit)]
            self.assertEqual(unit.hp_max, stats["hp"] + 100_000)
            self.assertEqual(unit.base_hp_max, stats["hp"] + 100_000)
            for field in ("atk", "def_val", "patk", "matk", "pdef", "mdef",
                          "crit_rate", "block_rate", "pierce_rate", "anti_crit_rate"):
                self.assertEqual(getattr(unit, field), stats[field], (unit.name, field))
            self.assertNotIn("stats_swf_trial", unit.flags)

    def test_registered_main_forms_and_canonical_names_win_over_aliases(self):
        for name, rid in solver.PREFERRED_RACE_IDS.items():
            self.assertEqual(self.rids[name], rid)
        self.assertEqual(solver.normalize_name("[灵初]万灵神冕·究", self.db), "万灵神冕·究")
        team, _, _ = solver.build_player_team(LINEUP, self.pets, self.rids)
        self.assertEqual(next(u for u in team if "究" in u.name).race_id, 7319)

    def test_envoy_is_also_built_from_account_stats(self):
        lineup = list(LINEUP)
        lineup[2] = ("终愿希望·夏因", lineup[2][1])
        with patch.object(solver.base, "apply_trial_build", side_effect=AssertionError("trial override used")):
            team, _, companion = solver.build_player_team(lineup, self.pets, self.rids)
        self.assertIsNone(companion)
        envoy = next(u for u in team if u.is_envoy)
        self.assertEqual(envoy.race_id, 6862)
        self.assertEqual(envoy.hp_max, self.pets["无终轮回·正理"]["hp"] + 50_000)

    def test_initial_vigour_follows_spirit_master_role(self):
        team, _, _ = solver.build_player_team(LINEUP, self.pets, self.rids)
        for unit in team:
            expected = 0 if unit.race_id == 7356 else (50 if "神通灵师" in unit.role else 130)
            self.assertEqual(unit.vigour, expected, unit.name)
        self.assertEqual(next(u for u in team if u.race_id == 7319).vigour, 50)

    def test_luyin_companion_doubles_authorized_hp_aura_on_entry(self):
        from engine.skills.registry import get_handler_for_unit
        team, _, _ = solver.build_player_team(LINEUP, self.pets, self.rids)
        reference, _, _ = solver.build_player_team(LINEUP, self.pets, self.rids)
        for unit in reference:
            unit.hp_max -= 100_000
            unit.base_hp_max -= 100_000
            unit.hp -= 100_000
        import random
        engine = solver.BattleEngine(team, [], rng=random.Random(200))
        raw_engine = solver.BattleEngine(reference, [], rng=random.Random(200))
        engine._phase_battle_enter()
        raw_engine._phase_battle_enter()
        self.assertEqual(next(u for u in team if u.race_id == 7573).hp_max -
                         next(u for u in reference if u.race_id == 7573).hp_max, 200_000)

    def test_reference_39_is_skipped(self):
        bundle = SimpleNamespace(hero_skills={0: 307616})
        with patch.object(solver, "load_battle_from_replay", return_value=bundle) as load, \
             patch.object(solver, "replay_lineup", return_value=LINEUP), \
             patch.object(solver, "is_targeted_valid", return_value=True):
            seeds = solver.find_reference_lineups({}, self.pets, set(self.pets))
        self.assertEqual([s["label"] for s in seeds], ["#1", "#67"])
        self.assertEqual([c.kwargs["report_index"] for c in load.call_args_list], [1, 67])

    def test_owned_roster_includes_storage_but_does_not_invent_missing_pets(self):
        with tempfile.TemporaryDirectory() as directory:
            csv_path = Path(directory, "owned.csv")
            csv_path.write_text("来源,图鉴ID,精灵名称\n背包,7319,究\n仓库,7006,以撒\n推荐,4245,噩礼丝\n",
                                encoding="utf-8-sig")
            original_open = open

            def open_capture(path, *args, **kwargs):
                return original_open(csv_path if str(path).endswith("lingchu_sprites.csv") else path,
                                     *args, **kwargs)

            with patch("builtins.open", side_effect=open_capture), patch.object(solver.os.path, "exists", return_value=True):
                owned = solver.load_owned_pet_names(self.db)
        self.assertEqual(owned, {"万灵神冕·究", "造赋王者·以撒"})

    def test_gate_rejects_100000_hp_gap_even_with_zero_wins(self):
        team, soul, _ = solver.build_player_team(LINEUP, self.pets, self.rids)
        expected = copy.deepcopy(team)
        for unit in expected:
            unit.hp_max += 100_000
        reference = SimpleNamespace(team0_units=expected, team1_units=[], soul1=None,
                                    team1_speed=0, challenge=None, hero_skills={0: 307616})
        with patch.object(solver, "load_battle_from_replay", return_value=reference), \
             patch.object(solver, "replay_lineup", return_value=LINEUP), \
             patch.object(solver, "BattleEngine"), \
             patch.object(solver, "evaluate", return_value=(0, 1, 0, 1, 0)), redirect_stdout(io.StringIO()):
            gate = solver.real_panel_gate(self.pets, self.rids)
        self.assertFalse(gate["passed"])
        self.assertFalse(gate["panel_passed"])
        self.assertEqual(gate["wins"], 0)
        self.assertEqual(gate["rows"][0]["delta"]["hp_max"], -100_000)

    def test_failed_gate_prevents_candidate_generation_and_saves_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "data").mkdir()
            Path(directory, "data", "bwiki_summon_contracts.json").write_text("{}", encoding="utf-8")
            with patch.object(solver, "ROOT", directory), \
                 patch.object(solver, "engine_hashes", return_value={"engine.py": "unchanged"}), \
                 patch.object(solver, "load_owned_pet_names", return_value=set(self.pets)), \
                 patch.object(solver, "find_reference_lineups", return_value=[]), \
                 patch.object(solver, "real_panel_gate", return_value={"passed": False, "wins": 0}), \
                 patch.object(solver, "generate_candidates") as generate:
                with self.assertRaisesRegex(RuntimeError, "硬门禁未通过"):
                    solver.main()
            generate.assert_not_called()
            report = json.loads(Path(directory, "work", "solve_stage3_v5_real_result.json").read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "blocked_by_real_panel_gate")
        self.assertEqual(report["candidate_count"], 0)
        self.assertEqual(report["top3"], [])
        self.assertTrue(report["engine_unchanged"])


if __name__ == "__main__":
    unittest.main()

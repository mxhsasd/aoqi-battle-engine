"""Batch comparisons must not silently replace a completed first battle."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import replay_diff


class ReplayDiffSelectionTests(unittest.TestCase):
    def run_comparison(self, *options):
        def report(battle_id, hp):
            return {
                "bi": battle_id,
                "win": 0,
                "or": {"team": [{"id": 0, "players": [{"cts": [
                    {"id": 7, "raceId": 999999, "maxHp": hp, "hp": hp}
                ]}]}]},
                "fr": [{"rl": [{"orrt": 1, "cti": 0, "cci": 7, "si": 100001}]}],
            }

        seen = []

        def compare(bundle, *args, **kwargs):
            seen.append(bundle.raw_br["bi"])
            return {
                "official_winner": 0, "engine_winner": 0, "winner_matches": True,
                "official_actions": 1, "engine_actions": 1,
                "first_divergence": None, "missing_stats": [],
            }

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "battles.json"
            path.write_text(json.dumps({"reports": [report(101, 100), report(102, 150)]}),
                            encoding="utf-8")
            with patch.object(sys, "argv", ["replay_diff.py", str(path), *options]), \
                    patch.object(replay_diff, "compare_bundle", side_effect=compare), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(replay_diff.main(), 0)
        return seen

    def test_batch_defaults_preserve_each_raw_report(self):
        self.assertEqual(self.run_comparison(), [101, 102])

    def test_explicit_exact_selection_remains_supported(self):
        self.assertEqual(self.run_comparison("--exact-report-index"), [101, 102])

    def test_legacy_replacement_requires_explicit_opt_in(self):
        self.assertEqual(self.run_comparison("--legacy-report-selection"), [102, 102])


if __name__ == "__main__":
    unittest.main()

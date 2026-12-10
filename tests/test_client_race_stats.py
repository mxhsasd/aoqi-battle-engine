import csv
import json
import re
import statistics
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import engine.data_loader as loader


ROOT = Path(__file__).resolve().parents[1]
TARGETS = {
    3194: "天启天将·马超",
    3197: "创界天启·昆仑",
    3231: "钻天鼠·卢方",
    6295: "[神运]永沦终湮·路因加德",
}


def normalized_name(name):
    return re.sub(r"^\[[^]]+\]", "", name).strip()


class ClientRaceStatsTests(unittest.TestCase):
    def test_calibration_multipliers_are_dimension_specific_medians(self):
        with (ROOT / "data/client_tables/01_精灵种族值.csv").open(
                encoding="utf-8-sig", newline="") as stream:
            race_by_name = {normalized_name(row["名称"]): row for row in csv.DictReader(stream)}
        pets = loader.load_pet_stats()["pets"]
        numerator_denominator = {
            "hp": ("hp", lambda row: float(row["生命种族"])),
            "atk": ("atk", lambda row: max(float(row["超物攻种族"]), float(row["超魔攻种族"]))),
            "def_val": ("def_val", lambda row: max(float(row["超物防种族"]), float(row["超魔防种族"]))),
            "speed": ("speed", lambda row: float(row["速度种族"])),
        }
        for dimension, (stat, denominator) in numerator_denominator.items():
            ratios = []
            for name, panel in pets.items():
                row = race_by_name[normalized_name(name)]
                base = denominator(row)
                if panel[stat] > 0 and base > 0:
                    ratios.append(panel[stat] / base)
            with self.subTest(dimension=dimension):
                self.assertEqual(len(ratios), 154)
                self.assertAlmostEqual(
                    loader._RACE_STAT_MULTIPLIERS[dimension], statistics.median(ratios), places=12
                )

    def test_utf8_bom_race_table_is_cached(self):
        headers = ["种族ID", "名称"]
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "races.csv"
            with path.open("w", encoding="utf-8-sig", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=headers)
                writer.writeheader()
                writer.writerow({"种族ID": "123", "名称": "测试精灵"})
            with patch.object(loader, "CLIENT_RACE_STATS_PATH", path), \
                    patch.object(loader, "_CLIENT_RACE_STATS_CACHE", None):
                first = loader.load_client_race_stats()
                second = loader.load_client_race_stats()
                self.assertIs(first, second)
                self.assertEqual(first["by_race_id"]["123"]["名称"], "测试精灵")

    def test_replay_24_missing_races_load_all_panel_dimensions(self):
        cts = []
        for index, (race_id, name) in enumerate(TARGETS.items(), start=1):
            cts.append({"id": index, "raceId": race_id, "name": name, "attr": "21",
                        "maxHp": 1_000_000, "hp": 1_000_000})
        report = {"or": {"sn": "", "team": [
            {"id": 0, "players": [{"cts": cts}]},
            {"id": 1, "players": [{"cts": []}]},
        ]}, "fr": []}

        with tempfile.TemporaryDirectory() as temp_dir:
            replay = Path(temp_dir) / "replay.json"
            replay.write_text(json.dumps({"reports": [report]}, ensure_ascii=False), encoding="utf-8")
            units = loader.load_battle_from_replay(str(replay)).team0_units

        races = {unit.race_id: unit for unit in units}
        with (ROOT / "data/client_tables/01_精灵种族值.csv").open(
                encoding="utf-8-sig", newline="") as stream:
            table = {int(row["种族ID"]): row for row in csv.DictReader(stream)}
        for race_id in TARGETS:
            row, unit = table[race_id], races[race_id]
            with self.subTest(race_id=race_id):
                self.assertIn("stats_loaded", unit.flags)
                self.assertIn("stats_race_table", unit.flags)
                self.assertNotIn("stats_missing", unit.flags)
                self.assertEqual(unit.patk, float(row["超物攻种族"]) * loader._RACE_STAT_MULTIPLIERS["atk"])
                self.assertEqual(unit.matk, float(row["超魔攻种族"]) * loader._RACE_STAT_MULTIPLIERS["atk"])
                self.assertEqual(unit.pdef, float(row["超物防种族"]) * loader._RACE_STAT_MULTIPLIERS["def_val"])
                self.assertEqual(unit.mdef, float(row["超魔防种族"]) * loader._RACE_STAT_MULTIPLIERS["def_val"])
                self.assertEqual(unit.atk, max(unit.patk, unit.matk))
                self.assertEqual(unit.def_val, max(unit.pdef, unit.mdef))
                self.assertEqual(unit.speed, float(row["速度种族"]) * loader._RACE_STAT_MULTIPLIERS["speed"])
                self.assertEqual(unit.hit_rate, float(row["命中率"]))
                self.assertEqual(unit.dodge_rate, float(row["闪避率"]))
                self.assertEqual(unit.pierce_rate, float(row["破击率"]))
                self.assertEqual(unit.block_rate, float(row["格挡率"]))
                self.assertEqual(unit.crit_rate, float(row["暴击率"]))
                self.assertEqual(unit.anti_crit_rate, float(row["防暴率"]))

    def test_official_identity_prevents_polluted_race_panel_fallback(self):
        db = loader.load_pet_stats()
        for name, expected in db["pets"].items():
            with self.subTest(name=name):
                self.assertEqual(loader.lookup_pet_stats(0, name), expected)

        for race_id in (5214, 5224, 5251, 5259, 6236, 6197, 6198):
            official = loader.lookup_client_race_record(race_id)
            stats = loader.lookup_pet_stats(race_id, "unmatched name")
            with self.subTest(race_id=race_id):
                self.assertIsNotNone(official)
                self.assertIsNotNone(stats)
                self.assertEqual(stats["canonical_name"], loader._norm_pet_name(official["名称"]))

    def test_official_skin_parent_links_are_loaded(self):
        self.assertEqual(loader.lookup_client_skin_parent(6237), 6236)
        self.assertEqual(loader.lookup_client_skin_parent(7682), 7666)
        self.assertEqual(loader.lookup_client_skin_parent(7356), 7355)
        self.assertIsNone(loader.lookup_client_skin_parent(166852))
        self.assertEqual(
            loader.lookup_pet_stats(7356, "灵初秩序追击者")["canonical_name"],
            "恒规秩序·龙尊",
        )

    def test_zero_stat_legacy_forms_keep_panel_alias_fallback(self):
        self.assertEqual(
            loader.lookup_pet_stats(166932, "昆山玉碎凤凰叫·修尔")["canonical_name"],
            "夜影狼主·修尔",
        )
        self.assertEqual(
            loader.lookup_pet_stats(166852, "桃蕊拂剑·火次元")["canonical_name"],
            "炎统焚寂·次元龙",
        )

    def test_unlisted_race_keeps_missing_fallback(self):
        with patch.object(loader, "load_pet_stats", return_value={
                "pets": {}, "by_race_id": {}, "alias_to_canonical": {}}), \
                patch.object(loader, "load_trial_stats", return_value={}):
            self.assertIsNone(loader.lookup_pet_stats(999999, "not in client table"))

    def test_official_row_without_any_panel_values_remains_missing(self):
        with patch.object(loader, "load_pet_stats", return_value={
                "pets": {}, "by_race_id": {}, "alias_to_canonical": {}}), \
                patch.object(loader, "load_trial_stats", return_value={}):
            self.assertIsNone(loader.lookup_pet_stats(166196, "纯白伊甸·恩德"))


if __name__ == "__main__":
    unittest.main()

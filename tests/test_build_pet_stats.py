import unittest

from tools.build_pet_stats import build_index_alias_map, build_race_id_map


class BuildPetStatsTests(unittest.TestCase):
    def test_shared_skill_ids_do_not_merge_race_id_identity(self):
        pets = {"鸣戾惊雷·噩礼丝": {}, "真实主体": {}}
        official = {
            "6236": {"名称": "真理刻识·图鲁斯"},
            "6237": {"名称": "冬夜如歌·图鲁斯"},
            "7228": {"名称": "[灵初]鸣戾惊雷·噩礼丝"},
            "7229": {"名称": "华歌错梦·噩礼丝"},
            "7230": {"名称": "女巫药药·噩礼丝"},
            "4263": {"名称": "暴戾之雷·噩礼丝"},
            "4264": {"名称": "华歌错梦·噩礼丝"},
            "5214": {"名称": "[神运]无上尘绝·无敌"},
            "5215": {"名称": "真实主体"},
        }
        rows = [
            (6236, "鸣戾惊雷·噩礼丝", "shared-passive"),
            (6237, "鸣戾惊雷·噩礼丝", "shared-passive"),
            (7228, "鸣戾惊雷·噩礼丝", "shared-passive"),
            (7229, "鸣戾惊雷·噩礼丝", "shared-passive"),
            (7230, "鸣戾惊雷·噩礼丝", "shared-passive"),
            (4264, "鸣戾惊雷·噩礼丝", "shared-passive"),
            (5214, "鸣戾惊雷·噩礼丝", "shared-passive"),
            (5215, "真实主体", "shared-passive"),
            (5215, "真实主体", "different-skill"),
        ]

        self.assertEqual(
            build_race_id_map(
                rows,
                pets,
                official,
                {"7229": "7228", "7230": "7229", "4264": "4263"},
            ),
            {
                "7228": "鸣戾惊雷·噩礼丝",
                "7229": "鸣戾惊雷·噩礼丝",
                "7230": "鸣戾惊雷·噩礼丝",
                "5215": "真实主体",
            },
        )

    def test_skin_cycles_and_unknown_ids_do_not_inherit_a_panel(self):
        self.assertEqual(
            build_race_id_map(
                [(1, "Skin", "shared")],
                {"Canonical": {}},
                {"1": {"名称": "Skin"}, "2": {"名称": "Parent"}},
                {"1": "2", "2": "1"},
            ),
            {},
        )

    def test_index_alias_requires_a_single_canonical_for_the_skill_group(self):
        pets = {"Canonical A": {}, "Canonical B": {}}
        source_aliases = {"Known skin": "Canonical A"}
        rows = [
            (1, "Canonical A", "shared-a"),
            (2, "Known skin", "shared-a"),
            (3, "Legacy skin", "shared-a"),
            (4, "Canonical A", "ambiguous"),
            (5, "Canonical B", "ambiguous"),
            (6, "Unsafe legacy skin", "ambiguous"),
        ]
        self.assertEqual(
            build_index_alias_map(rows, pets, source_aliases),
            {"Legacy skin": "Canonical A"},
        )


if __name__ == "__main__":
    unittest.main()

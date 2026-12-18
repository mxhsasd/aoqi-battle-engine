import unittest

from engine.data_loader import load_pet_stats, lookup_client_skin_parent
from engine.skills.bwiki_auto import BwikiAutoHandler
from engine.skills.core_pets import (
    ElisiHandler,
    FireDimDragonHandler,
    OrderLongzunHandler,
    TulusHandler,
    WangzheLongzunHandler,
)
from engine.skills.registry import DEFAULT_HANDLER, get_handler_for_unit
from engine.skills.shenyun_p15 import ShenyunCiyuan5259Handler
from engine.skills.shenyun_p25 import ShenyunWudi5214Handler


class HandlerIdentityRoutingTests(unittest.TestCase):
    def test_tulus_route_is_limited_to_official_body_and_skin(self):
        self.assertIsInstance(get_handler_for_unit(6236, "[神运]真理刻识·图鲁斯"), TulusHandler)
        self.assertIsInstance(get_handler_for_unit(6237, "冬夜如歌·图鲁斯"), TulusHandler)
        self.assertIsInstance(get_handler_for_unit(0, "冬夜如歌·图鲁斯"), TulusHandler)
        self.assertIsNot(get_handler_for_unit(0, "鸣戾惊雷·噩礼丝"), TulusHandler)
        self.assertIsInstance(get_handler_for_unit(7228, "[灵初]鸣戾惊雷·噩礼丝"), ElisiHandler)
        self.assertIsInstance(get_handler_for_unit(7229, "华歌错梦·噩礼丝"), ElisiHandler)
        self.assertIsInstance(get_handler_for_unit(7230, "女巫药药·噩礼丝"), ElisiHandler)
        for race_id in (4264, 5984):
            with self.subTest(race_id=race_id):
                self.assertIsNot(get_handler_for_unit(race_id), TulusHandler)
                self.assertIsNot(get_handler_for_unit(race_id), ElisiHandler)

        by_race_id = load_pet_stats()["by_race_id"]
        misrouted = []
        for race_id, canonical in by_race_id.items():
            if canonical != "鸣戾惊雷·噩礼丝":
                continue
            if int(race_id) == 6236 or lookup_client_skin_parent(int(race_id)) == 6236:
                continue
            if isinstance(get_handler_for_unit(int(race_id)), TulusHandler):
                misrouted.append(race_id)
        self.assertEqual(misrouted, [])

    def test_independent_subjects_do_not_inherit_longzun_handler(self):
        for race_id, name in (
            (5238, "[神运]神权王者·龙尊"),
            (5406, "[神运]灼天焚寂·次元龙"),
            (5669, "[神运]掣电霆凰·诺亚"),
            (6197, "[神运]双生并耀·诺雅"),
            (6198, "[神运]双生并耀·诺雅"),
        ):
            with self.subTest(race_id=race_id):
                self.assertIsNot(get_handler_for_unit(race_id, name), WangzheLongzunHandler)

        self.assertIsInstance(get_handler_for_unit(7666, "[灵初]至高王者·龙尊"), WangzheLongzunHandler)
        self.assertIsInstance(get_handler_for_unit(7682, "午后私享·王者"), WangzheLongzunHandler)

    def test_unrelated_bwiki_canonicals_do_not_capture_independent_subjects(self):
        for race_id, name in (
            (6435, "[神运]奇迹祝愿·蜜蕊可"),
            (6442, "[神运]奇迹愿主·蜜蕊可"),
            (5251, "[神运]皓光龙魂·光明王"),
        ):
            with self.subTest(race_id=race_id):
                handler = get_handler_for_unit(race_id, name)
                self.assertNotIsInstance(handler, (TulusHandler, WangzheLongzunHandler, BwikiAutoHandler))
                self.assertIs(handler, DEFAULT_HANDLER)
        self.assertIsInstance(
            get_handler_for_unit(5214, "[神运]无上尘绝·无敌"),
            ShenyunWudi5214Handler,
        )
        self.assertIsInstance(
            get_handler_for_unit(5259, "[神运]统界次元·龙尊"),
            ShenyunCiyuan5259Handler,
        )

    def test_workbook_verified_derived_form_keeps_its_owner_handler(self):
        self.assertIsInstance(get_handler_for_unit(7356, "灵初秩序追击者"), OrderLongzunHandler)

    def test_unlinked_zero_stat_aliases_do_not_assign_a_handler(self):
        self.assertIs(get_handler_for_unit(166852, "桃蕊拂剑·火次元"), DEFAULT_HANDLER)
        self.assertIs(get_handler_for_unit(166932, "昆山玉碎凤凰叫·修尔"), DEFAULT_HANDLER)


if __name__ == "__main__":
    unittest.main()

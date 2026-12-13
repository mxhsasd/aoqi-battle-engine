"""6581 漏注册修复 + 16_同源外观派生关系.csv 惰性本体回退单测。"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine.skills.registry import get_handler_for_unit  # noqa: E402
from engine.data_loader import (  # noqa: E402
    lookup_client_skin_parent,
    load_client_non_skin_derived_ids,
)
from engine.runner import LONGZUN_AWAKENING_RID_FP  # noqa: E402


class TestBuxiu6581(unittest.TestCase):
    def test_6581_registered_to_buxiu(self):
        h = get_handler_for_unit(6581)
        self.assertEqual(type(h).__name__, "BuxiuHandler")
        # 与 6582/6583 同一 handler 实例
        self.assertIs(h, get_handler_for_unit(6582))
        self.assertIs(h, get_handler_for_unit(6583))

    def test_6581_in_longzun_awakening_fp(self):
        self.assertIn(6581, LONGZUN_AWAKENING_RID_FP)
        self.assertEqual(LONGZUN_AWAKENING_RID_FP[6581], 32488)

    def test_6583_skin_falls_back_to_6581_body(self):
        # 6583 幸运星星·不休 -> 皮肤 -> 回退 6581 本体 handler
        self.assertEqual(lookup_client_skin_parent(6583), 6581)
        self.assertEqual(type(get_handler_for_unit(6583)).__name__, "BuxiuHandler")


class TestSkinFallback(unittest.TestCase):
    def test_typical_skin_parent_mapping(self):
        # 16 表中典型皮肤在数据层的本体映射（handler 回退见各本体 handler 单测）
        self.assertEqual(lookup_client_skin_parent(7391), 7390)
        # 166852 不是皮肤派生，无本体父级
        self.assertIsNone(lookup_client_skin_parent(166852))

    def test_explicit_special_form_not_overridden(self):
        # 6586 是另一只 [灵初]无尽天命·我自不休，走 BuxiuDescentAutoHandler，
        # 不能被 6581 的 BuxiuHandler 覆盖。
        h6586 = get_handler_for_unit(6586)
        self.assertNotEqual(type(h6586).__name__, "BuxiuHandler")

    def test_non_skin_derived_not_auto_merged(self):
        # “旧版/召唤或其他派生” 不得被当作皮肤自动并入本体 handler。
        non_skin = load_client_non_skin_derived_ids()
        for rid in (6624, 7233, 7235, 7320, 7356, 7398, 7435):
            self.assertIn(rid, non_skin)
        # 皮肤不在“非皮肤派生”集合里
        self.assertNotIn(7391, non_skin)
        self.assertNotIn(6583, non_skin)


if __name__ == "__main__":
    unittest.main()

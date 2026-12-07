import csv
import unittest
from pathlib import Path

from engine.models import ATTR_CODE_TO_NAME, COUNTER_MAP, check_attr_relation


class AttributeMatrixTests(unittest.TestCase):
    def test_all_supported_attributes_match_official_matrix(self):
        path = Path(__file__).resolve().parents[1] / "data/client_tables/08_属性克制矩阵.csv"
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = {row["属性ID"]: row for row in csv.DictReader(stream)}

        for attack_id, attack_name in ATTR_CODE_TO_NAME.items():
            strong = set()
            for target_id, target_name in ATTR_CODE_TO_NAME.items():
                # CSV headings count array positions from 1; attribute IDs index from 0.
                coefficient = float(rows[attack_id][f"系数{int(target_id) + 1}"])
                expected = (coefficient > 1.0, coefficient < 1.0)
                with self.subTest(attack=attack_name, target=target_name):
                    self.assertEqual(check_attr_relation(attack_id, target_id), expected)
                    self.assertEqual(check_attr_relation(attack_name, target_name), expected)
                if coefficient > 1.0:
                    strong.add(target_name)
            self.assertEqual(COUNTER_MAP[attack_name], strong)

    def test_spirit_and_fire_relations(self):
        for target in ("神光", "神暗"):
            self.assertEqual(check_attr_relation("神灵", target), (True, False))
            self.assertEqual(check_attr_relation(target, "神灵"), (False, True))
        for target in ("神火", "神幻"):
            self.assertEqual(check_attr_relation("神灵", target), (False, True))
            self.assertEqual(check_attr_relation(target, "神灵"), (True, False))
        for target in ("神水", "神草"):
            self.assertEqual(check_attr_relation("神灵", target), (False, False))
            self.assertEqual(check_attr_relation(target, "神灵"), (False, False))


if __name__ == "__main__":
    unittest.main()

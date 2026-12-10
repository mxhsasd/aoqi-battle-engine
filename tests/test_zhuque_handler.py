import unittest

from engine.skills.core_pets import ZhuqueHandler
from engine.skills.registry import get_handler_for_unit


class ZhuqueHandlerTests(unittest.TestCase):
    def test_registered_handler_uses_official_normal_and_super_multipliers(self):
        handler = get_handler_for_unit(5412, "[神运]火羽仙姬·朱雀")
        self.assertIsInstance(handler, ZhuqueHandler)

        self.assertEqual(handler.get_skill_spec(None, None, False).mult_pct, 200.0)
        self.assertEqual(handler.get_skill_spec(None, None, True).mult_pct, 300.0)


if __name__ == "__main__":
    unittest.main()

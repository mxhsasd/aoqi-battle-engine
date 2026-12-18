import random
import unittest

from engine.models import Unit
from engine.runner import BattleEngine


class JiContractBorrowTests(unittest.TestCase):
    def test_super_combo_uses_contract_skill_and_preserves_actor_identity(self):
        ji = Unit(
            1, 7532, "[灵初]万始归终·极", 0, 0, 0, vigour=130,
            skill_ids={"normal": 107532, "super": 207532},
        )
        noah = Unit(
            2, 6877, "厨魂激燃·诺亚", 0, 1, 0, is_contract=True,
            skill_ids={"normal": 106877, "super": 206877},
        )
        enemy = Unit(3, 999991, "target", 1, 0, 0,
                     hp=10_000_000, hp_max=10_000_000)
        battle = BattleEngine([ji, noah], [enemy], rng=random.Random(42))
        battle._phase_battle_enter()
        battle._run_full_turn(0, ji)

        steps = [step for step in battle.log.steps if step.actor_uid == ji.uid]
        self.assertEqual([(step.actor_race_id, step.skill_id) for step in steps],
                         [(7532, 207532), (7532, 206877)])
        self.assertTrue(all(step.is_super for step in steps))
        self.assertEqual(ji.race_id, 7532)
        self.assertEqual(ji.skill_ids["super"], 207532)

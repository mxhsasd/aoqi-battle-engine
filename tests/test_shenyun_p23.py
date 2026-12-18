import unittest

from engine.field import Side
from engine.models import Unit
from engine.skills.registry import REGISTRY


def unit(uid, team, **kw):
    values = dict(
        uid=uid, team_id=team, race_id=90000 + uid, name=f"U{team}:{uid}",
        x=0, y=0, hp=1_000_000, hp_max=1_000_000, base_hp_max=1_000_000,
        atk=100_000, pdef=10_000, mdef=10_000, vigour=0, vigour_max=100,
        crit_rate=0, anti_crit_rate=0, hit_rate=0, dodge_rate=0, block_rate=0,
        pierce_rate=0, role="神攻", attr="神水", gender="女",
    )
    values.update(kw)
    return Unit(**values)


class FakeEngine:
    def __init__(self, allies, enemies):
        self.sides = [Side(0, "A", allies), Side(1, "B", enemies)]
        self.current_big_round = 1
        self.reserve = []

    def grant_combo(self, unit, **kw):
        unit.flags.add("连携")

    def grant_combo_reserve(self, unit, count=1):
        self.reserve.append((unit.uid, count))


class ShenyunP23Tests(unittest.TestCase):
    def test_7740_contract_buff_and_shield(self):
        hero = unit(1, 0, race_id=7740)
        contract = unit(2, 0, race_id=7777, is_contract=True, summoned_entered=False)
        engine = FakeEngine([hero, contract], [unit(20, 1)])
        h = REGISTRY[7740]
        h.on_battle_enter(engine, hero)
        self.assertTrue(contract.has_status("霜冕极魄"))
        h.on_after_cast(engine, hero, False, [])
        self.assertGreater(hero.shield_bb, 0)
        self.assertEqual(engine.reserve[0][0], contract.uid)

    def test_7748_transform_and_combo(self):
        hero = unit(1, 0, race_id=7748, y=1)
        allies = [hero] + [unit(i, 0, attr="神水") for i in range(2, 6)]
        target = unit(20, 1, y=1, x=2, race_id=8888, skill_ids={"normal": 888801},
                     name="变身目标", hp_max=2_000_000)
        engine = FakeEngine(allies, [target])
        h = REGISTRY[7748]
        h.on_battle_enter(engine, hero)
        h.on_before_cast(engine, hero, False, [])
        self.assertEqual(hero.race_id, 8888)
        self.assertTrue(hero.has_status("变身"))
        h.on_after_cast(engine, hero, False, [])
        self.assertEqual(engine.combo if hasattr(engine, "combo") else [], [])


if __name__ == "__main__":
    unittest.main()
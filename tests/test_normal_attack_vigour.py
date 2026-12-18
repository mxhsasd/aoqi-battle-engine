"""X23：非灵初普攻回气以实际命中为前提，并与受击回气分开。

同时覆盖独立假人和星冕圣王复制后的神运形态；复制视图走真实的变身钩子，
不是把同一个 Unit 换一个名字冒充独立对象。
"""

import unittest

from engine.models import Unit
from engine.runner import BattleEngine


DUMMY_NAME = "[神运]木桩"


def make_unit(uid, race_id, name, team, *, vigour=50, role="", **kw):
    defaults = dict(
        hp=1_000_000.0,
        hp_max=1_000_000.0,
        base_hp_max=1_000_000.0,
        atk=100_000.0,
        patk=100_000.0,
        def_val=0.0,
        vigour=vigour,
        vigour_max=130,
        hit_rate=0.0,
        dodge_rate=0.0,
        crit_rate=0.0,
        block_rate=0.0,
        role=role,
    )
    defaults.update(kw)
    return Unit(uid=uid, race_id=race_id, name=name, team_id=team,
                x=0, y=0, **defaults)


class X23DummyVigourTests(unittest.TestCase):
    def _engine(self, view):
        """返回 (engine, 出手方, 受击假人)；两种视图的后续初始气势相同。"""
        if view == "independent":
            attacker = make_unit(1, 9002, DUMMY_NAME, 0, vigour=50,
                                 role="神攻", dodge_rate=0.0)
            defender = make_unit(90, 9001, "木桩", 1, vigour=40,
                                 role="神攻", dodge_rate=0.0)
            return BattleEngine([attacker], [defender]), attacker, defender

        self.assertEqual(view, "copied")
        seer = make_unit(1, 6658, "[灵初]星冕圣王·帝释天", 0, vigour=100,
                         role="神攻")
        donor = make_unit(90, 9002, DUMMY_NAME, 1, vigour=50,
                          role="神攻", dodge_rate=0.0)
        engine = BattleEngine([seer], [donor])
        # 用星冕圣王的真实超杀完成复制，随后由复制形态接手后续出手。
        engine._execute_cast(seer, force_normal=False, fbs=False, pr=1)
        self.assertTrue(engine.log.steps[-1].is_super)
        self.assertEqual((seer.race_id, seer.name), (9002, DUMMY_NAME))
        self.assertFalse(seer.is_lingchu())
        self.assertEqual(seer.vigour, 100)  # 复制命中已修：不留在 50/0。
        self.assertTrue(seer.combo_ready)

        # 归一到同一出手前状态，分别验证命中、落空、免疫与满气受击。
        seer.vigour = 50
        donor.vigour = 40
        donor.hp = donor.hp_max  # 撤销复制超杀已造成的伤害，单独观察后续出手。
        donor.dodge_rate = 0.0
        donor.shield_att = 0.0
        donor.immunity = 0
        return engine, seer, donor

    def _cast(self, engine, attacker, *, pr=2, force_normal=False):
        engine._execute_cast(attacker, force_normal=force_normal, fbs=False, pr=pr)
        return engine.log.steps[-1]

    def _assert_next_cast(self, engine, attacker, *, is_super, pr=3):
        step = self._cast(engine, attacker, pr=pr)
        self.assertEqual(step.is_super, is_super)

    def test_hit_grants_fifty_to_attacker_and_twentyfive_to_victim_separately(self):
        for view in ("independent", "copied"):
            with self.subTest(view=view):
                engine, attacker, defender = self._engine(view)
                step = self._cast(engine, attacker)
                hit = step.hits[0]

                self.assertFalse(step.is_super)
                self.assertFalse(hit.dodged)
                self.assertFalse(hit.immune)
                self.assertGreater(hit.to_hp, 0.0)
                self.assertEqual(defender.hp, 1_000_000.0 - hit.to_hp)
                self.assertEqual(attacker.vigour, 100)  # 普攻命中回气 +50。
                self.assertEqual(defender.vigour, 65)   # 受击方独立回气 +25。
                self._assert_next_cast(engine, attacker, is_super=True)

    def test_miss_keeps_fifty_and_next_cast_stays_normal(self):
        for view in ("independent", "copied"):
            with self.subTest(view=view):
                engine, attacker, defender = self._engine(view)
                defender.dodge_rate = 1.0
                step = self._cast(engine, attacker)
                hit = step.hits[0]

                self.assertFalse(step.is_super)
                self.assertTrue(hit.dodged)
                self.assertFalse(hit.immune)
                self.assertEqual(hit.to_hp, 0.0)
                self.assertEqual(defender.hp, 1_000_000.0)
                self.assertEqual(attacker.vigour, 50)  # 回修前为 100，会误放超杀。
                self.assertEqual(defender.vigour, 40)  # 落空也不触发受击回气。
                self._assert_next_cast(engine, attacker, is_super=False)
                self.assertEqual(attacker.vigour, 50)  # 下一轮仍然落空。
                self.assertEqual(defender.vigour, 40)

    def test_immune_counts_as_landed_for_attacker_but_deals_no_damage(self):
        for view in ("independent", "copied"):
            with self.subTest(view=view):
                engine, attacker, defender = self._engine(view)
                defender.immunity = 1
                step = self._cast(engine, attacker)
                hit = step.hits[0]

                self.assertFalse(hit.dodged)
                self.assertTrue(hit.immune)
                self.assertEqual(hit.to_hp, 0.0)
                self.assertEqual(defender.hp, 1_000_000.0)
                self.assertEqual(attacker.vigour, 100)  # 命中免疫不等于落空。
                self.assertEqual(defender.vigour, 40)   # 未掉血，不回气。
                self._assert_next_cast(engine, attacker, is_super=True)

    def test_shield_absorbing_all_damage_still_grants_attack_vigour(self):
        for view in ("independent", "copied"):
            with self.subTest(view=view):
                engine, attacker, defender = self._engine(view)
                defender.shield_att = 1_000_000_000.0
                step = self._cast(engine, attacker)
                hit = step.hits[0]

                self.assertFalse(hit.dodged)
                self.assertFalse(hit.immune)
                self.assertEqual(hit.to_hp, 0.0)
                self.assertEqual(defender.hp, 1_000_000.0)
                self.assertEqual(attacker.vigour, 100)
                self.assertEqual(defender.vigour, 40)  # 护盾全吸收：受击方未掉血。
                self._assert_next_cast(engine, attacker, is_super=True)

    def test_victim_already_at_cap_stays_capped_while_attacker_gains(self):
        for view in ("independent", "copied"):
            with self.subTest(view=view):
                engine, attacker, defender = self._engine(view)
                defender.vigour = 130
                step = self._cast(engine, attacker)
                hit = step.hits[0]

                self.assertGreater(hit.to_hp, 0.0)
                self.assertEqual(attacker.vigour, 100)
                self.assertEqual(defender.vigour, 130)
                self._assert_next_cast(engine, attacker, is_super=True)

    def test_forced_normal_miss_at_high_vigour_does_not_reach_one_hundred_thirty(self):
        for view in ("independent", "copied"):
            for landed in (False, True):
                with self.subTest(view=view, landed=landed):
                    engine, attacker, defender = self._engine(view)
                    attacker.vigour = 100
                    defender.dodge_rate = 0.0 if landed else 1.0
                    step = self._cast(engine, attacker, force_normal=True)

                    self.assertFalse(step.is_super)
                    self.assertEqual(step.hits[0].dodged, not landed)
                    self.assertEqual(attacker.vigour, 130 if landed else 100)


if __name__ == "__main__":
    unittest.main()

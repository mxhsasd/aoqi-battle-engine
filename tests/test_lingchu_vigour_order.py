"""X01：同排赠气先于灵初保底回气；附可审计的气势事件。"""

import unittest

from engine.models import Unit
from engine.runner import BattleEngine


MIMENGLI_NAME = "[神运]神拾忆梦·弥梦离"
DAQIAO_NAME = "[灵初]芙蓉国色·大乔"


def make_unit(uid, race_id, name, team=0, *, x=0, y=0, **kw):
    kw.setdefault("summoned_entered", True)
    return Unit(uid, race_id, name, team, x, y, **kw)


def make_mimengli(uid=10, *, team=0, x=1, y=0, **kw):
    return make_unit(uid, 5419, MIMENGLI_NAME, team, x=x, y=y, vigour=0, **kw)


def make_lingchu(uid, name, *, team=0, x=0, y=0, vigour=0, **kw):
    return make_unit(uid, 9001, f"[灵初]{name}", team, x=x, y=y,
                     vigour=vigour, vigour_max=130, **kw)


class LingchuVigourOrderTests(unittest.TestCase):
    def test_gift_then_floor_for_initial_values_and_both_unit_orders(self):
        expected = {0: 100, 50: 100, 100: 130, 120: 130, 130: 130}
        gift_expect = {
            0: (0, 50), 50: (50, 100), 100: (100, 130),
            120: (120, 130), 130: (130, 130),
        }
        enemy = make_unit(90, 9001, "[灵初]木桩", team=1, vigour=0, vigour_max=130)
        for initial in expected:
            for recipient_first in (False, True):
                with self.subTest(initial=initial, recipient_first=recipient_first):
                    daqiao = make_unit(
                        1, 7111, DAQIAO_NAME, x=2, y=0, attr="23", role="神攻",
                        vigour=initial, vigour_max=130,
                    )
                    mimengli = make_mimengli(uid=2, x=1, y=0)
                    team0 = [daqiao, mimengli] if recipient_first else [mimengli, daqiao]
                    engine = BattleEngine(team0, [enemy])
                    engine._phase_big_round_start(2)

                    self.assertEqual(daqiao.vigour, expected[initial])
                    events = [e for e in engine.log.vigour_events if e.uid == daqiao.uid]
                    self.assertEqual([e.kind for e in events], ["200057", "200077"])
                    gift, floor = events
                    self.assertEqual((gift.before, gift.after), gift_expect[initial])
                    self.assertEqual(gift.delta, gift.after - gift.before)
                    self.assertEqual(gift.source_uid, mimengli.uid)
                    self.assertEqual(gift.big_round, 2)
                    self.assertEqual((floor.before, floor.after),
                                     (gift_expect[initial][1], expected[initial]))
                    self.assertEqual(floor.delta, floor.after - floor.before)
                    self.assertEqual(floor.source_uid, daqiao.uid)

    def test_only_other_living_units_in_the_same_row_receive_one_gift(self):
        giver = make_mimengli(uid=1, x=1, y=1)
        same_a = make_lingchu(2, "同排甲", x=0, y=1, vigour=0)
        same_b = make_lingchu(3, "同排乙", x=2, y=1, vigour=10)
        other_row = make_lingchu(4, "前排", x=0, y=0, vigour=20)
        enemy = make_lingchu(90, "敌阵同排", team=1, x=2, y=1, vigour=0)
        engine = BattleEngine([giver, same_a, same_b, other_row], [enemy])
        engine._phase_big_round_start(2)

        events = engine.log.vigour_events
        gifts = [e for e in events if e.kind == "200057"]
        self.assertEqual({e.uid for e in gifts}, {same_a.uid, same_b.uid})
        self.assertTrue(all(e.source_uid == giver.uid for e in gifts))
        self.assertEqual(len(gifts), 2)  # 每位同排其他存活者恰一次，不含赠者/异排/敌阵。

        for ally, expected_after, gift_before, gift_after in (
            (same_a, 100, 0, 50),
            (same_b, 100, 10, 60),
        ):
            with self.subTest(uid=ally.uid):
                trace = [e for e in events if e.uid == ally.uid]
                self.assertEqual([e.kind for e in trace], ["200057", "200077"])
                self.assertEqual((trace[0].before, trace[0].after),
                                 (gift_before, gift_after))
                self.assertEqual(trace[1].after, expected_after)
                self.assertEqual(ally.vigour, expected_after)

        for unit, amount_before, kinds, final_vigour in (
            (other_row, 20, ["200077"], 100),
            (enemy, 0, ["200077"], 100),
            (giver, 0, [], 0),  # 神运赠者既不获赠，也不是灵初保底对象。
        ):
            with self.subTest(no_gift_uid=unit.uid):
                trace = [e for e in events if e.uid == unit.uid]
                self.assertEqual([e.kind for e in trace], kinds)
                if trace:
                    self.assertEqual(trace[0].before, amount_before)
                self.assertEqual(unit.vigour, final_vigour)

    def test_round_one_only_gifts_then_round_two_gifts_before_floor(self):
        giver = make_mimengli(uid=1, x=1, y=0)
        daqiao = make_unit(
            2, 7111, DAQIAO_NAME, x=2, y=0, attr="23", role="神攻",
            vigour=10, vigour_max=130,
        )
        enemy = make_unit(90, 9001, "[灵初]木桩", team=1, vigour=0, vigour_max=130)
        engine = BattleEngine([giver, daqiao], [enemy])

        engine._phase_big_round_start(1)
        first_round = [e for e in engine.log.vigour_events if e.uid == daqiao.uid]
        self.assertEqual([e.kind for e in first_round], ["200057"])
        self.assertEqual((first_round[0].big_round, first_round[0].before,
                          first_round[0].after), (1, 10, 60))
        self.assertEqual(daqiao.vigour, 60)

        engine._phase_big_round_start(2)
        second_round = [e for e in engine.log.vigour_events
                        if e.uid == daqiao.uid and e.big_round == 2]
        self.assertEqual([e.kind for e in second_round], ["200057", "200077"])
        self.assertEqual((second_round[0].before, second_round[0].after), (60, 110))
        self.assertEqual((second_round[1].before, second_round[1].after), (110, 110))
        self.assertEqual(daqiao.vigour, 110)

    def test_super_payment_and_first_hit_damage_are_traceable(self):
        daqiao = make_unit(
            1, 7111, DAQIAO_NAME, x=1, y=0, attr="23", role="神攻",
            vigour=130, vigour_max=130, crit_rate=0.0, hit_rate=0.0,
        )
        mimengli = make_mimengli(uid=2, x=0, y=0)
        enemy = make_unit(
            90, 9001, "木桩", team=1, x=0, y=0, hp=10_000_000.0,
            hp_max=10_000_000.0, base_hp_max=10_000_000.0,
            dodge_rate=0.0, block_rate=0.0, crit_rate=0.0,
        )
        engine = BattleEngine([daqiao, mimengli], [enemy])
        engine._phase_big_round_start(2)
        hp_before_cast = enemy.hp

        engine._execute_cast(daqiao, force_normal=False, fbs=False, pr=1)

        trace = [e for e in engine.log.vigour_events if e.uid == daqiao.uid]
        self.assertEqual([e.kind for e in trace], ["200057", "200077", "pay"])
        gift, floor, payment = trace
        self.assertEqual((gift.before, gift.after, gift.source_uid), (130, 130, mimengli.uid))
        self.assertEqual((floor.before, floor.after), (130, 130))
        self.assertEqual((payment.before, payment.after, payment.delta), (130, 0, -130))
        self.assertTrue(payment.is_super)
        self.assertEqual((payment.big_round, payment.uid, payment.team_id), (2, daqiao.uid, 0))
        self.assertEqual(daqiao.vigour, 0)

        step = next(s for s in engine.log.steps if s.actor_uid == daqiao.uid)
        self.assertTrue(step.is_super)
        self.assertEqual(len(step.hits), 1)
        first_hit = step.hits[0]
        self.assertEqual(first_hit.target_uid, enemy.uid)
        self.assertFalse(first_hit.dodged)
        self.assertFalse(first_hit.immune)
        self.assertGreater(first_hit.to_hp, 0.0)
        self.assertAlmostEqual(first_hit.to_hp, hp_before_cast - first_hit.hp_left, places=6)
        self.assertLess(enemy.hp, hp_before_cast)
        self.assertLessEqual(enemy.hp, first_hit.hp_left)

        # 普攻不产生超杀支付事件，避免把普通回气误记成支出。
        payments_before_normal = sum(e.kind == "pay" for e in engine.log.vigour_events)
        engine._execute_cast(daqiao, force_normal=True, fbs=False, pr=2)
        payments_after_normal = sum(e.kind == "pay" for e in engine.log.vigour_events)
        self.assertEqual(payments_before_normal, payments_after_normal)


if __name__ == "__main__":
    unittest.main()

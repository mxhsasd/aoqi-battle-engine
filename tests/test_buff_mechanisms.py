import unittest

from engine.damage import strike
from engine.models import DamageKind, StatusInstance, Unit
from engine.runner import BattleEngine
from engine.skills.registry import get_handler_for_unit


class ShishenTriggerTests(unittest.TestCase):
    def make_units(self):
        attacker = Unit(1, 99998, "attacker", 1, 0, 0, atk=100_000)
        defender = Unit(2, 6764, "薄伽丘", 0, 0, 0,
                        hp=10_000_000, hp_max=10_000_000, shield_att=250_000)
        defender.add_status(StatusInstance("噬神灵界", polarity="lingchu_pos"))
        return attacker, defender

    def hit(self, attacker, defender, kind=DamageKind.ATTACK, **kwargs):
        return strike(attacker, defender, 100.0, kind=kind, force_crit=False,
                      force_block=False, force_dodge=False, **kwargs)

    def test_only_attack_triggers_shishen_not_other_damage_kinds(self):
        for kind in DamageKind:
            with self.subTest(kind=kind):
                attacker, defender = self.make_units()
                hit = self.hit(attacker, defender, kind)
                self.assertEqual(defender.skill_budgets.get("shishen_br_cnt", 0),
                                 1 if kind == DamageKind.ATTACK else 0)
                self.assertEqual(any("触发[噬神灵界]" in message for message in hit.log),
                                 kind == DamageKind.ATTACK)

    def test_destroy_uses_regular_shield_without_temporary_shishen_layer(self):
        attacker, defender = self.make_units()
        hit = self.hit(attacker, defender, DamageKind.DESTROY)
        self.assertGreater(hit.absorbed_att, 0)
        self.assertLess(defender.shield_att, 250_000)
        self.assertNotIn("shishen_br_cnt", defender.skill_budgets)

    def test_non_attack_hits_do_not_spend_five_attack_budget(self):
        attacker, defender = self.make_units()
        for _ in range(6):
            self.hit(attacker, defender, DamageKind.DESTROY)
        self.hit(attacker, defender)
        self.assertEqual(defender.skill_budgets["shishen_br_cnt"], 1)

    def test_attack_limit_is_once_per_strike_and_five_per_big_round(self):
        attacker, defender = self.make_units()
        for _ in range(6):
            self.hit(attacker, defender, segments=3)
        self.assertEqual(defender.skill_budgets["shishen_br_cnt"], 5)
        engine = BattleEngine([defender], [attacker])
        get_handler_for_unit(6764).on_big_round_start(engine, defender, 2)
        self.hit(attacker, defender)
        self.assertEqual(defender.skill_budgets["shishen_br_cnt"], 1)


class JiZhiyuanPendingLockTests(unittest.TestCase):
    def _make_ji(self, uid=1, team_id=0, speed=1500):
        return Unit(
            uid, 7396, "[灵初]至元御寰·极", team_id, 0, 0,
            attr="神无极", hp=5_000_000, hp_max=5_000_000,
            atk=100_000, speed=speed, vigour=100,
        )

    def _make_dummy(self, uid, team_id, pos_x=0, speed=1400, resist=0.0, attr="神灵"):
        return Unit(
            uid, 99999, f"dummy_{uid}", team_id, pos_x, 0,
            attr=attr, hp=5_000_000, hp_max=5_000_000,
            atk=100_000, speed=speed, resist_point=resist,
        )

    def test_super_queues_pending_lock_for_next_actual_enemy_actor(self):
        ji = self._make_ji(uid=1, team_id=0, speed=1500)
        acted_enemy = self._make_dummy(uid=2, team_id=1, pos_x=0, speed=1600)
        next_enemy = self._make_dummy(uid=3, team_id=1, pos_x=1, speed=1400)
        engine = BattleEngine([ji], [acted_enemy, next_enemy])
        get_handler_for_unit(7396).on_battle_enter(engine, ji)

        # 敌方阵首先手完毕，轮到 7396 超杀
        engine._execute_cast_body(acted_enemy, pr=1, fbs=True)
        engine._execute_cast_body(ji, pr=2, fbs=True)

        self.assertFalse(acted_enemy.has_status("灵力枷锁"))
        self.assertFalse(next_enemy.has_status("灵力枷锁"))
        self.assertEqual(engine._next_actor_lock_pending[1], [264.0])

        # 下一位真正出手者应在出手前吃锁并跳过行动
        engine._execute_cast_body(next_enemy, pr=3, fbs=True)
        self.assertTrue(engine.log.steps[-1].action_skipped)
        self.assertEqual(engine.log.steps[-1].actor_uid, next_enemy.uid)
        self.assertEqual(engine._next_actor_lock_pending[1], [])

    def test_pending_lock_consumes_resist_point_to_negate(self):
        ji = self._make_ji(uid=1, team_id=0)
        enemy = self._make_dummy(uid=2, team_id=1, resist=300.0)
        engine = BattleEngine([ji], [enemy])
        get_handler_for_unit(7396).on_battle_enter(engine, ji)

        engine._execute_cast_body(ji, pr=1, fbs=True)
        self.assertEqual(engine._next_actor_lock_pending[1], [264.0])

        engine._execute_cast_body(enemy, pr=2, fbs=True)
        self.assertFalse(engine.log.steps[-1].action_skipped)
        self.assertAlmostEqual(enemy.resist_point, 36.0)
        self.assertEqual(engine._next_actor_lock_pending[1], [])

    def test_pending_lock_hits_extra_interrupted_actor(self):
        ji = self._make_ji(uid=1, team_id=0)
        front_enemy = self._make_dummy(uid=2, team_id=1, pos_x=0, speed=1400)
        extra_enemy = self._make_dummy(uid=3, team_id=1, pos_x=1, speed=1300)
        engine = BattleEngine([ji], [front_enemy, extra_enemy])
        get_handler_for_unit(7396).on_battle_enter(engine, ji)

        engine._execute_cast_body(ji, pr=1, fbs=True)
        # 模拟非顺位插队/额外出手者先于 front_enemy 出手
        engine._execute_cast_body(extra_enemy, pr=2, fbs=False)
        self.assertTrue(engine.log.steps[-1].action_skipped)
        self.assertEqual(engine.log.steps[-1].actor_uid, extra_enemy.uid)
        self.assertEqual(engine._next_actor_lock_pending[1], [])

        # 原本顺位靠前的 front_enemy 不受影响
        engine._execute_cast_body(front_enemy, pr=3, fbs=True)
        self.assertFalse(engine.log.steps[-1].action_skipped)

    def test_ally_with_zhiyuan_stacks_wuji_once_per_round_and_queues_lock_at_6(self):
        ji = self._make_ji(uid=1, team_id=0)
        ji.vigour = 0  # 避免超杀直接推锁，专注测 6 层叠满
        wuji_ally = self._make_dummy(uid=2, team_id=0, pos_x=1, attr="神无极")
        enemy = self._make_dummy(uid=3, team_id=1)
        engine = BattleEngine([ji, wuji_ally], [enemy])
        engine.current_big_round = 1
        get_handler_for_unit(7396).on_battle_enter(engine, ji)

        # 队友同大回合出手两次，只叠 1 层
        engine._execute_cast_body(wuji_ally, pr=1, fbs=True)
        self.assertEqual(ji.skill_budgets.get("wuji_lingli_layers"), 1)
        engine._execute_cast_body(wuji_ally, pr=2, fbs=False)
        self.assertEqual(ji.skill_budgets.get("wuji_lingli_layers"), 1)

        # 7396 自己出手也叠 1 层（累计 2 层），且不重复触发
        engine._execute_cast_body(ji, pr=3, fbs=True)
        self.assertEqual(ji.skill_budgets.get("wuji_lingli_layers"), 2)

        # 模拟后续叠到第 6 层时推入敌方延迟锁
        from engine.skills.core_pets import _gain_wuji_lingli
        for _ in range(4):
            _gain_wuji_lingli(engine, ji)
        self.assertEqual(ji.skill_budgets.get("wuji_lingli_layers"), 6)
        self.assertEqual(engine._next_actor_lock_pending[1], [264.0])


class ResonanceTurnOrderTests(unittest.TestCase):
    def test_resonance_extra_action_alternates_next_regular_turn(self):
        from engine.soul import SoulState, get_resonance_rule

        u0_fragile = Unit(1, 99999, "t0_fragile", 0, 0, 0, hp=100, hp_max=100, atk=10, speed=1600)
        u0_spirit = Unit(2, 99990, "t0_spirit", 0, 2, 0, hp=5_000_000, hp_max=5_000_000, atk=10, speed=1400)
        u0_tail = Unit(5, 99999, "t0_tail", 0, 4, 0, hp=5_000_000, hp_max=5_000_000, atk=10, speed=1200)
        u1_killer = Unit(3, 99999, "t1_killer", 1, 0, 0, hp=5_000_000, hp_max=5_000_000, atk=500_000, speed=1500)
        u1_next = Unit(4, 99999, "t1_next", 1, 1, 0, hp=5_000_000, hp_max=5_000_000, atk=10_000, speed=1300)

        soul0 = SoulState(team_id=0, rule=get_resonance_rule(220486), points=12, owner_uid=2)
        engine = BattleEngine(
            [u0_fragile, u0_spirit, u0_tail],
            [u1_killer, u1_next],
            team0_speed=10_000,
            team1_speed=9_000,
            soul0=soul0,
            max_big_rounds=1,
        )
        log = engine.run()
        actors = [(s.team_id, s.actor_uid, s.is_resonance) for s in log.steps]
        # 顺序：t0(1) 出手满魂 -> t0(2, 通灵额外出手) -> t1(3, 严格交替，而非继续t0) -> t0(2)
        self.assertEqual(actors[:4], [(0, 1, False), (0, 2, True), (1, 3, False), (0, 2, False)])


if __name__ == "__main__":
    unittest.main()

import unittest

from engine.damage import HitResult, strike
from engine.models import EffectTier, StatusInstance, Unit
from engine.runner import BattleEngine
from engine.skills.core_pets import SenSuiAresHandler
from engine.skills.registry import get_handler_for_unit


def make_unit(uid, team, **kwargs):
    values = dict(
        uid=uid,
        race_id=90000 + uid,
        name=f"U{uid}",
        team_id=team,
        x=0,
        y=0,
        atk=100_000,
        hp=1_000_000,
        hp_max=1_000_000,
        base_hp_max=1_000_000,
    )
    values.update(kwargs)
    return Unit(**values)


class SenSuiAresHandlerTests(unittest.TestCase):
    def test_official_skill_multipliers_and_two_full_revives(self):
        handler = get_handler_for_unit(5517, "[神运]森邃灵王·阿瑞斯")
        self.assertIsInstance(handler, SenSuiAresHandler)
        self.assertEqual(handler.get_skill_spec(None, None, False).mult_pct, 100.0)
        self.assertEqual(handler.get_skill_spec(None, None, True).mult_pct, 200.0)

        ares = make_unit(1, 0, race_id=5517)
        engine = BattleEngine([ares], [make_unit(2, 1)])
        handler.on_battle_enter(engine, ares)

        self.assertEqual(len(ares.death_revives), 2)
        self.assertTrue(all(charge.effect_tier == 3 for charge in ares.death_revives))
        self.assertTrue(all(charge.pct == 1.0 for charge in ares.death_revives))

        lethal = make_unit(3, 1, atk=3_000_000)
        for expected_revives in (1, 0):
            ares.hp = 1
            hit = strike(lethal, ares, 100.0, force_crit=False, force_block=False, force_dodge=False)
            self.assertTrue(hit.revived)
            self.assertEqual(ares.hp, ares.base_hp_max)
            self.assertEqual(len(ares.death_revives), expected_revives)

        ares.hp = 1
        final = strike(lethal, ares, 100.0, force_crit=False, force_block=False, force_dodge=False)
        self.assertTrue(final.died)
        self.assertEqual(ares.hp, 0)

    def test_super_grants_one_big_round_sixty_percent_reduction_for_three_hits(self):
        handler = SenSuiAresHandler()
        ares = make_unit(1, 0, race_id=5517)
        enemy = make_unit(2, 1)
        engine = BattleEngine([ares], [enemy])

        handler.on_after_cast(engine, ares, True, [])
        status = next(status for status in ares.statuses if status.name == handler._RED_STATUS)
        self.assertEqual(status.value, 0.60)
        self.assertEqual(ares.get_total_dmg_red(), 0.60)
        self.assertEqual(status.remaining_turns, 1)
        self.assertEqual(status.timing_unit, "big_round")
        self.assertEqual(status.tier, EffectTier.HIGH)

        handler.on_being_hit(engine, ares, enemy, HitResult(enemy.name, ares.name, 100), False)
        self.assertEqual(ares.skill_budgets.get(handler._RED_USE_KEY, 0), 0)

        for use in range(1, 4):
            handler.on_being_hit(
                engine,
                ares,
                enemy,
                HitResult(enemy.name, ares.name, 100, to_hp=1),
                False,
            )
            self.assertEqual(ares.skill_budgets[handler._RED_USE_KEY], use)
            self.assertEqual(
                any(status.name == handler._RED_STATUS and status.meta.get("sen_sui_ares")
                    for status in ares.statuses),
                use < 3,
            )

    def test_normal_cast_does_not_grant_reduction(self):
        handler = SenSuiAresHandler()
        ares = make_unit(1, 0, race_id=5517)
        engine = BattleEngine([ares], [make_unit(2, 1)])

        handler.on_after_cast(engine, ares, False, [])

        self.assertFalse(ares.has_status(handler._RED_STATUS))

    def test_passive_immunities_from_925517_are_installed_once(self):
        handler = get_handler_for_unit(5517, "[神运]森邃灵王·阿瑞斯")
        ares = make_unit(1, 0, race_id=5517)
        engine = BattleEngine([ares], [make_unit(2, 1)])

        handler.on_battle_enter(engine, ares)
        handler.on_battle_enter(engine, ares)  # 重复入场不重复发复生

        self.assertTrue(
            {
                "免疫初级负面",
                "反弹伤害归零",
                "攻击满气势不增气势",
                "免疫无法行动",
                "免疫气势降低",
                "immune_vigour_down",
                "非直接伤害归零",
            }
            <= ares.flags
        )
        self.assertEqual(len(ares.death_revives), 2)
        # 控制/初级负面被拒（真实 add_status 行为，而非只看 flag 存在）。
        self.assertFalse(ares.add_status(StatusInstance("眩晕", polarity="ctrl", tier=EffectTier.HIGH)))
        self.assertFalse(ares.add_status(StatusInstance("无法行动", polarity="low_neg", tier=EffectTier.HIGH)))
        self.assertFalse(ares.has_status("眩晕"))
        self.assertFalse(ares.has_status("无法行动"))

    def test_lingmao_super_grants_and_four_hits_run_in_order_once(self):
        handler = SenSuiAresHandler()
        # ares 位于 (x=1,y=1)，顺位 (1,1,1)。身后仅 behind (1,2,4)；
        # front (1,0,3) 与 upper (0,2,5) 顺位在其之前，不应被选中。
        ares = make_unit(1, 0, race_id=5517, x=1, y=1)
        front = make_unit(3, 0, x=0, y=1)
        behind = make_unit(4, 0, x=2, y=1, vigour=10, vigour_max=130)
        upper = make_unit(5, 0, x=2, y=0)
        enemy = make_unit(2, 1, x=0, y=0)
        engine = BattleEngine([front, upper, ares, behind], [enemy])
        handler.on_battle_enter(engine, ares)

        handler.on_after_cast(engine, ares, True, [])
        status = next(s for s in ares.statuses if s.name == handler._LM_STATUS)
        self.assertEqual(status.meta["triggers"], 0)

        def hit_target(**kwargs):
            return HitResult(enemy.name, ares.name, 100, **kwargs)

        # 闪避不算受击，不推进序列。
        handler.on_being_hit(engine, ares, enemy, hit_target(dodged=True), False)
        self.assertEqual(status.meta["triggers"], 0)
        self.assertEqual(len(behind.death_revives), 0)

        # 第1次受击：身后随机1位获得[死亡复生·Ⅲ]（按自身基础生命上限复活）。
        handler.on_being_hit(engine, ares, enemy, hit_target(to_hp=1), False)
        self.assertEqual(status.meta["triggers"], 1)
        self.assertEqual(len(behind.death_revives), 1)
        revive = behind.death_revives[0]
        self.assertEqual(revive.name, "死亡复生·Ⅲ")
        self.assertEqual(revive.effect_tier, 3)
        self.assertEqual(revive.pct, 1.0)
        self.assertTrue(revive.cleanses_no_heal)
        self.assertEqual(revive.source_base_hp, behind.base_hp_max)
        self.assertEqual(len(front.death_revives), 0)
        self.assertEqual(len(upper.death_revives), 0)
        self.assertEqual(len(ares.death_revives), 2)
        self.assertEqual(behind.vigour, 10)
        self.assertEqual(behind.combo_ready, [])

        # 第2次受击：获得气势100点（上限130）。
        handler.on_being_hit(engine, ares, enemy, hit_target(to_hp=1), False)
        self.assertEqual(status.meta["triggers"], 2)
        self.assertEqual(behind.vigour, 110)
        self.assertEqual(len(behind.death_revives), 1)
        self.assertFalse(behind.has_status("连携"))

        # 第3次受击：获得[连携]：真实连携机会 + 可见状态。
        handler.on_being_hit(engine, ares, enemy, hit_target(to_hp=1), False)
        self.assertEqual(status.meta["triggers"], 3)
        self.assertEqual(len(behind.combo_ready), 1)
        token = behind.combo_ready[0]
        self.assertEqual(token.source_id, ares.uid)
        self.assertEqual(token.generation, "legacy")
        self.assertEqual(token.mode, "conditional")
        self.assertTrue(any(u is behind and t is token for u, t in engine._combo_queue))
        self.assertTrue(behind.has_status("连携"))
        for untouched in (front, upper):
            self.assertEqual(untouched.combo_ready, [])
            self.assertFalse(untouched.has_status("连携"))
        self.assertEqual(behind.vigour, 110)

        # 第4次受击：友军再得气势100点（封顶130）；自身获得第3份[死亡复生·Ⅲ]；
        # [森邃灵茂]结算完毕被消耗。
        handler.on_being_hit(engine, ares, enemy, hit_target(to_hp=1), False)
        self.assertEqual(behind.vigour, 130)
        self.assertEqual(len(ares.death_revives), 3)
        self.assertEqual(len(behind.death_revives), 1)
        self.assertEqual(len(behind.combo_ready), 1)
        self.assertFalse(ares.has_status(handler._LM_STATUS))
        self.assertFalse(ares.has_status(handler._RED_STATUS))

        # 状态消耗后第5次受击不再触发任何一段。
        handler.on_being_hit(engine, ares, enemy, hit_target(to_hp=1), True)
        self.assertEqual(len(ares.death_revives), 3)
        self.assertEqual(len(behind.death_revives), 1)
        self.assertEqual(len(behind.combo_ready), 1)
        self.assertEqual(behind.vigour, 130)

        # 友军受赐的[死亡复生·Ⅲ]真实生效：满血复活并消耗。
        lethal = make_unit(9, 1, atk=5_000_000)
        behind.hp = 1
        revived = strike(lethal, behind, 100.0, force_crit=False, force_block=False, force_dodge=False)
        self.assertTrue(revived.revived)
        self.assertEqual(behind.hp, behind.base_hp_max)
        self.assertEqual(len(behind.death_revives), 0)

        # 自身的复生由入场2次变为3次。
        for remaining in (2, 1, 0):
            ares.hp = 1
            res = strike(lethal, ares, 100.0, force_crit=False, force_block=False, force_dodge=False)
            self.assertTrue(res.revived)
            self.assertEqual(len(ares.death_revives), remaining)
        ares.hp = 1
        final = strike(lethal, ares, 100.0, force_crit=False, force_block=False, force_dodge=False)
        self.assertTrue(final.died)

    def test_lingmao_recast_refreshes_sequence_and_normal_cast_keeps_it(self):
        handler = SenSuiAresHandler()
        ares = make_unit(1, 0, race_id=5517)
        behind = make_unit(4, 0, y=1, vigour=0, vigour_max=130)
        enemy = make_unit(2, 1)
        engine = BattleEngine([ares, behind], [enemy])
        hit = HitResult(enemy.name, ares.name, 100, to_hp=1)

        handler.on_after_cast(engine, ares, True, [])
        handler.on_being_hit(engine, ares, enemy, hit, False)   # 第1段
        handler.on_being_hit(engine, ares, enemy, hit, False)   # 第2段：+100
        self.assertEqual(len(behind.death_revives), 1)
        self.assertEqual(behind.vigour, 100)

        # 普攻既不刷新也不推进[森邃灵茂]。
        handler.on_after_cast(engine, ares, False, [])
        status = next(s for s in ares.statuses if s.name == handler._LM_STATUS)
        self.assertEqual(status.meta["triggers"], 2)

        # 再次超杀：仍是同一份状态，从第1段重新开始（而非叠加）。
        handler.on_after_cast(engine, ares, True, [])
        statuses = [s for s in ares.statuses if s.name == handler._LM_STATUS]
        self.assertEqual(len(statuses), 1)
        self.assertEqual(statuses[0].meta["triggers"], 0)
        handler.on_being_hit(engine, ares, enemy, hit, False)
        self.assertEqual(statuses[0].meta["triggers"], 1)
        self.assertEqual(len(behind.death_revives), 2)
        self.assertEqual(behind.vigour, 100)

    def test_lingmao_without_behind_ally_still_gives_self_revive_on_fourth_hit(self):
        handler = SenSuiAresHandler()
        ares = make_unit(1, 0, race_id=5517, x=1, y=1)
        ahead = make_unit(3, 0, x=0, y=1)
        enemy = make_unit(2, 1)
        engine = BattleEngine([ahead, ares], [enemy])
        hit = HitResult(enemy.name, ares.name, 100, to_hp=1)
        ahead_vigour = ahead.vigour

        handler.on_battle_enter(engine, ares)
        handler.on_after_cast(engine, ares, True, [])
        for _ in range(3):
            handler.on_being_hit(engine, ares, enemy, hit, False)
        self.assertEqual(len(ares.death_revives), 2)
        self.assertEqual(len(ahead.death_revives), 0)
        self.assertEqual(ahead.vigour, ahead_vigour)  # 顺位在前的友军不被选中
        self.assertEqual(ahead.combo_ready, [])
        self.assertTrue(ares.has_status(handler._LM_STATUS))

        handler.on_being_hit(engine, ares, enemy, hit, False)
        self.assertEqual(len(ares.death_revives), 3)
        self.assertEqual(len(ahead.death_revives), 0)
        self.assertEqual(ahead.combo_ready, [])
        self.assertFalse(ares.has_status(handler._LM_STATUS))

    def test_lethal_fourth_hit_still_pays_ally_but_not_a_posthumous_self_revive(self):
        handler = SenSuiAresHandler()
        ares = make_unit(1, 0, race_id=5517, x=1, y=1)
        behind = make_unit(4, 0, x=2, y=1, vigour=0, vigour_max=130)
        enemy = make_unit(2, 1, atk=5_000_000)
        engine = BattleEngine([ares, behind], [enemy])
        hit = HitResult(enemy.name, ares.name, 100, to_hp=1)

        handler.on_battle_enter(engine, ares)
        handler.on_after_cast(engine, ares, True, [])
        for _ in range(3):
            handler.on_being_hit(engine, ares, enemy, hit, False)   # 第1~3段
        self.assertEqual(len(behind.death_revives), 1)
        self.assertEqual(behind.vigour, 100)
        self.assertEqual(len(ares.death_revives), 2)

        # 第4击是致命伤：先用真实 strike 打掉两层复生，再验证无复生时的致命受击。
        for _ in range(2):
            ares.hp = 1
            revived = strike(enemy, ares, 100.0, force_crit=False,
                             force_block=False, force_dodge=False)
            self.assertTrue(revived.revived)
        ares.hp = 1
        lethal = strike(enemy, ares, 100.0, force_crit=False,
                        force_block=False, force_dodge=False)
        self.assertTrue(lethal.died)
        self.assertFalse(ares.alive)
        self.assertEqual(len(ares.death_revives), 0)

        handler.on_being_hit(engine, ares, enemy, lethal, False)   # 第4段：自身已阵亡
        self.assertEqual(len(ares.death_revives), 0)   # 不给尸体补发复生
        self.assertEqual(len(behind.death_revives), 1)  # 第一段已发过，不重复
        self.assertEqual(behind.vigour, 130)           # 第4段友军 +100 仍结算（100→封顶130）
        self.assertFalse(handler._LM_STATUS in [s.name for s in ares.statuses])


if __name__ == "__main__":
    unittest.main()

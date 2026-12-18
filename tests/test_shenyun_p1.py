import random
import types
import unittest

from engine.damage import strike
from engine.models import DamageKind, EffectTier, StatusInstance, Unit
from engine.runner import BattleEngine
from engine.skills.registry import REGISTRY, get_handler_for_unit


def make_unit(uid: int, race_id: int, name: str, team: int = 0, *, x=0, y=0,
              hp=1_000_000.0, atk=100_000.0, attr="27", **kw) -> Unit:
    return Unit(
        uid=uid,
        race_id=race_id,
        name=name,
        team_id=team,
        x=x,
        y=y,
        attr=attr,
        hp=hp,
        hp_max=hp,
        base_hp_max=hp,
        atk=atk,
        patk=atk,
        matk=0.0,
        def_val=10_000.0,
        pdef=10_000.0,
        mdef=10_000.0,
        **kw,
    )


class ShenyunP1RegistrationTests(unittest.TestCase):
    def test_5590_is_registered(self):
        self.assertIn(5590, REGISTRY)
        self.assertEqual(type(get_handler_for_unit(5590)).__name__, "ShenyunNoah5590Handler")
        self.assertIn(5315, REGISTRY)
        self.assertEqual(type(get_handler_for_unit(5315)).__name__, "QiankunShenyunHandler")
        self.assertIn(5842, REGISTRY)
        self.assertEqual(type(get_handler_for_unit(5842)).__name__, "ShenyunYudieHandler")
        self.assertIn(5659, REGISTRY)
        self.assertEqual(type(get_handler_for_unit(5659)).__name__, "ShenyunWeileitaHandler")
        self.assertIn(6050, REGISTRY)
        self.assertEqual(type(get_handler_for_unit(6050)).__name__, "ShenyunDaqiaoHandler")


class ShenyunNoah5590Tests(unittest.TestCase):
    def _engine(self):
        noah = make_unit(1, 5590, "日月圣辉·诺雅", attr="27")
        e1 = make_unit(2, 9001, "敌前", team=1, x=0, y=0)
        e2 = make_unit(3, 9002, "敌中", team=1, x=1, y=1)
        e3 = make_unit(4, 9003, "敌后", team=1, x=2, y=2)
        return BattleEngine([noah], [e1, e2, e3]), noah, e1, e2, e3

    def test_battle_enter_sets_damage_and_debuff_guards(self):
        engine, noah, *_ = self._engine()
        handler = REGISTRY[5590]
        handler.on_battle_enter(engine, noah)
        self.assertIn("免疫初级负面", noah.flags)
        self.assertIn("immune_vigour_down", noah.flags)
        self.assertIn("反弹伤害归零", noah.flags)
        self.assertIn("非直接伤害归零", noah.flags)

        blocked = noah.add_status(
            StatusInstance(name="眩晕", tier=EffectTier.HIGH, polarity="ctrl")
        )
        self.assertFalse(blocked)
        self.assertFalse(noah.has_status("眩晕"))

    def test_super_hits_primary_and_enemy_last_and_restores_100_vigour(self):
        engine, noah, e1, _e2, e3 = self._engine()
        handler = REGISTRY[5590]
        spec = handler.get_skill_spec(engine, noah, True)
        self.assertEqual(spec.mult_pct, 100.0)
        targets = handler.select_targets(engine, noah, True, spec, engine.sides[1])
        self.assertEqual([t.uid for t in targets], [e1.uid, e3.uid])

        noah.vigour = 30
        handler.on_after_cast(engine, noah, True, [])
        self.assertEqual(noah.vigour, 130)

    def test_vigour_guard_scales_reduction_and_grants_shield(self):
        engine, noah, *_ = self._engine()
        handler = REGISTRY[5590]
        noah.vigour = 300
        handler.on_big_round_start(engine, noah, 1)
        self.assertAlmostEqual(noah.get_total_dmg_red(), 0.45)
        self.assertGreater(noah.shield_att, 0)
        # one 90%-double-defense layer per 100 vigour, max 4.
        self.assertAlmostEqual(noah.shield_att, 0.9 * (noah.pdef + noah.mdef) * 3)

        noah.vigour = 450
        handler.on_big_round_start(engine, noah, 2)
        self.assertAlmostEqual(noah.get_total_dmg_red(), 0.60)
        self.assertAlmostEqual(noah.shield_att, 0.9 * (noah.pdef + noah.mdef) * 4)

    def test_non_direct_and_reflect_damage_are_zeroed(self):
        engine, noah, *_ = self._engine()
        handler = REGISTRY[5590]
        handler.on_battle_enter(engine, noah)
        attacker = make_unit(9, 9009, "攻击者", team=1, atk=1_000_000.0)
        for kind in (DamageKind.FIXED, DamageKind.DESTROY, DamageKind.REFLECT):
            result = strike(attacker, noah, 100.0, kind=kind, rng=random.Random(1))
            self.assertEqual(result.to_hp, 0, kind)
            self.assertEqual(result.hp_left, noah.hp)

    def test_being_hit_refreshes_guard_for_follow_up_in_same_full_turn(self):
        # 80 气势受击回气 +25 到 105，跨过第一个 100 点档位。
        # 同一完整回合紧接着的额外出手必须已经享受 15% 减伤与护盾。
        noah = make_unit(1, 5590, "[神运]日月圣辉·诺雅", vigour=80)
        enemy = make_unit(2, 9001, "敌一", team=1, vigour=0, crit_rate=0.0)
        engine = BattleEngine([noah], [enemy])
        engine._phase_battle_enter()
        self.assertEqual(noah.get_total_dmg_red(), 0.0)
        self.assertEqual(noah.shield_att, 0.0)

        engine._execute_cast(enemy, force_normal=True, pr=1)
        self.assertEqual(noah.vigour, 105)
        first_loss = noah.hp_max - noah.hp
        self.assertGreater(first_loss, 0.0)
        self.assertAlmostEqual(noah.get_total_dmg_red(), 0.15)
        self.assertAlmostEqual(noah.shield_att, 0.9 * (noah.pdef + noah.mdef))

        # 额外出手仍在同一个完整回合末结算之前，用引擎真实队列再普攻一次。
        engine.enqueue_extra_hit(enemy, count=1)
        engine._drain_pr_queues(enemy.uid, team_id=1, pr=1, is_resonance=False)
        second_loss = noah.hp_max - first_loss - noah.hp
        self.assertLess(second_loss, first_loss)
        # 零暴击下第二击原始伤害仍为 90000；同期防护生效后实际掉血 61200，
        # 未修复时同一路径是满额 90000（护盾 0）。
        self.assertAlmostEqual(second_loss, 61_200.0)
        self.assertEqual(noah.shield_att, 0.0)

    def test_hit_that_drops_vigour_below_300_immediately_cuts_guard(self):
        noah = make_unit(1, 5590, "[神运]日月圣辉·诺雅", vigour=300)
        enemy = make_unit(2, 9001, "敌一", team=1, crit_rate=0.0)
        engine = BattleEngine([noah], [enemy])
        engine._phase_battle_enter()
        self.assertAlmostEqual(noah.get_total_dmg_red(), 0.45)
        self.assertGreater(noah.shield_att, 0.0)

        # 神运受击回气把 300 封顶到 130，只剩一个完整 100 点档位。
        engine._execute_cast(enemy, force_normal=True, pr=1)
        self.assertEqual(noah.vigour, 130)
        self.assertAlmostEqual(noah.get_total_dmg_red(), 0.15)

    def test_element_skill_turns_target_to_light_and_activates_light_allies(self):
        engine, noah, *_ = self._engine()
        ally_a = make_unit(5, 9005, "友A", x=0, y=1, attr="21")
        ally_b = make_unit(6, 9006, "友B", x=1, y=1, attr="25")
        engine.sides[0].units.extend([ally_a, ally_b])
        handler = REGISTRY[5590]
        handler.activate_element_skill(engine, noah, ally_a)
        self.assertEqual(ally_a.attr, "25")
        self.assertTrue(ally_a.has_status("元素活化"))
        self.assertTrue(ally_b.has_status("元素活化"))
        self.assertFalse(noah.has_status("元素活化"))
        self.assertEqual(ally_a.get_elemental_activation(), (0.10, 0.10))


class Qiankun5315Tests(unittest.TestCase):
    def _engine(self):
        qk = make_unit(1, 5315, "五行道主·乾坤", attr="25")
        e1 = make_unit(2, 9001, "敌暗", team=1, x=0, y=0, attr="24")
        return BattleEngine([qk], [e1]), qk, e1

    def test_enter_guards_and_immunity(self):
        engine, qk, _ = self._engine()
        handler = REGISTRY[5315]
        handler.on_battle_enter(engine, qk)
        self.assertEqual(qk.immunity, 1)
        self.assertIn("免疫初级负面", qk.flags)
        self.assertIn("攻击满气势不增气势", qk.flags)

    def test_countered_hit_drains_enemy_soul_and_absorbs_vigour(self):
        engine, qk, enemy = self._engine()
        handler = REGISTRY[5315]
        qk.vigour = 0
        enemy.vigour = 80
        records = []
        engine.add_soul = lambda team_id, delta, reason="": records.append((team_id, delta))
        handler.on_after_cast(
            engine,
            qk,
            False,
            [types.SimpleNamespace(target_uid=enemy.uid, target_team=1, dodged=False)],
        )
        self.assertEqual(enemy.vigour, 30)
        self.assertEqual(qk.vigour, 50)
        self.assertIn((1, -1), records)

    def test_element_skill_marks_spirit_allies_and_grants_kill_soul_flag(self):
        engine, qk, _ = self._engine()
        ally_a = make_unit(5, 9005, "友A", x=0, y=1, attr="21")
        ally_b = make_unit(6, 9006, "友B", x=1, y=1, attr="26")
        engine.sides[0].units.extend([ally_a, ally_b])
        handler = REGISTRY[5315]
        handler.activate_element_skill(engine, qk, ally_a)
        self.assertEqual(ally_a.attr, "26")
        self.assertTrue(ally_a.has_status("元素活化"))
        self.assertTrue(ally_b.has_status("元素活化"))
        self.assertIn("shenyun_5315_element_soul", ally_a.flags)
        self.assertIn("shenyun_5315_element_soul", ally_b.flags)
        self.assertNotIn("shenyun_5315_element_soul", qk.flags)

    def test_element_skill_includes_qiankun_after_converting_him_to_spirit(self):
        engine, qk, _ = self._engine()
        handler = REGISTRY[5315]
        handler.activate_element_skill(engine, qk, qk)
        self.assertEqual(qk.attr, "26")
        self.assertTrue(qk.has_status("元素活化"))
        self.assertIn("shenyun_5315_element_soul", qk.flags)

    def test_element_skill_kill_drain_applies_to_spirit_qiankun_himself(self):
        # 让乾坤由元素技变成神灵，再用普攻真正击杀属性被神灵克制的目标。
        # 925315:2 的“攻击克制目标后降 1 魂”与 505315:3 的
        # “神灵精灵击杀克制目标后吸 1 魂”分别成立，应各结算一次。
        engine, qk, enemy = self._engine()
        handler = REGISTRY[5315]
        handler.activate_element_skill(engine, qk, qk)
        enemy.hp = enemy.hp_max = 500.0
        enemy.death_revives = []
        records = []
        engine.add_soul = lambda team_id, delta, reason="": records.append(
            (team_id, delta, reason)
        )
        engine._execute_cast(qk, force_normal=True, pr=1)
        self.assertFalse(enemy.alive)
        drains = [(tid, delta, why) for tid, delta, why in records if tid == 1 and delta < 0]
        self.assertEqual(len(drains), 2, drains)
        self.assertEqual(len([r for r in drains if "克制降敌魂" in r[2]]), 1, drains)
        self.assertEqual(
            len([r for r in drains if "元素击杀吸魂" in r[2]]), 1, drains
        )


class ShenyunYudie5842Tests(unittest.TestCase):
    def _engine(self):
        yudie = make_unit(1, 5842, "曼欲魅魇·欲蝶", attr="27")
        row_attacker = make_unit(2, 9001, "同排神攻", team=1, x=0, y=0, role="神攻")
        other_row = make_unit(3, 9002, "异排神攻", team=1, x=1, y=1, role="神攻")
        return BattleEngine([yudie], [row_attacker, other_row]), yudie, row_attacker, other_row

    def test_entry_marks_same_row_attacker_but_not_envoy(self):
        engine, yudie, row_attacker, other_row = self._engine()
        handler = REGISTRY[5842]
        handler.on_battle_enter(engine, yudie)
        self.assertTrue(row_attacker.has_status("欲望障目"))
        self.assertFalse(other_row.has_status("欲望障目"))

        yudie.is_envoy = True
        row_attacker.statuses.clear()
        handler.on_battle_enter(engine, yudie)
        self.assertFalse(row_attacker.has_status("欲望障目"))

    def test_desire_branches_to_confusion_or_damage_reduction(self):
        engine, yudie, row_attacker, _ = self._engine()
        handler = REGISTRY[5842]
        row_attacker.add_status(
            StatusInstance(
                name="欲望障目",
                tier=EffectTier.HIGH,
                polarity="other",
                source_unit_id=yudie.uid,
                source_team_id=yudie.team_id,
                remaining_turns=1,
                timing_unit="own_full_turn",
            )
        )
        row_attacker.hit_rate = 0.70
        engine._resolve_desire_on_cast(row_attacker)
        self.assertTrue(row_attacker.has_status("强力混乱"))
        self.assertFalse(row_attacker.has_status("欲望障目"))

        row_attacker.statuses.clear()
        row_attacker.add_status(
            StatusInstance(
                name="欲望障目",
                tier=EffectTier.HIGH,
                polarity="other",
                source_unit_id=yudie.uid,
                source_team_id=yudie.team_id,
                remaining_turns=1,
                timing_unit="own_full_turn",
            )
        )
        row_attacker.hit_rate = 1.30
        engine._resolve_desire_on_cast(row_attacker)
        self.assertTrue(row_attacker.has_status("伤害降低"))
        self.assertAlmostEqual(row_attacker.get_total_atk_cut(), 0.45)
        before = row_attacker.hp
        engine._apply_desire_extra_damage(row_attacker)
        self.assertLess(row_attacker.hp, before)

    def test_after_cast_grants_soul_three_times(self):
        engine, yudie, *_ = self._engine()
        handler = REGISTRY[5842]
        for expected in (1, 2, 3):
            handler.on_after_cast(engine, yudie, False, [])
            self.assertEqual(yudie.skill_budgets["shenyun_5842_soul_uses"], expected)
        handler.on_after_cast(engine, yudie, False, [])
        self.assertEqual(yudie.skill_budgets["shenyun_5842_soul_uses"], 3)

    def test_envoy_super_still_marks_enemy_though_entry_is_suppressed(self):
        yudie = make_unit(
            1, 5842, "曼欲魅魇·欲蝶", attr="27", vigour=130,
            crit_rate=0.0, hit_rate=2.0, is_envoy=True,
        )
        target = make_unit(
            2, 9001, "同排神攻", team=1, x=0, y=0, role="神攻",
            vigour=100, atk=100_000.0, hp=10_000_000.0,
            hit_rate=1.30, crit_rate=0.0,
        )
        engine = BattleEngine([yudie], [target], rng=random.Random(7))
        engine._phase_battle_enter()
        self.assertFalse(target.has_status("欲望障目"))

        engine._execute_cast(yudie, fbs=False)
        # 官方 925842 仅在入场效果排除神使；205842 超杀的出手后挂标
        # 没有被豁免，不能把入场括号扩大成全技能禁用。
        self.assertTrue(target.has_status("欲望障目"))
        self.assertEqual(yudie.skill_budgets.get("shenyun_5842_soul_uses"), 1)

    def test_desire_refreshes_instead_of_stacking_and_clears_in_one_cast(self):
        engine, yudie, row_attacker, _ = self._engine()
        handler = REGISTRY[5842]
        row_attacker.hit_rate = 1.30
        handler._mark_desire(yudie, row_attacker)
        handler._mark_desire(yudie, row_attacker)
        self.assertEqual(
            len([s for s in row_attacker.statuses if s.name == "欲望障目"]), 1
        )

        engine._resolve_desire_on_cast(row_attacker)
        self.assertFalse(row_attacker.has_status("欲望障目"))
        self.assertTrue(row_attacker.has_status("伤害降低"))
        self.assertAlmostEqual(row_attacker.get_total_atk_cut(), 0.45)
        self.assertEqual(
            row_attacker.skill_budgets["shenyun_desire_source"], yudie.uid
        )
        before = row_attacker.hp
        engine._apply_desire_extra_damage(row_attacker)
        self.assertAlmostEqual(before - row_attacker.hp, 100_000.0)

    def test_desire_threshold_is_below_120_percent(self):
        engine, yudie, row_attacker, _ = self._engine()
        handler = REGISTRY[5842]
        row_attacker.hit_rate = 1.19
        handler._mark_desire(yudie, row_attacker)
        engine._resolve_desire_on_cast(row_attacker)
        self.assertTrue(row_attacker.has_status("强力混乱"))
        self.assertFalse(row_attacker.has_status("伤害降低"))
        self.assertNotIn("shenyun_desire_source", row_attacker.skill_budgets)

        row_attacker.statuses.clear()
        row_attacker.hit_rate = 1.20
        handler._mark_desire(yudie, row_attacker)
        engine._resolve_desire_on_cast(row_attacker)
        self.assertFalse(row_attacker.has_status("强力混乱"))
        self.assertTrue(row_attacker.has_status("伤害降低"))
        self.assertAlmostEqual(row_attacker.get_total_atk_cut(), 0.45)
        self.assertIn("shenyun_desire_source", row_attacker.skill_budgets)

    def test_entry_mark_and_super_mark_pay_extra_damage_once_per_turn(self):
        yudie = make_unit(
            1, 5842, "曼欲魅魇·欲蝶", attr="27", vigour=130,
            crit_rate=0.0, hit_rate=2.0,
        )
        target = make_unit(
            2, 9001, "同排神攻", team=1, x=0, y=0, role="神攻",
            vigour=100, atk=100_000.0, hp=10_000_000.0,
            hit_rate=1.30, crit_rate=0.0,
        )
        engine = BattleEngine([yudie], [target], rng=random.Random(7))
        engine._phase_battle_enter()
        self.assertEqual(
            len([s for s in target.statuses if s.name == "欲望障目"]), 1
        )
        # 让目标在同一次完整回合中连携出手两次：第一次挂减伤并触发Ⅳ，
        # 第二次不得因幽灵标记重复结算Ⅳ。
        engine.grant_combo(
            target, source_id=target.uid, generation="legacy", mode="direct"
        )
        engine._run_full_turn(0, yudie)
        self.assertEqual(
            len([s for s in target.statuses if s.name == "欲望障目"]), 1
        )
        hp_after_yudie = target.hp
        engine._run_full_turn(1, target)
        self.assertEqual(len(engine.log.steps), 3)
        self.assertAlmostEqual(
            hp_after_yudie - target.hp, 100_000.0, places=2
        )

    def test_low_hit_full_turn_is_confused_and_self_hits(self):
        for hit_rate in (0.70, 1.18):
            with self.subTest(hit_rate=hit_rate):
                yudie = make_unit(
                    1, 5842, "曼欲魅魇·欲蝶", attr="27", vigour=130,
                    crit_rate=0.0, hit_rate=2.0,
                )
                target = make_unit(
                    2, 9001, "同排神攻", team=1, x=0, y=0, role="神攻",
                    vigour=100, atk=100_000.0, hp=10_000_000.0,
                    hit_rate=hit_rate, crit_rate=0.0,
                )
                engine = BattleEngine([yudie], [target], rng=random.Random(7))
                engine._phase_battle_enter()
                engine._run_full_turn(0, yudie)
                yudie_hp, target_hp = yudie.hp, target.hp
                engine._run_full_turn(1, target)
                self.assertEqual(yudie.hp, yudie_hp)
                self.assertAlmostEqual(target_hp - target.hp, 225_000.0)
                self.assertFalse(target.has_status("欲望障目"))
                self.assertFalse(target.has_status("强力混乱"))

    def test_high_hit_full_turn_reduces_outgoing_by_45_percent_then_pays_iv(self):
        def run(clear_mark: bool):
            yudie = make_unit(
                1, 5842, "曼欲魅魇·欲蝶", attr="27", vigour=130,
                crit_rate=0.0, hit_rate=2.0,
            )
            target = make_unit(
                2, 9001, "同排神攻", team=1, x=0, y=0, role="神攻",
                vigour=100, atk=100_000.0, hp=10_000_000.0,
                hit_rate=1.30, crit_rate=0.0,
            )
            engine = BattleEngine([yudie], [target], rng=random.Random(7))
            engine._phase_battle_enter()
            engine._run_full_turn(0, yudie)
            if clear_mark:
                target.statuses.clear()
            yudie_hp, target_hp = yudie.hp, target.hp
            engine._run_full_turn(1, target)
            return yudie_hp - yudie.hp, target_hp - target.hp, target.statuses

        normal_outgoing, normal_self_damage, _ = run(clear_mark=True)
        marked_outgoing, marked_self_damage, statuses = run(clear_mark=False)
        self.assertAlmostEqual(normal_outgoing, 225_000.0)
        self.assertAlmostEqual(marked_outgoing, normal_outgoing * 0.55)
        self.assertEqual(normal_self_damage, 0.0)
        self.assertAlmostEqual(marked_self_damage, 100_000.0)
        self.assertEqual(statuses, [])


class ShenyunWeileita5659Tests(unittest.TestCase):
    def _engine(self):
        wl = make_unit(1, 5659, "咒梦迷魇·维蕾塔", attr="27")
        e1 = make_unit(2, 9001, "敌一", team=1, x=0, y=0)
        e2 = make_unit(3, 9002, "敌二", team=1, x=1, y=0)
        return BattleEngine([wl], [e1, e2]), wl, e1, e2

    def test_super_spec_is_row_hit(self):
        engine, wl, *_ = self._engine()
        spec = REGISTRY[5659].get_skill_spec(engine, wl, True)
        self.assertEqual((spec.mult_pct, spec.target_mode), (100.0, "row"))

    def test_first_cast_grants_erosion_and_250_vigour_grants_dodge_and_destroy(self):
        engine, wl, e1, e2 = self._engine()
        handler = REGISTRY[5659]
        handler.on_after_cast(engine, wl, True, [])
        self.assertTrue(wl.has_status("迷魇侵蚀"))
        self.assertFalse(wl.skill_budgets.get("shenyun_5659_dodge_bonus"))

        wl.skill_budgets["_cast_vigour_used"] = 250
        before = (e1.hp, e2.hp)
        handler.on_after_cast(engine, wl, True, [])
        self.assertTrue(wl.skill_budgets.get("shenyun_5659_dodge_bonus"))
        self.assertEqual(wl.skill_budgets.get("shenyun_5659_dodge_hits"), 2)
        self.assertLess(e1.hp, before[0])
        self.assertLess(e2.hp, before[1])

    def test_being_hit_destroys_attacker_and_triggers_erosion_on_all_enemies(self):
        engine, wl, e1, e2 = self._engine()
        handler = REGISTRY[5659]
        wl.add_status(
            StatusInstance(
                name="迷魇侵蚀",
                tier=EffectTier.LINGCHU,
                polarity="other",
                source_unit_id=wl.uid,
                source_team_id=wl.team_id,
            )
        )
        before = (e1.hp, e2.hp)
        handler.on_being_hit(
            engine, wl, e1, types.SimpleNamespace(dodged=False), False
        )
        self.assertFalse(wl.has_status("迷魇侵蚀"))
        self.assertLess(e1.hp, before[0])
        self.assertLess(e2.hp, before[1])

    def _battle(self, vigour=250):
        wl = make_unit(1, 5659, "咒梦迷魇·维蕾塔", attr="27")
        wl.vigour = vigour
        e1 = make_unit(2, 9001, "敌一", team=1, x=0, y=0, hp=10_000_000.0)
        e2 = make_unit(3, 9002, "敌二", team=1, x=1, y=0, hp=10_000_000.0)
        e3 = make_unit(4, 9003, "敌三", team=1, x=0, y=1, hp=10_000_000.0)
        for enemy in (e1, e2, e3):
            enemy.dodge_rate = 0.0
        engine = BattleEngine([wl], [e1, e2, e3], rng=random.Random(7))
        REGISTRY[5659].on_battle_enter(engine, wl)
        return engine, wl, e1, e2, e3

    def test_real_250_super_grants_erosion_dodge_and_all_enemy_destroy(self):
        engine, wl, e1, e2, e3 = self._battle(250)
        base_dodge = wl.dodge_rate
        before = (e1.hp, e2.hp, e3.hp)
        engine._execute_cast(wl)
        self.assertEqual(wl.vigour, 0)
        self.assertTrue(wl.has_status("迷魇侵蚀"))
        self.assertAlmostEqual(wl.dodge_rate, base_dodge + 2.0)
        self.assertEqual(wl.skill_budgets.get("shenyun_5659_dodge_bonus"), 1)
        self.assertEqual(wl.skill_budgets.get("shenyun_5659_dodge_hits"), 2)
        self.assertLess(e1.hp, before[0])
        self.assertLess(e2.hp, before[1])
        # 敌三不在超杀横排内，掉血只能来自250气势触发的群体毁灭伤害。
        self.assertLess(e3.hp, before[2])

    def test_dodge_quota_covers_exactly_two_incoming_attacks(self):
        engine, wl, e1, e2, e3 = self._battle(250)
        base_dodge = wl.dodge_rate
        engine._execute_cast(wl)
        hp = wl.hp
        for index, enemy in enumerate((e1, e2)):
            enemy.vigour = 100
            engine._execute_cast(enemy)
            self.assertEqual(wl.hp, hp)
            expected_dodge = base_dodge + 2.0 if index == 0 else base_dodge
            self.assertAlmostEqual(wl.dodge_rate, expected_dodge)
            self.assertEqual(wl.skill_budgets.get("shenyun_5659_dodge_hits"), 1 - index)
        self.assertNotIn("shenyun_5659_dodge_bonus", wl.skill_budgets)
        self.assertAlmostEqual(wl.dodge_rate, base_dodge)
        e3.vigour = 100
        engine._execute_cast(e3)
        self.assertLess(wl.hp, hp)

    def test_reaching_250_again_refreshes_quota_without_stacking_dodge(self):
        engine, wl, e1, e2, e3 = self._battle(250)
        base_dodge = wl.dodge_rate
        engine._execute_cast(wl)
        e1.vigour = 100
        engine._execute_cast(e1)
        self.assertEqual(wl.skill_budgets.get("shenyun_5659_dodge_hits"), 1)

        # 剩余额度为1时再次支付250：重新给满2次，闪避率不叠加到 +400%。
        wl.vigour = 250
        engine._execute_cast(wl)
        self.assertAlmostEqual(wl.dodge_rate, base_dodge + 2.0)
        self.assertEqual(wl.skill_budgets.get("shenyun_5659_dodge_bonus"), 1)
        self.assertEqual(wl.skill_budgets.get("shenyun_5659_dodge_hits"), 2)
        hp = wl.hp
        for enemy in (e2, e3):
            enemy.vigour = 100
            engine._execute_cast(enemy)
            self.assertEqual(wl.hp, hp)
        self.assertEqual(wl.skill_budgets.get("shenyun_5659_dodge_hits"), 0)
        self.assertNotIn("shenyun_5659_dodge_bonus", wl.skill_budgets)
        self.assertAlmostEqual(wl.dodge_rate, base_dodge)

    def test_transformed_borrower_cannot_use_5659_after_cast_effects(self):
        engine, wl, e1, e2, e3 = self._battle(250)
        wl.flags.add("变身")
        base_dodge = wl.dodge_rate
        before = (e1.hp, e2.hp, e3.hp)
        engine._execute_cast(wl)
        self.assertFalse(wl.has_status("迷魇侵蚀"))
        self.assertEqual(wl.dodge_rate, base_dodge)
        self.assertNotIn("shenyun_5659_first_cast", wl.skill_budgets)
        self.assertNotIn("shenyun_5659_dodge_bonus", wl.skill_budgets)
        self.assertNotIn("shenyun_5659_dodge_hits", wl.skill_budgets)
        self.assertLess(e1.hp, before[0])
        self.assertLess(e2.hp, before[1])
        self.assertEqual(e3.hp, before[2])

    def test_transformed_borrower_cannot_consume_erosion_for_group_destroy(self):
        engine, wl, e1, e2, e3 = self._battle(250)
        wl.flags.add("变身")
        wl.add_status(
            StatusInstance(
                name="迷魇侵蚀",
                tier=EffectTier.LINGCHU,
                polarity="other",
                source_unit_id=wl.uid,
                source_team_id=wl.team_id,
            )
        )
        before = (e1.hp, e3.hp)
        REGISTRY[5659].on_being_hit(
            engine, wl, e1, types.SimpleNamespace(dodged=False), False
        )
        # 925659:4 的被动反击不属于上述变身禁用项；但侵蚀不得被其消耗。
        self.assertTrue(wl.has_status("迷魇侵蚀"))
        self.assertLess(e1.hp, before[0])
        self.assertEqual(e3.hp, before[1])

    def test_static_immunity_blocks_action_lock_and_non_direct_damage(self):
        engine, wl, e1, *_ = self._battle(250)
        for name in ("眩晕", "无法行动", "灵力枷锁", "暗影枷锁", "魔气枷锁"):
            self.assertFalse(
                wl.add_status(
                    StatusInstance(
                        name=name,
                        tier=EffectTier.LINGCHU,
                        polarity="ctrl",
                        remaining_turns=1,
                    )
                )
            )
        self.assertFalse(wl.is_action_locked())
        hp = wl.hp
        for kind in (DamageKind.FIXED, DamageKind.DESTROY):
            result = strike(e1, wl, 100.0, kind=kind, rng=random.Random(11))
            self.assertEqual(result.to_hp, 0)
            self.assertEqual(wl.hp, hp)


class ShenyunDaqiao6050Tests(unittest.TestCase):
    def _engine(self):
        daqiao = make_unit(1, 6050, "花影芙蓉·大乔", attr="22", x=2, y=0, gender="female")
        front_female = make_unit(2, 9001, "身前女", x=1, y=0, gender="female", hp=100.0)
        front_male = make_unit(3, 9002, "身前男", x=0, y=0, gender="male")
        enemy = make_unit(4, 9003, "敌火", team=1, x=0, y=0, attr="23")
        return BattleEngine([daqiao, front_female, front_male], [enemy]), daqiao, front_female, enemy

    def test_battle_enter_grants_undying_and_non_direct_immunity(self):
        engine, daqiao, front_female, _ = self._engine()
        handler = REGISTRY[6050]
        handler.on_battle_enter(engine, daqiao)
        self.assertIn("免疫初级负面", daqiao.flags)
        self.assertIn("反弹伤害归零", daqiao.flags)
        self.assertIn("非直接伤害归零", daqiao.flags)
        self.assertIn("非直接伤害归零", front_female.flags)
        self.assertEqual(daqiao.undying_charges, 1)
        self.assertEqual(front_female.undying_charges, 1)
        self.assertFalse(daqiao.death_revives)
        self.assertFalse(front_female.death_revives)

        # [不灭] 只保留1点生命，不按比例回血。
        attacker = make_unit(9, 9009, "攻击者", team=1, atk=10_000_000.0, crit_rate=0.0, hit_rate=2.0)
        result = strike(attacker, front_female, 100.0, rng=random.Random(1))
        self.assertEqual(front_female.hp, 1.0)
        self.assertFalse(result.died)
        self.assertTrue(result.undying)
        self.assertFalse(result.revived)
        self.assertEqual(front_female.undying_charges, 0)

    def test_undying_ignores_heal_blocks_and_decay(self):
        """[不灭]是保留1点生命，不是治疗：无法复活、疗愈衰减都不能压制它。"""
        engine, daqiao, front_female, _ = self._engine()
        REGISTRY[6050].on_battle_enter(engine, daqiao)
        front_female.add_status(StatusInstance(
            name="疗愈衰减", value=2.0, tier=EffectTier.HIGH, polarity="high_neg",
            source_base_hp=1_000_000.0,
        ))
        front_female.add_status(StatusInstance(
            name="无法复活", tier=EffectTier.HIGH, polarity="high_neg",
        ))
        attacker = make_unit(9, 9009, "攻击者", team=1, atk=10_000_000.0, crit_rate=0.0, hit_rate=2.0)
        result = strike(attacker, front_female, 100.0, rng=random.Random(1))
        self.assertEqual(front_female.hp, 1.0)
        self.assertFalse(result.died)
        self.assertTrue(result.undying)
        self.assertFalse(result.revived)
        self.assertEqual(front_female.undying_charges, 0)
        self.assertTrue(front_female.has_status("疗愈衰减"))
        self.assertTrue(front_female.has_status("无法复活"))

    def test_undying_saves_only_once_and_only_from_attack_damage(self):
        engine, daqiao, front_female, _ = self._engine()
        REGISTRY[6050].on_battle_enter(engine, daqiao)
        attacker = make_unit(9, 9009, "攻击者", team=1, atk=10_000_000.0, crit_rate=0.0, hit_rate=2.0)
        small = make_unit(10, 9010, "轻击", team=1, atk=10_000.0, crit_rate=0.0, hit_rate=2.0)

        # 非致命攻击不消耗。
        first = strike(small, front_female, 100.0, rng=random.Random(1))
        self.assertGreater(front_female.hp, 0.0)
        self.assertFalse(first.undying)
        self.assertEqual(front_female.undying_charges, 1)

        # 第一记致命攻击保留1点；第二次致命攻击正常击杀。
        saved = strike(attacker, front_female, 100.0, rng=random.Random(1))
        self.assertEqual((front_female.hp, front_female.undying_charges), (1.0, 0))
        self.assertTrue(saved.undying)
        killed = strike(attacker, front_female, 100.0, rng=random.Random(1))
        self.assertEqual(front_female.hp, 0.0)
        self.assertTrue(killed.died)
        self.assertFalse(killed.undying)
        self.assertEqual(daqiao.undying_charges, 1)

        # 非攻击伤害不是[不灭]的触发条件。
        for kind in (DamageKind.REFLECT, DamageKind.DOT):
            engine, daqiao, front_female, _ = self._engine()
            REGISTRY[6050].on_battle_enter(engine, daqiao)
            result = strike(attacker, front_female, 100.0, kind=kind, rng=random.Random(1))
            self.assertEqual(front_female.hp, 0.0, kind)
            self.assertTrue(result.died, kind)
            self.assertFalse(result.undying, kind)
            self.assertEqual(front_female.undying_charges, 1, kind)

    def test_undying_is_bypassed_by_lethal_attack_that_ignores_protection(self):
        engine, daqiao, front_female, _ = self._engine()
        REGISTRY[6050].on_battle_enter(engine, daqiao)
        attacker = make_unit(9, 9009, "攻击者", team=1, atk=10_000_000.0, crit_rate=0.0, hit_rate=2.0)
        attacker.flags.add("无视保命")
        result = strike(attacker, front_female, 100.0, rng=random.Random(1))
        self.assertEqual(front_female.hp, 0.0)
        self.assertTrue(result.died)
        self.assertFalse(result.undying)
        self.assertEqual(front_female.undying_charges, 1)

    def test_super_spec_damage_boost_and_combo(self):
        engine, daqiao, *_, enemy = self._engine()
        handler = REGISTRY[6050]
        spec = handler.get_skill_spec(engine, daqiao, True)
        self.assertEqual((spec.mult_pct, spec.target_mode, spec.target_count), (100.0, "multi", 2))
        handler.on_before_cast(engine, daqiao, True, [enemy])
        self.assertTrue(daqiao.has_status("伤害提升"))
        self.assertAlmostEqual(daqiao.get_total_atk_boost(), 1.0)
        self.assertEqual(daqiao.statuses[0].remaining_turns, 2)
        handler.on_after_cast(engine, daqiao, True, [types.SimpleNamespace(target_uid=enemy.uid, target_team=1, dodged=False)])
        self.assertEqual(len(engine._extra_hit_queue), 1)

    def test_damage_boost_requires_living_front_female_and_super(self):
        engine, daqiao, front_female, enemy = self._engine()
        handler = REGISTRY[6050]
        handler.on_before_cast(engine, daqiao, False, [enemy])
        self.assertFalse(daqiao.has_status("伤害提升"))
        front_female.hp = 0.0
        handler.on_before_cast(engine, daqiao, True, [enemy])
        self.assertFalse(daqiao.has_status("伤害提升"))

    def test_countered_hit_drains_soul(self):
        engine, daqiao, _front_female, enemy = self._engine()
        handler = REGISTRY[6050]
        records = []
        engine.add_soul = lambda team_id, delta, reason="": records.append((team_id, delta))
        handler.on_after_cast(
            engine,
            daqiao,
            False,
            [types.SimpleNamespace(target_uid=enemy.uid, target_team=1, dodged=False)],
        )
        self.assertIn((1, -1), records)

    def test_countered_soul_drain_once_per_cast_and_not_on_dodge_or_other_team(self):
        engine, daqiao, _front_female, enemy = self._engine()
        handler = REGISTRY[6050]
        records = []
        engine.add_soul = lambda team_id, delta, reason="": records.append((team_id, delta))
        dodged = types.SimpleNamespace(target_uid=enemy.uid, target_team=1, dodged=True)
        handler.on_after_cast(engine, daqiao, False, [dodged])
        self.assertEqual(records, [])

        other = make_unit(10, 9004, "同属", team=1, attr=daqiao.attr)
        hit_countered = types.SimpleNamespace(target_uid=enemy.uid, target_team=1, dodged=False)
        hit_plain = types.SimpleNamespace(target_uid=other.uid, target_team=1, dodged=False)
        handler.on_after_cast(engine, daqiao, True, [hit_countered, hit_plain])
        self.assertEqual(records, [(1, -1)])

        # 敌方大乔命中被其克制的目标，降低的是我方之魂。
        enemy.team_id = 1
        daqiao.team_id = 1
        foe = make_unit(11, 9011, "我方目标", team=0, attr=enemy.attr)
        engine.sides[0].units.append(foe)
        records.clear()
        handler.on_after_cast(engine, daqiao, False, [types.SimpleNamespace(target_uid=foe.uid, target_team=0, dodged=False)])
        self.assertEqual(records, [(0, -1)])


if __name__ == "__main__":
    unittest.main()

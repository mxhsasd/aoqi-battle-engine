"""307605 王血不朽·薇斯佩拉：[血冠眷属] 灵力池 + [万血之冠] 结算单测。

口径（data/skill_text.json['skills']['307605'] + bwiki_glossary 词条）：
- 触发：己阵 神火+神无极 >= 5 位 → 进入战斗时己阵所有精灵获得[血冠眷属]（持续3个大回合）
  且暴击率提升20%（给全员，不只神火）；灵初薇斯佩拉获得[万血之冠]。
- [血冠眷属]：出手后，获得等于本次攻击伤害倍率的[血冠灵力]（非神火减半；上限1200点，
  每个大回合开始时重置）。
- [万血之冠]：己阵完整回合结束后，消耗2000点灵力（自身死亡则4000点），令己阵生命值最低的
  2位精灵（优先神盾、神平衡）恢复75%基础生命上限。
- 属性效果（+50000面板 / 伤害提升25% / 受伤降低20%）由 trial_stats.apply_trial_team_auras
  单独生效，本模块不重复挂，这里只断言不重复。

注意：不触碰 damage.py 的格挡口径 / 固伤落点，只测 hero_skills 的灵力机制。
"""
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine import hero_skills as hero_fx
from engine.models import StatusInstance, Unit
from engine.runner import BattleEngine


def unit(uid, team, attr, race_id=9000, x=0, y=0, name="U", role="", **kw):
    return Unit(uid=uid, race_id=race_id, name=name, team_id=team, x=x, y=y,
                attr=attr, role=role, **kw)


def weisipeila_team(fire=3, wuji=2, extra_attr=None):
    """默认 5 位：神火3 + 神无极2；可选再塞 1 位普通精灵。"""
    out = []
    uid = 21
    for i in range(fire):
        out.append(unit(uid, 1, "神火", x=i % 3, y=i // 3))
        uid += 1
    for i in range(wuji):
        out.append(unit(uid, 1, "神无极", x=i % 3, y=(i + 1) % 3))
        uid += 1
    if extra_attr is not None:
        out.append(unit(uid, 1, extra_attr, x=2, y=2))
    return out


def king(team_units, uid=21):
    for u in team_units:
        if u.uid == uid:
            u.race_id = 7605
            u.name = "[灵初]万血之冠·薇斯佩拉"
            return u
    return None


class TestWeisipeilaCondition(unittest.TestCase):
    def test_threshold_five(self):
        team = weisipeila_team(3, 2)
        self.assertTrue(hero_fx.weisipeila_condition_met(team))
        # 4 位不够
        self.assertFalse(hero_fx.weisipeila_condition_met(weisipeila_team(2, 2)))
        # 契约兽不算“使用”的单位
        team2 = weisipeila_team(2, 2)
        team2[0].is_contract = True
        self.assertFalse(hero_fx.weisipeila_condition_met(team2))

    def test_other_attrs_do_not_count(self):
        # 6 位但 神光/神灵 不计入
        team = [unit(i, 1, "神光") for i in range(30, 35)]
        team.append(unit(35, 1, "神灵"))
        self.assertFalse(hero_fx.weisipeila_condition_met(team))


class TestWeisipeilaTrigger(unittest.TestCase):
    def _engine(self, team, hero=307605):
        enemies = [unit(1, 0, "神暗", hp=9e6, hp_max=9e6)]
        e = BattleEngine(enemies, team, hero_skills={1: hero}, rng=random.Random(7))
        e.current_big_round = 1
        return e

    def test_big_round_start_grants_dependency_crown_and_crit_all(self):
        team = weisipeila_team(3, 2, extra_attr="神暗")
        k = king(team)
        e = self._engine(team)
        before = {u.uid: u.crit_rate for u in e.sides[1].units}
        hero_fx.on_big_round_start(e, 1)
        for u in e.sides[1].alive_units():
            self.assertIn("血冠眷属", u.flags)
            self.assertTrue(u.has_status("血冠眷属"))
            # 暴击率 +20% 给全员（包括非神火）
            self.assertAlmostEqual(u.crit_rate, before[u.uid] + 0.20, places=6)
        self.assertIn("万血之冠", k.flags)
        self.assertTrue(k.has_status("万血之冠"))

    def test_duration_is_three_big_rounds(self):
        team = weisipeila_team(3, 2)
        e = self._engine(team)
        hero_fx.on_big_round_start(e, 1)
        for u in e.sides[1].alive_units():
            st = next(s for s in u.statuses if s.name == "血冠眷属")
            self.assertEqual(st.remaining_turns, hero_fx.WEISIPEILA_DURATION)

    def test_not_triggered_below_threshold(self):
        team = weisipeila_team(2, 2)  # 4 位
        k = king(team)
        e = self._engine(team)
        hero_fx.on_big_round_start(e, 1)
        for u in e.sides[1].alive_units():
            self.assertNotIn("血冠眷属", u.flags)
        self.assertNotIn("万血之冠", k.flags)

    def test_not_triggered_for_other_hero_skill(self):
        team = weisipeila_team(3, 2)
        k = king(team)
        e = self._engine(team, hero=307517)
        hero_fx.on_big_round_start(e, 1)
        for u in e.sides[1].alive_units():
            self.assertNotIn("血冠眷属", u.flags)
        self.assertNotIn("万血之冠", k.flags)

    def test_no_duplicate_aura(self):
        # 307605 的 +50000 / 25% / 20% 由 trial_stats 生效，hero_skills 不重复挂
        team = weisipeila_team(3, 2)
        e = self._engine(team)
        stats_before = [(u.hero_atk_boost, u.hero_dmg_red, u.final_hp_boost if hasattr(u, "final_hp_boost") else 0)
                        for u in e.sides[1].units]
        hero_fx.on_big_round_start(e, 1)
        stats_after = [(u.hero_atk_boost, u.hero_dmg_red, u.final_hp_boost if hasattr(u, "final_hp_boost") else 0)
                       for u in e.sides[1].units]
        self.assertEqual(stats_before, stats_after)


class TestXueguanPool(unittest.TestCase):
    def _engine(self, team=None):
        team = team or weisipeila_team(3, 2)
        e = BattleEngine([unit(1, 0, "神暗", hp=9e6, hp_max=9e6)], team,
                         hero_skills={1: 307605}, rng=random.Random(11))
        e.current_big_round = 1
        hero_fx.on_big_round_start(e, 1)
        return e

    def test_fire_full_and_other_half(self):
        self.assertAlmostEqual(hero_fx.dependency_charge("神火", 200.0), 200.0, places=6)
        self.assertAlmostEqual(hero_fx.dependency_charge("神无极", 200.0), 100.0, places=6)

    def test_accumulate_cap_1200(self):
        u = unit(40, 1, "神火")
        u.flags.add("血冠眷属")
        u.xueguan_pool = 0.0
        got = hero_fx.add_xueguan_pool(u, 900.0)
        self.assertEqual(got, 900.0)
        got2 = hero_fx.add_xueguan_pool(u, 800.0)
        self.assertEqual(got2, 300.0)  # 封顶 1200
        self.assertEqual(u.xueguan_pool, 1200.0)
        self.assertEqual(hero_fx.add_xueguan_pool(u, 100.0), 0.0)

    def test_cast_accumulates_by_mult(self):
        team = weisipeila_team(3, 2)
        k = king(team)
        e = self._engine(team)
        fire = next(u for u in e.sides[1].units if u.attr == "神火" and u.uid != k.uid)
        wuji = next(u for u in e.sides[1].units if u.attr == "神无极" and u.uid != k.uid)
        # 入池口径（返工 307605 收紧）：每个单位按自己的倍率入池。
        # registry.SkillHandler.get_skill_spec 基类：非灵初 普攻100/超杀200，灵初 普攻200/超杀400。
        # 灵力 = 本次伤害倍率（神火全额，其余减半）。
        fire.xueguan_pool = 0.0
        wuji.xueguan_pool = 0.0
        hero_fx.on_after_cast(e, fire, False)
        hero_fx.on_after_cast(e, wuji, False)
        # 非灵初普攻 100% → 神火 100 点，非神火减半 50 点
        self.assertAlmostEqual(fire.xueguan_pool, 100.0, places=6)
        self.assertAlmostEqual(wuji.xueguan_pool, 50.0, places=6)
        # 超杀 200% 再叠加 → 100 + 200 = 300
        hero_fx.on_after_cast(e, fire, True)
        self.assertAlmostEqual(fire.xueguan_pool, 300.0, places=6)
        # 薇斯佩拉本体（灵初）普攻 200% → 神火全额 200
        k.xueguan_pool = 0.0
        hero_fx.on_after_cast(e, k, False)
        self.assertAlmostEqual(k.xueguan_pool, 200.0, places=6)
        # 本体超杀：core_pets.WeisipeilaHandler 面板 mult_pct=200（不是基类 400），
        # 200 + 200 = 400 —— 入池量始终等于该单位自己的面板倍率。
        hero_fx.on_after_cast(e, k, True)
        self.assertAlmostEqual(k.xueguan_pool, 400.0, places=6)

    def test_teammate_never_gets_king_mult(self):
        """非本体队友拿不到自身倍率时入池 0，绝不套本体的 400/200。"""
        team = weisipeila_team(3, 2)
        king(team)
        e = self._engine(team)
        # 确认队伍里确实存在「无专属 handler」的队友（否则测不到 generic 分支）
        mate = next(u for u in e.sides[1].units if u.race_id not in hero_fx.WEISIPEILA_RACE_IDS)
        mate.xueguan_pool = 0.0
        # 人为让该单位的面板取不到（registry 抛错），且本次没有任何实际倍率
        import engine.skills.registry as reg
        saved = reg.get_handler_for_unit

        def _boom(*a, **kw):
            raise RuntimeError("no spec")

        reg.get_handler_for_unit = _boom
        try:
            hero_fx.on_after_cast(e, mate, True)
            self.assertAlmostEqual(mate.xueguan_pool, 0.0, places=6)
        finally:
            reg.get_handler_for_unit = saved

    def test_teammate_charges_own_actual_mult(self):
        """队友按自己本次实际生效倍率入池（total_share 分伤后 500% → 500 点，而非本体 400）。"""
        team = weisipeila_team(3, 2)
        king(team)
        e = self._engine(team)
        # 确认队伍里确实存在「无专属 handler」的队友（否则测不到 generic 分支）
        mate = next(u for u in e.sides[1].units if u.race_id not in hero_fx.WEISIPEILA_RACE_IDS)
        mate.xueguan_pool = 0.0
        from engine.damage import HitResult  # 只为构造本次实际倍率
        hits = [HitResult(attacker="a", target=mate.uid, mult_pct=500.0)]
        hero_fx.on_after_cast(e, mate, True, hits)
        self.assertAlmostEqual(mate.xueguan_pool, 500.0, places=6)

    def test_reset_on_big_round_start(self):
        team = weisipeila_team(3, 2)
        king(team)
        e = self._engine(team)
        for u in e.sides[1].alive_units():
            u.xueguan_pool = 500.0
        e.current_big_round = 2
        hero_fx.on_big_round_start(e, 1)
        for u in e.sides[1].alive_units():
            self.assertEqual(u.xueguan_pool, 0.0)

    def test_no_pool_without_dependency_flag(self):
        u = unit(50, 1, "神火")
        e = self._engine()
        u.xueguan_pool = 0.0
        hero_fx.on_after_cast(e, u, False)
        self.assertEqual(u.xueguan_pool, 0.0)

    # ---- 补盲 ①：generic 分支（基类 SkillHandler 队友按实际 HitResult.mult_pct 入池）----
    def test_generic_branch_uses_actual_hit_mult(self):
        """无专属 handler 的队友（基类 SkillHandler）走 generic 分支：
        实际倍率 500% > 基类面板（非灵初普攻100%）→ 取 500，再按属性折算入池。
        反向对照：实际倍率 50% < 基类面板 100% → 保留基类面板，不是 50 也不是 0。
        基类 get_skill_spec 的口径：神火/神无极 都不是灵初，is_super=True 时面板 200%
        """
        team = weisipeila_team(3, 2)
        king(team)
        e = self._engine(team)
        # 确认队伍里确实存在「无专属 handler」的队友（否则测不到 generic 分支）
        mate = next(u for u in e.sides[1].units if u.race_id not in hero_fx.WEISIPEILA_RACE_IDS)
        # 确认它真的没有专属 handler（否则这个用例测不到 generic 分支）
        from engine.skills import registry as reg
        h = reg.get_handler_for_unit(mate.race_id, mate.name)
        self.assertIs(type(h).get_skill_spec, reg.SkillHandler.get_skill_spec)
        self.assertFalse(mate.is_lingchu())

        from engine.damage import HitResult
        # 情形 A：神火队友，实际 500% > 面板 100% → 取 500，神火全额 → 500.0 灵力
        fire = unit(41, 1, "神火")
        fire.flags.add(hero_fx.XUEGUAN_DEPENDANT)
        fire.xueguan_pool = 0.0
        self.assertAlmostEqual(
            float(hero_fx.on_xueguan_cast(
                e, fire, True,
                [HitResult(attacker="a", target=1, mult_pct=500.0)])),
            500.0, places=6)
        self.assertAlmostEqual(fire.xueguan_pool, 500.0, places=6)

        # 情形 B：神火队友，实际 50% < 面板 200%（基类超杀）→ 取 200，而非 50；神火全额
        fire.xueguan_pool = 0.0
        self.assertAlmostEqual(
            float(hero_fx.on_xueguan_cast(
                e, fire, True,
                [HitResult(attacker="a", target=1, mult_pct=50.0)])),
            200.0, places=6)
        self.assertAlmostEqual(fire.xueguan_pool, 200.0, places=6)

        # 情形 C：神无极队友（非神火减半），实际 500% → 500 × 0.5 = 250
        wuji = unit(42, 1, "神无极")
        wuji.flags.add(hero_fx.XUEGUAN_DEPENDANT)
        wuji.xueguan_pool = 0.0
        self.assertAlmostEqual(
            float(hero_fx.on_xueguan_cast(
                e, wuji, True,
                [HitResult(attacker="a", target=1, mult_pct=500.0)])),
            250.0, places=6)
        self.assertAlmostEqual(wuji.xueguan_pool, 250.0, places=6)

        # 情形 D：神无极队友，实际 50% < 面板 200% → 取 200 再减半 → 100
        wuji.xueguan_pool = 0.0
        self.assertAlmostEqual(
            float(hero_fx.on_xueguan_cast(
                e, wuji, True,
                [HitResult(attacker="a", target=1, mult_pct=50.0)])),
            100.0, places=6)

    # ---- 补盲 ②：hits 透传链路（runner → hero_fx.on_after_cast → on_xueguan_cast）----
    def test_hits_pass_through_from_runner(self):
        """runner._execute_cast_body 里那一行 `hero_fx.on_after_cast(self, unit, is_super, hits)`
        把 hits 传到 hero_fx.on_after_cast，再进 on_xueguan_cast 参与入池。
        这里直接驱动那条链：hits 传 [mult_pct=300] → 300 点；hits 传 None → 退到面板 200 点。
        """
        team = weisipeila_team(3, 2)
        king(team)
        e = self._engine(team)
        from engine.damage import HitResult
        fire = next(u for u in e.sides[1].units
                    if u.attr == "神火" and u.race_id not in hero_fx.WEISIPEILA_RACE_IDS)
        # 该队友无专属 handler（基类 SkillHandler），unit.attr 为神火 → 全额入池
        self.assertAlmostEqual(hero_fx.dependency_charge(fire.attr, 300.0), 300.0, places=6)
        # 模拟 runner 中 handler/hero_fx 两个 on_after_cast 的调用顺序
        called = []

        class _Recorder:
            def on_after_cast(self, eng, u, is_super, hits):
                called.append(hits)

        # 真实断言入池数值（不是只断言被调用）
        for hits_arg in ([HitResult(attacker="a", target=1, mult_pct=300.0)], None):
            fire.xueguan_pool = 0.0
            called.clear()
            # === runner.py:782-783 的原样调用顺序 ===
            _Recorder().on_after_cast(e, fire, True, hits_arg)
            hero_fx.on_after_cast(e, fire, True, hits_arg)
            self.assertEqual(len(called), 1)
            self.assertIs(called[0], hits_arg)
            # 真实断言入池数值（不是只断言被调用）
            # 神火全额：hits 在 → 300% → 300 点；hits 缺 → 退到基类面板超杀 200% → 200 点
            expect = 300.0 if hits_arg is not None else 200.0
            self.assertAlmostEqual(fire.xueguan_pool, expect, places=6)


class TestCrownSettle(unittest.TestCase):
    def _engine(self, team, enemies=None):
        enemies = enemies or [unit(1, 0, "神暗", hp=9e6, hp_max=9e6)]
        e = BattleEngine(enemies, team, hero_skills={1: 307605}, rng=random.Random(13))
        e.current_big_round = 1
        hero_fx.on_big_round_start(e, 1)
        return e

    def _team_for_crown(self):
        team = weisipeila_team(3, 2)
        k = king(team)
        # 让 2 位友军成为最低血：神盾/神平衡优先
        shield = unit(31, 1, "神火", role="神盾", hp=1_000.0, hp_max=1_000_000.0,
                      base_hp_max=1_000_000.0)
        balance = unit(32, 1, "神无极", role="神平衡", hp=2_000.0, hp_max=2_000_000.0,
                       base_hp_max=2_000_000.0)
        attack = unit(33, 1, "神火", role="神攻", hp=3_000.0, hp_max=1_000_000.0,
                      base_hp_max=1_000_000.0)
        team.extend([shield, balance, attack])
        return team, k, shield, balance, attack

    def test_consume_2000_and_heal_lowest_two_prefers_shield_balance(self):
        team, k, shield, balance, attack = self._team_for_crown()
        e = self._engine(team)
        k.xueguan_pool = 2500.0
        shield.hp = 0.0
        shield.hp = 1_000.0
        balance.hp = 2_000.0
        attack.hp = 3_000.0
        healed = hero_fx.resolve_xueguan_crown(e, 1)
        self.assertIsNotNone(healed)
        self.assertEqual(sorted(healed), [31, 32])
        self.assertAlmostEqual(k.xueguan_pool, 500.0, places=6)
        self.assertAlmostEqual(shield.hp, 1_000.0 + 0.75 * 1_000_000.0, places=2)
        self.assertAlmostEqual(balance.hp, 2_000.0 + 0.75 * 2_000_000.0, places=2)
        self.assertEqual(attack.hp, 3_000.0 - 0.0)  # 未被治疗

    def test_insufficient_pool_no_heal(self):
        team, k, shield, balance, attack = self._team_for_crown()
        e = self._engine(team)
        k.xueguan_pool = 1999.0
        shield.hp = 100.0
        balance.hp = 200.0
        self.assertIsNone(hero_fx.resolve_xueguan_crown(e, 1))
        self.assertEqual(shield.hp, 100.0)
        self.assertAlmostEqual(k.xueguan_pool, 1999.0, places=6)

    def test_dead_king_cost_4000(self):
        team, k, shield, balance, attack = self._team_for_crown()
        e = self._engine(team)
        k.hp = 0.0
        self.assertFalse(k.alive)
        k.xueguan_pool = 3999.0
        self.assertIsNone(hero_fx.resolve_xueguan_crown(e, 1))
        k.xueguan_pool = 4000.0
        healed = hero_fx.resolve_xueguan_crown(e, 1)
        self.assertIsNotNone(healed)
        self.assertAlmostEqual(k.xueguan_pool, 0.0, places=6)

    def test_crown_active_only_three_big_rounds(self):
        team, k, shield, balance, attack = self._team_for_crown()
        e = self._engine(team)
        st = next(s for s in k.statuses if s.name == "万血之冠")
        self.assertEqual(st.remaining_turns, 3)
        # 手动耗尽层数后 settle 不再生效
        k.statuses = [s for s in k.statuses if s.name != "万血之冠"]
        k.xueguan_pool = 5000.0
        shield.hp = 100.0
        self.assertIsNone(hero_fx.resolve_xueguan_crown(e, 1))
        self.assertEqual(shield.hp, 100.0)

    def test_settle_once_per_big_round(self):
        team, k, shield, balance, attack = self._team_for_crown()
        e = self._engine(team)
        k.xueguan_pool = 5000.0
        shield.hp = 100.0
        balance.hp = 200.0
        self.assertTrue(hero_fx.settle_xueguan_crown(e, 1))
        self.assertAlmostEqual(k.xueguan_pool, 3000.0, places=6)
        # 同一大回合第二次不再结算
        self.assertFalse(hero_fx.settle_xueguan_crown(e, 1))
        self.assertAlmostEqual(k.xueguan_pool, 3000.0, places=6)

    def test_no_heal_when_dependency_missing(self):
        team, k, shield, balance, attack = self._team_for_crown()
        e = self._engine(team)
        k.flags.discard("血冠眷属")
        k.flags.discard("万血之冠")
        k.statuses = []
        k.xueguan_pool = 5000.0
        shield.hp = 100.0
        self.assertIsNone(hero_fx.settle_xueguan_crown(e, 1) or None)
        self.assertEqual(shield.hp, 100.0)

    def test_team_shared_pool_reaches_2000_and_revives_dead_ally(self):
        team, k, shield, balance, attack = self._team_for_crown()
        e = self._engine(team)
        # 单人封顶 1200，但全队合计 >= 2000 可触发并复活 hp==0 的阵亡队友
        k.xueguan_pool = 800.0
        shield.xueguan_pool = 800.0
        balance.xueguan_pool = 600.0
        attack.hp = 0.0
        shield.hp = 100.0
        healed = hero_fx.resolve_xueguan_crown(e, 1)
        self.assertIsNotNone(healed)
        self.assertEqual(sorted(healed), [31, 33])
        self.assertTrue(attack.alive)
        self.assertEqual(int(attack.hp), int(attack.base_hp_max * 0.75))
        remaining = sum(float(u.xueguan_pool) for u in e.sides[1].units)
        self.assertAlmostEqual(remaining, 200.0, places=6)

    def test_settle_allows_multiple_triggers_in_same_big_round_across_prs(self):
        team, k, shield, balance, attack = self._team_for_crown()
        e = self._engine(team)
        e.pr_counter[1] = 1
        k.xueguan_pool = 1200.0
        shield.xueguan_pool = 1000.0
        shield.hp = 100.0
        balance.hp = 200.0
        self.assertTrue(hero_fx.settle_xueguan_crown(e, 1))
        self.assertFalse(hero_fx.settle_xueguan_crown(e, 1))
        # 同一大回合推进到 pr=2，灵力再次达到 2000 时可结算第 2 次
        e.pr_counter[1] = 2
        k.xueguan_pool = 1000.0
        balance.xueguan_pool = 1000.0
        self.assertTrue(hero_fx.settle_xueguan_crown(e, 1))

    def test_revived_nuoya_triggers_recovery_combo(self):
        team = weisipeila_team(3, 2)
        k = king(team)
        nuoya = unit(60, 1, "神火", race_id=6877, role="神攻", hp=0.0,
                     hp_max=3_828_906.0, base_hp_max=3_828_906.0)
        nuoya.name = "厨魂激燃·诺亚"
        team.append(nuoya)
        e = self._engine(team)
        k.xueguan_pool = 1200.0
        nuoya.xueguan_pool = 1000.0
        healed = hero_fx.resolve_xueguan_crown(e, 1)
        self.assertEqual(healed, [60])
        self.assertTrue(nuoya.alive)
        self.assertEqual(len(nuoya.combo_ready), 1)
        self.assertEqual(nuoya.vigour_reserve, 1)

    def test_nuoya_skin_7702_uses_nuoya_chef_handler(self):
        from engine.skills.registry import get_handler_for_unit

        self.assertIs(
            type(get_handler_for_unit(7702, "香橙战宝·诺亚")),
            type(get_handler_for_unit(6874)),
        )


if __name__ == "__main__":
    unittest.main()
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


if __name__ == "__main__":
    unittest.main()
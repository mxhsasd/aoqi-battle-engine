"""7666 [灵初]至高王者·龙尊：回放分身活化 / 自由模拟分身生成 / 207666 互奶回血池。

三条覆盖点：
1. 回放（from_replay=True）里官方已登记 ibs=True 的分身实体（ias → is_phantom）被复用并活化参战，
   场上 7666 数量 == 官方登记数（不出现引擎自己新建的分身 uid）。
2. 自由模拟（from_replay=False）仍由 on_battle_enter 正常生成 2 个分身。
3. 207666「生命值最低的灵初王者龙恢复50%(3次)」按 race_id==7666 取池：348 分身互喂本体。
"""
import os
import random
import unittest

from engine.data_loader import load_battle_from_replay
from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.registry import get_handler_for_unit

RACE_LONGZUN = 7666

# 回放数据可能不在本机（别的机器 / CI），缺文件就跳过回放那一条
_REPLAY_34 = r"F:\奥奇传说\replays\战斗回放34.json"
_HAVE_REPLAY = os.path.exists(_REPLAY_34)


def longzun(uid, team, *, x=0, y=0, hp=5_000_000, hp_max=5_000_000,
            phantom=False, from_replay=True, power=False):
    u = Unit(
        uid=uid, team_id=team, race_id=RACE_LONGZUN,
        name="[灵初]至高王者·龙尊", x=x, y=y,
        hp=hp, hp_max=hp_max, base_hp_max=hp_max,
        atk=100_000, vigour=0, crit_rate=0.5, anti_crit_rate=10,
        hit_rate=10, dodge_rate=0, block_rate=0.5, pierce_rate=0,
        is_phantom=phantom, from_replay=from_replay,
        skill_ids={"normal": 107666, "super": 207666},
    )
    if power:
        u.flags.add("龙尊权能")
    return u


def fodder(uid, team):
    return Unit(
        uid=uid, team_id=team, race_id=7250, name=f"U{team}:{uid}", x=1, y=1,
        hp=900_000, hp_max=900_000, base_hp_max=900_000,
        atk=10_000, vigour=0, crit_rate=0, anti_crit_rate=10,
        hit_rate=10, dodge_rate=0, block_rate=0, pierce_rate=0,
    )


def engine_for(team0, team1=None):
    team1 = team1 if team1 is not None else [fodder(200, 1)]
    engine = BattleEngine(team0, team1, rng=random.Random(7))
    engine._phase_battle_enter()
    return engine


class WangzheReplayCloneTests(unittest.TestCase):
    """覆盖点 1：回放复用官方 ibs 分身，不重复新建。"""

    def test_replay_reuses_registered_clones_without_new_ones(self):
        body = longzun(10, 0, x=2, y=1, power=True)
        clone_a = longzun(11, 0, x=0, y=2, phantom=True)   # ibs=True → data_loader 记 is_phantom
        clone_b = longzun(12, 0, x=1, y=2, phantom=True)
        side_units = [body, clone_a, clone_b]
        engine = engine_for(side_units)

        units_7666 = [u for u in engine.sides[0].units if u.race_id == RACE_LONGZUN]
        # 官方登记 3 个 → 引擎场上也必须只有 3 个（不许冒出第 4 个自定义 uid 的分身）
        self.assertEqual(sorted(u.uid for u in units_7666), [10, 11, 12])
        # 分身被活化：不再被 field.alive_units 当死体过滤
        self.assertEqual(sorted(u.uid for u in engine.sides[0].alive_units()
                              if u.race_id == RACE_LONGZUN), [10, 11, 12])
        for clone in (clone_a, clone_b):
            self.assertFalse(clone.is_phantom)
            self.assertIn("wangzhe_clone", clone.flags)
            self.assertIn("灵初被动", clone.flags)
        # 本体只走入场面板，不带分身标记
        self.assertNotIn("wangzhe_clone", body.flags)

    def test_replay_without_registered_clone_creates_none(self):
        """官方没登记 ibs 分身时不许凭空生成（边界：活化不等于无条件生成）。"""
        body = longzun(20, 0, x=2, y=1, power=True)
        engine = engine_for([body])
        units_7666 = [u for u in engine.sides[0].units if u.race_id == RACE_LONGZUN]
        self.assertEqual([u.uid for u in units_7666], [20])

    def test_replay_entry_is_idempotent(self):
        body = longzun(30, 0, x=2, y=1, power=True)
        clone_a = longzun(31, 0, x=0, y=2, phantom=True)
        clone_b = longzun(32, 0, x=1, y=2, phantom=True)
        engine = engine_for([body, clone_a, clone_b])
        engine._phase_battle_enter()
        units_7666 = [u for u in engine.sides[0].units if u.race_id == RACE_LONGZUN]
        self.assertEqual(sorted(u.uid for u in units_7666), [30, 31, 32])

    @unittest.skipUnless(_HAVE_REPLAY, "缺少 战斗回放34.json 回放数据")
    def test_replay34_registered_clones_are_active(self):
        bundle = load_battle_from_replay(_REPLAY_34, 0)
        engine = BattleEngine(bundle.team0_units, bundle.team1_units, rng=random.Random(1))
        engine._phase_battle_enter()
        units_7666 = [u for u in engine.sides[0].units if u.race_id == RACE_LONGZUN]
        # 官方 3393 本体 + 3394/3395 两个 ibs 分身，引擎不得再多建 3397/3398
        self.assertEqual(sorted(u.uid for u in units_7666), [3393, 3394, 3395])
        active = sorted(u.uid for u in engine.sides[0].alive_units() if u.race_id == RACE_LONGZUN)
        self.assertEqual(active, [3393, 3394, 3395])


class WangzheFreeSimCloneTests(unittest.TestCase):
    """覆盖点 2：自由模拟 from_replay=False 正常生成分身。"""

    def test_unentitled_king_does_not_clone_or_receive_blade_or_stealth(self):
        yi = longzun(41, 0, x=0, y=0, from_replay=False)
        yi.name = "圣意解神·亦"
        yi.race_id = 7546
        henggui = longzun(42, 0, x=0, y=1, from_replay=False)
        henggui.name = "恒规秩序·龙尊"
        henggui.race_id = 7356
        henggui_companion = longzun(46, 0, x=1, y=1, from_replay=False)
        henggui_companion.name = "恒规秩序·龙尊"
        henggui_companion.race_id = 7355
        body = longzun(43, 0, x=2, y=2, from_replay=False)

        engine = engine_for([yi, henggui, henggui_companion, body])

        kings = [u for u in engine.sides[0].units if u.race_id == RACE_LONGZUN]
        self.assertEqual([u.uid for u in kings], [43])
        self.assertNotIn("龙尊权能", body.flags)
        self.assertNotIn("王者之刃", body.flags)
        self.assertFalse(body.has_status("隐身"))

    def test_entitled_king_with_two_longzun_generates_two_clones(self):
        henggui = longzun(44, 0, x=0, y=0, from_replay=False)
        henggui.name = "恒规秩序·龙尊"
        henggui.race_id = 7356
        henggui_companion = longzun(47, 0, x=0, y=2, from_replay=False)
        henggui_companion.name = "恒规秩序·龙尊"
        henggui_companion.race_id = 7355
        body = longzun(45, 0, x=1, y=0, from_replay=False)

        engine = engine_for([henggui, henggui_companion, body])

        kings = [u for u in engine.sides[0].units if u.race_id == RACE_LONGZUN]
        clones = [u for u in kings if "wangzhe_clone" in u.flags]
        self.assertIn("龙尊权能", body.flags)
        self.assertEqual(len(clones), 2)
        self.assertTrue(all("王者之刃" in u.flags for u in kings))
        self.assertTrue(any(u.has_status("隐身") for u in kings))

    def test_free_sim_generates_two_clones(self):
        body = longzun(40, 0, x=2, y=1, from_replay=False, power=True)
        engine = engine_for([body])
        side_units = [u for u in engine.sides[0].units if u.race_id == RACE_LONGZUN]
        self.assertEqual(len(side_units), 3)  # 本体 + 2 分身
        clones = [u for u in side_units if "wangzhe_clone" in u.flags]
        self.assertEqual(len(clones), 2)
        self.assertNotIn("wangzhe_clone", body.flags)
        for clone in clones:
            self.assertIsNot(clone, body)
            self.assertEqual(clone.team_id, 0)
            self.assertFalse(clone.from_replay)
            self.assertNotEqual((clone.x, clone.y), (body.x, body.y))
            self.assertIn("灵初被动", clone.flags)
        # 本体入场按 from_replay=False 走面板加血：先被灵初2.0 防暴>=200% 入场 +25%（runner.py:320-324），
        # 再由 7666 被动 +base_hp_max → hp_max 2 倍、hp 2.5 倍。
        self.assertEqual(body.hp_max, body.base_hp_max * 1.25 + body.base_hp_max)
        self.assertEqual(body.hp, body.base_hp_max * 1.25 + body.base_hp_max)

    def test_free_sim_clone_positions_avoid_occupied_slots(self):
        body = longzun(50, 0, x=2, y=1, from_replay=False, power=True)
        block1 = fodder(51, 0)
        block1.x, block1.y = 2, 0
        block2 = fodder(52, 0)
        block2.x, block2.y = 1, 0
        engine = engine_for([body, block1, block2])
        clones = [u for u in engine.sides[0].units if "wangzhe_clone" in u.flags]
        self.assertEqual(len(clones), 2)
        occupied = {(body.x, body.y), (2, 0), (1, 0)}
        for clone in clones:
            self.assertNotIn((clone.x, clone.y), occupied)


class WangzheHealPoolTests(unittest.TestCase):
    """覆盖点 3：207666 回血池按 race_id==7666 取，分身/本体互喂。"""

    def _after_cast(self, engine, unit):
        handler = get_handler_for_unit(unit.race_id, unit.name)
        handler.on_after_cast(engine, unit, True, [])

    def test_clone_heals_lowest_longzun_body(self):
        body = longzun(60, 0, x=2, y=1, hp=1_000_000, power=True)
        clone = longzun(61, 0, x=0, y=2, phantom=True)
        outsider = fodder(62, 0)
        outsider.hp = 100  # 全队最低血，但不是 7666 → 不该被喂
        engine = engine_for([body, clone, outsider])

        hp_before_body = body.hp
        hp_before_outsider = outsider.hp
        self._after_cast(engine, clone)
        # 分身 base_hp_max*50% 喂给同为 7666 的最低血本体
        self.assertEqual(body.hp, hp_before_body + round(clone.base_hp_max * 0.50))
        self.assertEqual(outsider.hp, hp_before_outsider)

    def test_body_heals_lowest_longzun_clone(self):
        body = longzun(70, 0, x=2, y=1, power=True)
        clone = longzun(71, 0, x=0, y=2, phantom=True, hp=800_000)
        engine = engine_for([body, clone])
        hp_before_clone = clone.hp
        self._after_cast(engine, body)
        self.assertEqual(clone.hp, hp_before_clone + round(body.base_hp_max * 0.50))

    def test_heal_budget_caps_at_three(self):
        body = longzun(80, 0, x=2, y=1, hp=1_000_000, power=True)
        clone = longzun(81, 0, x=0, y=2, phantom=True)
        engine = engine_for([body, clone])
        for _ in range(5):
            self._after_cast(engine, clone)
        self.assertEqual(clone.skill_budgets.get("wangzhe_heal"), 3)

    def test_pool_empty_when_no_longzun_alive(self):
        clone = longzun(90, 0, x=0, y=2, phantom=True)
        outsider = fodder(91, 0)
        engine = engine_for([clone, outsider])
        # 场上的 7666 全被打死后，池为空 → 不给非 7666 单位回血
        for u in engine.sides[0].units:
            if u.race_id == RACE_LONGZUN:
                u.hp = 0
        hp_before = outsider.hp
        self._after_cast(engine, clone)  # 啊？本体已死，池为空也不能炸
        self.assertEqual(outsider.hp, hp_before)
        self.assertEqual(clone.skill_budgets.get("wangzhe_heal"), 1)


class TestWangzheBladeAndStealth(unittest.TestCase):
    """覆盖点 4：[龙尊权能]不给分身抢名额、[王者之刃]与首位[隐身]及回合末转移。"""

    def test_power_goes_to_body_not_clone_and_front_gets_stealth(self):
        # 模拟回放预置：7355 占 1 个权能名额，7666 本体在后排、分身在前排
        order_body = Unit(
            uid=3356, name="[灵初]恒规秩序·龙尊", team_id=0, race_id=7355,
            hp=3_000_000, hp_max=3_000_000, base_hp_max=3_000_000,
            x=1, y=0, from_replay=True,
        )
        body = longzun(3393, 0, x=1, y=2, from_replay=True)
        clone_front = longzun(3394, 0, x=0, y=0, phantom=True, from_replay=True)
        clone_back = longzun(3395, 0, x=2, y=1, phantom=True, from_replay=True)
        engine = engine_for([order_body, body, clone_front, clone_back])
        self.assertIn("龙尊权能", body.flags)
        self.assertNotIn("龙尊权能", clone_front.flags)
        self.assertTrue(clone_front.has_status("隐身"))
        self.assertFalse(body.has_status("隐身"))
        self.assertIn("王者之刃", body.flags)
        self.assertIn("王者之刃", clone_front.flags)

    def test_blade_crit_grants_next_100_vigour_once_per_round_and_transfers_stealth(self):
        body = longzun(10, 0, x=0, y=1, power=True)
        clone1 = longzun(11, 0, x=1, y=1, phantom=True)
        clone1.vigour = 0
        body.vigour = 0
        engine = engine_for([body, clone1])
        # 确保初始隐身在最靠前的 body 上
        self.assertTrue(body.has_status("隐身"))
        handler = get_handler_for_unit(RACE_LONGZUN)
        from engine.damage import HitResult
        crit_hit = HitResult(attacker=body.name, target="x", target_uid=999, target_team=1, mult_pct=450.0, is_crit=True)
        handler.on_after_cast(engine, body, True, [crit_hit])
        self.assertEqual(clone1.vigour, 100)
        # 同一大回合再次暴击不重复加气势
        clone1.vigour = 0
        handler.on_after_cast(engine, body, True, [crit_hit])
        self.assertEqual(clone1.vigour, 0)
        # 自身完整回合结束后，隐身从 body 转移给下一位存活的 7666
        handler.on_full_turn_end(engine, body, 0)
        self.assertFalse(body.has_status("隐身"))
        self.assertTrue(clone1.has_status("隐身"))


if __name__ == "__main__":
    unittest.main()

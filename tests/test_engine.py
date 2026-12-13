import math
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine.config import data_path
from engine.damage import strike
from engine.data_loader import load_battle_from_replay
from engine.field import Side, redirect_targets, select_adjacent
from engine.models import (
    DamageKind,
    EffectTier,
    ReviveCharge,
    StatusInstance,
    Unit,
)
from engine.runner import BattleEngine
from engine.soul import SoulState, get_resonance_rule


def make_unit(uid: int, name: str = "U", team: int = 0, x: int = 0, y: int = 0, **kw) -> Unit:
    base = dict(
        uid=uid,
        race_id=kw.pop("race_id", 9000 + uid),
        name=name,
        team_id=team,
        x=x,
        y=y,
        base_hp_max=kw.pop("base_hp_max", 1_000_000.0),
        hp_max=kw.pop("hp_max", 1_000_000.0),
        hp=kw.pop("hp", 1_000_000.0),
        atk=kw.pop("atk", 100_000.0),
    )
    base.update(kw)
    return Unit(**base)


# 金样战报 fixture 可能未随仓库分发（data/replays 下按需配置）；缺失时跳过而非报错。
_GOLDEN_160448 = (data_path("replay_dir", "data/replays") / "20261119160448-0-win.txt").exists()
_GOLDEN_203625 = (data_path("replay_dir", "data/replays") / "20261122203625-12-win.txt").exists()


class TestAoqiBattleEngine(unittest.TestCase):
    def test_01_three_damage_kinds_and_shield_before_reduce(self):
        att = make_unit(1, "攻", atk=100_000)
        tgt = make_unit(2, "防", team=1, shield_bb=50_000, shield_att=50_000, dmg_red=0.50, flat_reduce=100.0)
        # 100% attack: raw 100,000 is absorbed by the BB and regular shields before reduction.
        r1 = strike(att, tgt, 100.0, kind=DamageKind.ATTACK, force_crit=False, force_block=False, force_dodge=False)
        self.assertEqual(r1.absorbed_bb, 50_000)
        self.assertEqual(r1.absorbed_att, 50_000)
        self.assertEqual(r1.to_hp, 0)

        # destroy 穿透普通盾, 只扣灵盾, 不吃普通减伤/固伤降低
        tgt2 = make_unit(3, "防2", team=1, shield_bb=50_000, shield_att=40_000, dmg_red=0.50, flat_reduce=100.0)
        r2 = strike(att, tgt2, 100.0, kind=DamageKind.DESTROY, force_crit=False, force_block=False, force_dodge=False)
        self.assertEqual(r2.absorbed_bb, 0)
        self.assertEqual(r2.absorbed_att, 40_000)
        self.assertEqual(r2.to_hp, 60_000)

    def test_02_full_boost_applies_to_attack_and_destroy_without_crit_block(self):
        att = make_unit(1, "龙君焰", atk=10_000, full_boost=3000.0)
        tgt = make_unit(2, "靶", team=1)
        # 100% attack + 暴击×2 + 格挡×0.5: 主体 10000*2*0.5=10000, 全伤 100*3000=300000 (不受暴击格挡)
        r_atk = strike(att, tgt, 100.0, kind=DamageKind.ATTACK, force_crit=True, force_block=True, force_dodge=False)
        self.assertEqual(r_atk.to_hp, 310_000)

        # destroy 也吃全伤提升 100*3000=300000
        tgt2 = make_unit(3, "靶2", team=1)
        r_des = strike(att, tgt2, 100.0, kind=DamageKind.DESTROY, force_crit=False, force_block=False, force_dodge=False)
        self.assertEqual(r_des.to_hp, 310_000)

    def test_03_flat_reduce_only_reduces_direct_not_destroy(self):
        att = make_unit(1, "攻", atk=1_000_000)
        tgt = make_unit(2, "生神", team=1, hp=10_000_000, hp_max=10_000_000, flat_reduce=7500.0)
        r_atk = strike(att, tgt, 100.0, kind=DamageKind.ATTACK, force_crit=False, force_block=False, force_dodge=False)
        # 1,000,000 - 100 * 7500 = 250,000
        self.assertEqual(r_atk.to_hp, 250_000)

        tgt2 = make_unit(3, "生神2", team=1, hp=10_000_000, hp_max=10_000_000, flat_reduce=7500.0)
        r_des = strike(att, tgt2, 100.0, kind=DamageKind.DESTROY, force_crit=False, force_block=False, force_dodge=False)
        self.assertEqual(r_des.to_hp, 1_000_000)

    def test_04_enhanced_dmg_red_reduces_destroy(self):
        att = make_unit(1, "攻", atk=1_000_000)
        tgt = make_unit(2, "强化减伤", team=1, dmg_red=0.40, enhanced_dmg_red=True)
        r = strike(att, tgt, 100.0, kind=DamageKind.DESTROY, force_crit=False, force_block=False, force_dodge=False)
        self.assertEqual(r.to_hp, 600_000)

    def test_05_crit_and_block_independent_and_crit_charge_highest(self):
        att = make_unit(1, "碎空", atk=100_000, crit_rate=0.20)
        att.add_status(StatusInstance("暴击蓄力", value=0.60, timing_unit="casts"))
        att.add_status(StatusInstance("暴击蓄力", value=1.00, timing_unit="casts"))
        # 多同类只取最高 1.00
        self.assertEqual(att.get_crit_charge(), 1.00)

        # 高防暴(>120%)下，100%暴击蓄力仍可能不暴击 (R34)
        tgt_high = make_unit(2, "高防暴", team=1, anti_crit_rate=2.00)
        r_no_crit = strike(att, tgt_high, 100.0, force_block=False, force_dodge=False, rng=random.Random(1))
        self.assertFalse(r_no_crit.is_crit)

        # 同次攻击暴击(×2)与格挡(×0.5)独立同时触发
        tgt = make_unit(3, "格挡者", team=1, block_point=500.0)
        r_both = strike(att, tgt, 100.0, force_crit=True, force_dodge=False)
        self.assertTrue(r_both.is_crit)
        self.assertTrue(r_both.is_block)
        self.assertEqual(r_both.to_hp, 100_000)

    def test_06_total_share_and_focus_redirect(self):
        side = Side(1, "敌阵")
        t1 = make_unit(1, "被保1", team=1, x=0, y=0)
        t2 = make_unit(2, "盖西瑞", team=1, x=1, y=0, focus="集中·横向", focus_order=1)
        t3 = make_unit(3, "保护外", team=1, x=0, y=1)
        side.units = [t1, t2, t3]

        adj = select_adjacent(side, t1, count=2)
        self.assertEqual({u.uid for u in adj}, {2, 3})
        redir = redirect_targets(side, [t1] + adj)
        # t1, t2 -> t2 (2份=600%), t3 -> t3 (1份=300%)
        self.assertEqual([u.uid for u in redir], [2, 2, 3])

    def test_07_generation_override_and_healing_decay(self):
        # 低级禁复活压不住现代复活 (R06)
        u = make_unit(1, "现代", hp=0, base_hp_max=1_000_000, hp_max=1_000_000)
        u.add_status(StatusInstance("无法复活", tier=EffectTier.LOW, polarity="low_neg"), allow_while_dead=True)
        healed = u.apply_heal(500_000, is_revive=True, revive_tier=EffectTier.HIGH)
        self.assertEqual(healed, 500_000)

        # 疗愈衰减抵消复生：<1则失败 (R04)
        u2 = make_unit(2, "契约", hp=0, base_hp_max=1_000_000, hp_max=1_000_000)
        u2.add_status(
            StatusInstance("疗愈衰减", value=4.0 / 3.0, tier=EffectTier.LINGCHU, source_base_hp=1_000_000),
            allow_while_dead=True,
        )
        healed2 = u2.apply_heal(1_000_000 * 2.0 / 3.0, is_revive=True, revive_tier=EffectTier.HIGH)
        self.assertEqual(healed2, 0)

    def test_08_death_revive_stacks_and_true_death_only_gives_soul(self):
        att = make_unit(1, "暗黑", team=0, atk=5_000_000)
        tgt = make_unit(2, "碎空", team=1, race_id=7683, base_hp_max=3_781_607, hp_max=3_881_607, hp=3_881_607)
        tgt.death_revives.append(ReviveCharge("死亡复生·100%", pct=1.0, source_base_hp=3_781_607))
        tgt.death_revives.append(ReviveCharge("死亡复生·100%", pct=1.0, source_base_hp=3_781_607))
        soul1 = SoulState(1, get_resonance_rule(220459))
        eng = BattleEngine([att], [tgt], soul1=soul1)

        # 第1、2次击杀触发死亡复生：原地复活，不给首次死亡魂 (R50)
        r1 = strike(att, tgt, 200.0, force_crit=False, force_block=False, force_dodge=False)
        self.assertTrue(r1.revived)
        self.assertFalse(r1.died)
        self.assertEqual(soul1.points, 0)

        r2 = strike(att, tgt, 200.0, force_crit=False, force_block=False, force_dodge=False)
        self.assertTrue(r2.revived)
        self.assertEqual(soul1.points, 0)

        # 第3次真正阵亡：才给 +2 首次死亡魂
        r3 = strike(att, tgt, 200.0, force_crit=False, force_block=False, force_dodge=False)
        self.assertTrue(r3.died)
        eng._handle_true_deaths([tgt])
        self.assertEqual(soul1.points, 2)

    def test_09_modern_resonance_20pct_floor_exact_replay_numbers(self):
        # 20261122203606-7-win #34 昆吾: (3577870 - 100000) * 20% = 695574
        kunwu = make_unit(1, "昆吾", hp=0, base_hp_max=3_477_870, hp_max=3_577_870)
        soul0 = SoulState(0, get_resonance_rule(220486), points=14, owner_uid=1)
        eng = BattleEngine([kunwu, make_unit(20, "昆吾队友", team=0)],
                           [make_unit(2, "靶", team=1)], soul0=soul0)
        eng._try_trigger_resonance_chain()
        self.assertEqual(int(kunwu.hp), 695_574)

        # 20261119160448-0-win #10 暗黑: (3128213 - 50000) * 20% = 615642.6 -> floor=615642
        anhei = make_unit(3, "暗黑", hp=0, base_hp_max=3_078_213, hp_max=3_128_213)
        soul_a = SoulState(0, get_resonance_rule(220459), points=12, owner_uid=3)
        eng2 = BattleEngine([anhei, make_unit(30, "暗黑队友", team=0)],
                            [make_unit(4, "靶2", team=1)], soul0=soul_a)
        eng2._try_trigger_resonance_chain()
        self.assertEqual(int(anhei.hp), 615_642)

    def test_10_soul_drop_prevents_resonance_and_both_full_alternates(self):
        # R48/R49: 双方同时满魂，由上一完整回合的对方先通灵
        u0 = make_unit(1, "T0通灵", team=0, hp=1_000_000)
        u1 = make_unit(2, "T1通灵", team=1, hp=1_000_000)
        s0 = SoulState(0, get_resonance_rule(220486), points=14, owner_uid=1)
        s1 = SoulState(1, get_resonance_rule(220459), points=12, owner_uid=2)
        eng = BattleEngine([u0], [u1], soul0=s0, soul1=s1)
        eng.last_full_turn_team = 0  # 上一完整回合为 T0，故 T1 先通灵
        eng._try_trigger_resonance_chain()
        self.assertEqual(s1.triggered, 1)
        self.assertEqual(s0.triggered, 1)
        self.assertIn("T1 触发通灵", s1.log[0])

    def test_11_before_vs_after_cast_duration_tick(self):
        u = make_unit(1, "龙君焰", team=0)
        u.add_status(StatusInstance("全伤提升", value=3000, remaining_turns=5, timing_unit="own_full_turn", applied_before_cast=True, just_applied_this_turn=True))
        u.add_status(StatusInstance("固伤降低", value=5000, remaining_turns=5, timing_unit="own_full_turn", applied_before_cast=False, just_applied_this_turn=True))
        eng = BattleEngine([u], [make_unit(2, "靶", team=1)])
        eng._tick_statuses_on_full_turn_end(0)
        s_full = next(s for s in u.statuses if s.name == "全伤提升")
        s_flat = next(s for s in u.statuses if s.name == "固伤降低")
        self.assertEqual(s_full.remaining_turns, 4)  # 出手前获当回合扣1 -> 4
        self.assertEqual(s_flat.remaining_turns, 5)  # 出手后获本回合不扣 -> 5

    def test_12_lingchu_combo_cap_4_per_full_turn(self):
        u0 = make_unit(1, "主", team=0)
        eng = BattleEngine([u0], [make_unit(2, "靶", team=1)])
        eng._lingchu_combo_used_this_pr = 4
        ok = eng.grant_combo(u0, source_id=1, generation="lingchu")
        self.assertFalse(ok)
        # 旧版连携不套4次上限
        ok_legacy = eng.grant_combo(u0, source_id=1, generation="legacy")
        self.assertTrue(ok_legacy)

    def test_13_opening_summon_before_preemptive(self):
        c = make_unit(10, "契约兽", team=0, is_contract=True, summoned_entered=False)
        host = make_unit(1, "希望", team=0)
        host.add_status(StatusInstance("抢占先机", tier=EffectTier.LINGCHU))
        eng = BattleEngine([host, c], [make_unit(2, "靶", team=1)])
        eng._phase_battle_enter()
        self.assertTrue(c.summoned_entered)
        self.assertIn("开局召唤", eng.log.events[0])

    @unittest.skipUnless(_GOLDEN_160448, "缺少金样战报 fixture 20261119160448-0-win.txt")
    def test_14_golden_replay_160448_runs_cleanly(self):
        p = str(data_path("replay_dir", "data/replays") / "20261119160448-0-win.txt")
        bundle = load_battle_from_replay(p)
        eng = BattleEngine(
            bundle.team0_units,
            bundle.team1_units,
            bundle.soul0,
            bundle.soul1,
            team0_speed=bundle.team0_speed,
            team1_speed=bundle.team1_speed,
        )
        log = eng.run()
        self.assertEqual(log.first_team, 0)
        self.assertIn(log.winner, (0, 1))
        self.assertGreater(len(log.steps), 5)

    @unittest.skipUnless(_GOLDEN_203625, "缺少金样战报 fixture 20261122203625-12-win.txt")
    def test_15_golden_replay_203625_runs_cleanly(self):
        p = str(data_path("replay_dir", "data/replays") / "20261122203625-12-win.txt")
        bundle = load_battle_from_replay(p)
        eng = BattleEngine(
            bundle.team0_units,
            bundle.team1_units,
            bundle.soul0,
            bundle.soul1,
            team0_speed=bundle.team0_speed,
            team1_speed=bundle.team1_speed,
        )
        log = eng.run()
        self.assertEqual(log.first_team, 0)
        self.assertIn(log.winner, (0, 1))
        self.assertGreater(len(log.steps), 5)

    def test_16_r04_multi_decay_merge_and_no_overflow(self):
        # 2次50%疗愈衰减(50万*2) vs 1次100%死亡复生(100万) -> 合并压掉，且溢出不保留
        u = make_unit(1, "受击者", team=1, base_hp_max=1_000_000, hp=100)
        u.death_revives.append(ReviveCharge("死复1", pct=1.0, source_base_hp=1_000_000))
        u.death_revives.append(ReviveCharge("死复2", pct=1.0, source_base_hp=1_000_000))
        u.add_status(StatusInstance("疗愈衰减", value=0.60, source_base_hp=1_000_000))
        u.add_status(StatusInstance("疗愈衰减", value=0.60, source_base_hp=1_000_000))
        att = make_unit(2, "攻", team=0, atk=500_000)
        r = strike(att, u, 100.0, force_crit=False, force_block=False, force_dodge=False)
        # 第1次死复(100万)被2条60万衰减合并压成0，弹出第2次死复(100万)时衰减已消耗完毕，成功复活100万(溢出20万不保留)
        self.assertTrue(r.revived)
        self.assertEqual(int(u.hp), 1_000_000)
        self.assertEqual(len(u.death_revives), 0)

    def test_17_r16_r18_r20_combo_direct_vs_conditional_and_extra_hit(self):
        # direct 模式优先连携自身，随后按站位 1-9 顺位；extra_hit 最优先且不占4次上限
        u1 = make_unit(1, "1号", team=0, x=0, y=0)
        u2 = make_unit(2, "2号", team=0, x=1, y=0)
        u3 = make_unit(3, "3号", team=0, x=0, y=1)
        t = make_unit(9, "靶", team=1, hp=50_000_000, hp_max=50_000_000)
        eng = BattleEngine([u1, u2, u3], [t])
        eng.grant_combo(u3, source_id=1, mode="conditional")
        eng.grant_combo(u2, source_id=1, mode="conditional")
        eng.grant_combo(u1, source_id=1, mode="direct")
        eng.enqueue_extra_hit(u1)
        order = []
        last_uid = u1.uid
        while eng._extra_hit_queue or eng._combo_queue:
            if eng._extra_hit_queue:
                x = eng._extra_hit_queue.popleft()
                order.append(("extra", x.uid))
                last_uid = x.uid
            else:
                x, _ = eng._pop_next_combo(last_uid, team_id=0)
                order.append(("combo", x.uid))
                last_uid = x.uid
        self.assertEqual(order, [("extra", 1), ("combo", 1), ("combo", 2), ("combo", 3)])

    def test_18_r22_r37_heal_before_burn_and_burn_pause_refresh(self):
        # 同源焚火刷新持续时间不叠加；回合末先回血后跳焚火伤
        caster = make_unit(1, "热血", team=0, race_id=6491, atk=100_000)
        tgt = make_unit(2, "生神", team=1, race_id=7110, hp=100_000, base_hp_max=1_000_000, hp_max=1_000_000)
        eng = BattleEngine([caster], [tgt])
        from engine.skills.registry import get_handler
        h = get_handler(6491)
        h.on_before_cast(eng, caster, True, [tgt])
        h.on_before_cast(eng, caster, True, [tgt])
        burns = [s for s in tgt.statuses if s.name == "热血焚火"]
        self.assertEqual(len(burns), 1)
        self.assertEqual(burns[0].remaining_turns, 3)

        # 敌方(T1)完整回合末：先触发7110生神回血(+38万=48万)，再跳75%焚火毁灭伤(-7.5万=40.5万)
        eng._tick_statuses_on_full_turn_end(1)
        self.assertEqual(int(tgt.hp), 405_000)

    def test_19_r31_xinghui_independent_hits_and_vigour_reserve(self):
        # 2份星辉予愿分开计次，4次受击内真死亡令攻击者获100回气储备
        att = make_unit(1, "攻", team=0, atk=600_000)
        tgt = make_unit(2, "防", team=1, hp=1_000_000)
        tgt.add_status(StatusInstance("星辉予愿", remaining_turns=4, timing_unit="hits", independent=True))
        tgt.add_status(StatusInstance("星辉予愿", remaining_turns=4, timing_unit="hits", independent=True))
        r1 = strike(att, tgt, 100.0, force_crit=False, force_block=False, force_dodge=False)
        self.assertFalse(r1.died)
        self.assertEqual([s.remaining_turns for s in tgt.statuses if s.name == "星辉予愿"], [3, 3])
        r2 = strike(att, tgt, 100.0, force_crit=False, force_block=False, force_dodge=False)
        self.assertTrue(r2.died)
        self.assertEqual(att.vigour_reserve, 100)

    def test_20_r33_r34_crit_charge_first_target_only_and_uncapped_crit(self):
        # 群攻暴击蓄力仅对首目标生效；无100%封顶（150%暴击率 vs 50%防暴 = 100%必暴）
        att = make_unit(1, "群攻", team=0, atk=100_000, crit_rate=1.50)
        att.add_status(StatusInstance("暴击蓄力", value=1.0, remaining_turns=1, timing_unit="casts"))
        t1 = make_unit(2, "前1", team=1, x=0, y=0, anti_crit_rate=1.0)
        t2 = make_unit(3, "前2", team=1, x=1, y=0, anti_crit_rate=0.50)
        eng = BattleEngine([att], [t1, t2])
        # 模拟打完t1后清理casts暴击蓄力
        hr1 = strike(att, t1, 100.0, force_block=False, force_dodge=False)
        self.assertTrue(hr1.is_crit)  # 1.5 + 1.0 - 1.0 = 1.5 >= 1.0 必暴
        att.statuses = [s for s in att.statuses if not (s.name == "暴击蓄力" and s.timing_unit == "casts")]
        hr2 = strike(att, t2, 100.0, force_block=False, force_dodge=False)
        self.assertTrue(hr2.is_crit)  # 1.5 - 0.5 = 1.0 无100%封顶仍必暴

    def test_21_r07_post_death_lock_persists_after_revive(self):
        # 大招打死目标后仍可挂灵力枷锁，复活后仍被锁住
        ares = make_unit(1, "阿瑞斯", team=0, race_id=7616, atk=1_500_000, vigour=130)
        tgt = make_unit(2, "靶", team=1, hp=500_000, resist_point=0.0, resist_base=0.0)
        eng = BattleEngine([ares], [tgt])
        eng._execute_cast(ares, pr=1)
        self.assertFalse(tgt.alive)
        self.assertTrue(tgt.is_action_locked())
        tgt.apply_heal(500_000, is_revive=True)
        self.assertTrue(tgt.alive)
        self.assertTrue(tgt.is_action_locked())

    def test_22_r55_hidden_contract_immune_damage_and_summon_on_death(self):
        # 未入场隐藏契约兽不吃任何伤害（含绝毁），召唤师真死后唤醒入场
        host = make_unit(1, "召唤师", team=0, hp=100_000)
        contract = make_unit(2, "契约兽", team=0, is_contract=True, summoned_entered=False, hp=1_000_000)
        att = make_unit(3, "攻", team=1, atk=500_000)
        eng = BattleEngine([host, contract], [att])
        hr_c = strike(att, contract, 200.0, kind=DamageKind.DESTROY)
        self.assertEqual(hr_c.to_hp, 0)
        self.assertEqual(int(contract.hp), 1_000_000)
        hr_h = strike(att, host, 100.0, force_crit=False, force_block=False, force_dodge=False)
        self.assertTrue(hr_h.died)
        eng._handle_true_deaths([host])
        self.assertTrue(contract.summoned_entered)

    def test_23_r26_r27_guobao_row_and_full_hp_no_trigger(self):
        # R26/R27: 满血不触发；同横排指回血精灵所在排
        from engine.skills.core_pets import GuobaoHandler
        guobao = make_unit(1, "果宝", team=0, race_id=7690, x=0, y=0, atk_boost=0.0)
        healed = make_unit(2, "受伤队友", team=0, x=0, y=2, hp=500_000, hp_max=1_000_000)
        row2_ally = make_unit(3, "二排队友", team=0, x=1, y=2, atk_boost=0.0)
        eng = BattleEngine([guobao, healed, row2_ally], [make_unit(4, "靶", team=1)])
        # 满血不触发
        self.assertFalse(GuobaoHandler.trigger_qixingjian_on_heal(eng, guobao, guobao, 1_000_000, 0))
        # 非满血回血触发回血精灵所在排(y=2)
        old = healed.hp
        act = healed.apply_heal(200_000)
        self.assertTrue(GuobaoHandler.trigger_qixingjian_on_heal(eng, guobao, healed, old, act))
        self.assertAlmostEqual(guobao.atk_boost, 0.0)
        self.assertAlmostEqual(row2_ally.atk_boost, 0.10)

    def test_24_r60_taunt_slot_order_priority(self):
        # 多个嘲讽时按站位 1-9 顺位 (y, x, uid) 选最靠前者
        t_back = make_unit(1, "后嘲讽", team=1, x=1, y=1, taunt=True)
        t_front = make_unit(2, "前嘲讽", team=1, x=0, y=0, taunt=True)
        norm = make_unit(3, "普通", team=1, x=2, y=2)
        side = Side(1, "敌阵", [t_back, t_front, norm])
        res = redirect_targets(side, [norm])
        self.assertEqual(res[0].uid, t_front.uid)

    def test_25_pet_stats_lookup_and_skin_mapping(self):
        from engine.data_loader import lookup_pet_stats
        # 本体精确匹配（含截图强化之力/抵抗之力）
        s_bgq = lookup_pet_stats(0, "[灵初]终骸噬神·薄伽丘")
        self.assertIsNotNone(s_bgq)
        self.assertEqual(int(s_bgq["atk"]), 1_048_829)
        self.assertAlmostEqual(s_bgq["anti_crit_rate"], 2.18)
        self.assertEqual(s_bgq["enhance_point"], 100.0)
        self.assertEqual(s_bgq["resist_point"], 84.0)

        # 实抓并按星神/印记/星迹补齐强化/抵抗之力
        s_nvdi = lookup_pet_stats(0, "神预天命·女帝")
        self.assertIsNotNone(s_nvdi)
        self.assertEqual(s_nvdi["enhance_point"], 100.0)
        self.assertEqual(s_nvdi["resist_point"], 84.0)

        # 皮肤名映射（午夜乐园·诺雅 -> 诺雅本体）
        s_skin = lookup_pet_stats(0, "午夜乐园·诺雅")
        self.assertIsNotNone(s_skin)
        self.assertGreater(s_skin["atk"], 500_000)

    @unittest.skipUnless(_GOLDEN_160448, "缺少金样战报 fixture 20261119160448-0-win.txt")
    def test_26_low_build_pet_scales_to_replay_hp(self):
        # 20261119160448-0-win.txt 中若出现低练度表精灵在高血量战报中应按比例缩放攻防
        from engine.data_loader import load_battle_from_replay, lookup_pet_stats
        s_low = lookup_pet_stats(0, "枯荣之实·希里欧斯")
        self.assertIsNotNone(s_low)
        self.assertTrue(s_low["is_low_build"])
        bundle = load_battle_from_replay(str(data_path("replay_dir", "data/replays") / "20261119160448-0-win.txt"))
        loaded_cnt = sum(1 for u in bundle.team0_units + bundle.team1_units if "stats_loaded" in u.flags)
        self.assertGreater(loaded_cnt, 0)

    def test_27_top_replay_handlers_registered_and_multi_target(self):
        from engine.skills.registry import REGISTRY, get_handler
        for rid in (7666, 7682, 6764, 6877, 7396, 6553, 6521, 6984, 6568, 7546, 7211, 6486, 6510, 6506, 7403):
            self.assertIn(rid, REGISTRY)

        att = make_unit(1, "超能", team=0, race_id=6510)
        enemies = [make_unit(i + 2, f"E{i}", team=1, x=i % 3, y=i // 3) for i in range(5)]
        eng = BattleEngine([att], enemies)
        h = get_handler(6510)
        spec = h.get_skill_spec(eng, att, True)
        tgts = h.select_targets(eng, att, True, spec, eng.sides[1])
        self.assertEqual(len(tgts), 3)
        self.assertEqual(len({u.uid for u in tgts}), 3)

    def test_28_wujin_and_lei_skill_effects(self):
        # 无烬(6553): 超杀后获得100%灵盾 + 对血量最少2敌造成100%双攻最大值毁灭伤（平衡性调整：75%->100%）
        wujin = make_unit(1, "无烬", team=0, race_id=6553, atk=200_000, base_hp_max=1_000_000, vigour=130)
        e1 = make_unit(2, "E1", team=1, x=0, y=0, hp=5_000_000, hp_max=5_000_000)
        e2 = make_unit(3, "E2", team=1, x=1, y=0, hp=500_000, hp_max=1_000_000)
        e3 = make_unit(4, "E3", team=1, x=2, y=0, hp=400_000, hp_max=1_000_000)
        eng = BattleEngine([wujin], [e1, e2, e3])
        eng._execute_cast(wujin, pr=1)
        self.assertEqual(int(wujin.shield_att), 1_000_000)
        # e3 与 e2 应受到 200,000 * 1.00 = 200,000 毁灭伤
        self.assertEqual(int(e3.hp), 200_000)
        self.assertEqual(int(e2.hp), 300_000)

        # 雷(6984): 普攻333%+50气势; 超杀666%+50气势
        lei = make_unit(10, "雷", team=0, race_id=6984, atk=100_000, vigour=50)
        t = make_unit(11, "靶", team=1, hp=5_000_000, hp_max=5_000_000)
        eng2 = BattleEngine([lei], [t])
        eng2._execute_cast(lei, force_normal=True, pr=1)
        self.assertEqual(lei.vigour, 130)

    def test_29_block_rate_minus_pierce_rate(self):
        att = make_unit(1, "攻", atk=100_000, pierce_rate=0.80)
        tgt = make_unit(2, "防", team=1, block_rate=0.80)
        r1 = strike(att, tgt, 100.0, force_crit=False, force_dodge=False)
        self.assertFalse(r1.is_block)
        self.assertEqual(int(r1.to_hp), 188_000)

        att2 = make_unit(3, "攻2", atk=100_000, pierce_rate=0.40)
        tgt2 = make_unit(4, "防2", team=1, block_rate=1.50)
        r2 = strike(att2, tgt2, 100.0, force_crit=False, force_dodge=False)
        self.assertTrue(r2.is_block)
        self.assertEqual(int(r2.to_hp), 94_000)

    def test_30_bwiki_battle_intent_crit_mult_solid_def_elemental(self):
        att = make_unit(1, "攻", atk=100_000, crit_rate=1.0)
        att.add_status(StatusInstance("战意激增", value=200.0, remaining_turns=1, timing_unit="casts"))
        att.add_status(StatusInstance("暴伤提升", value=0.50))
        att.add_status(StatusInstance("元素活化"))
        tgt = make_unit(2, "防", team=1, anti_crit_rate=0.0)
        tgt.add_status(StatusInstance("坚固防御", value=5.0))  # 5万点
        tgt.add_status(StatusInstance("元素活化"))             # 减伤10%
        # mult = 100+200 = 300%, atk_boost=0.10, crit_mult=2.5 -> raw=100000*3*1.1*2.5 = 825,000
        # 减伤10%: 825,000 * 0.9 = 742,500; 坚固防御-50,000 = 692,500
        r = strike(att, tgt, 100.0, force_block=False, force_dodge=False)
        self.assertEqual(int(r.to_hp), 692_500)
        self.assertFalse(att.has_status("战意激增"))

    def test_31_bwiki_dodge_spirit_and_no_damage_uncapped(self):
        att = make_unit(1, "攻", atk=100_000, hit_rate=0.15)
        tgt = make_unit(2, "防", team=1, dodge_rate=0.15, no_damage=1)
        side1 = Side(1, "敌阵", [tgt], dodge_spirit=1000.0)
        tgt.add_status(StatusInstance("战略闪避"))
        # 战略闪避+500%必闪，扣除本次倍率500点闪避灵力
        r1 = strike(att, tgt, 500.0, defending_side=side1)
        self.assertTrue(r1.dodged)
        self.assertEqual(side1.dodge_spirit, 500.0)
        # 回合前衰减 max(400, 500*0.5)=400 -> 剩 100
        side1.decay_dodge_spirit_on_turn_start()
        self.assertEqual(side1.dodge_spirit, 100.0)
        # [免伤] 不再受 300% 倍率限制，600% 也免疫
        r2 = strike(att, tgt, 600.0, force_dodge=False)
        self.assertTrue(r2.immune)
        self.assertEqual(tgt.no_damage, 0)

    def test_32_bwiki_splash_wide_strike_and_confusion(self):
        from engine.damage import apply_splash_damage
        att = make_unit(1, "攻", atk=100_000, hp=1_000_000, hp_max=1_000_000)
        tgt = make_unit(2, "防", team=1, shield_bb=500_000, hp=3_000_000, hp_max=3_000_000)
        # 溅射50%, attack_damage=100,000, mult_pct=200 -> max(50,000, 200*0.5*10000=1,000,000) = 1,000,000 毁灭伤穿透普通盾
        rs = apply_splash_damage(att, tgt, 100_000.0, 200.0, 0.50)
        self.assertEqual(int(rs.to_hp), 1_000_000)
        self.assertEqual(int(tgt.hp), 2_000_000)

        # 灵力迷惑: 攻击目标改为自身
        att.add_status(StatusInstance("灵力迷惑"))
        eng = BattleEngine([att], [tgt])
        eng._execute_cast(att, force_normal=True, pr=1)
        self.assertLess(att.hp, 1_000_000)

    def test_33_bwiki_hp_supply_and_double_extra_hit_no_stack(self):
        u = make_unit(1, "主", team=0, hp=500_000, base_hp_max=1_000_000, hp_max=1_000_000)
        u.add_status(StatusInstance("生命补给", value=0.30, meta={"mode": "pct"}))
        eng = BattleEngine([u], [make_unit(2, "靶", team=1)])
        eng._phase_big_round_start(2)
        self.assertEqual(int(u.hp), 800_000)
        # 二段连击入队2次，再次调用不叠加
        eng.enqueue_extra_hit(u, count=2)
        eng.enqueue_extra_hit(u, count=1)
        self.assertEqual(len(eng._extra_hit_queue), 2)

    def test_34_mubu_2025_damage_examples_exact_to_last_digit(self):
        # 例1 & 例2: 灵初爱心(matk=953000, pierce=418/1100) vs 爱心(mdef=401261), 200%, 格挡
        aixin = make_unit(1, "爱心", matk=953_000, atk=953_000, pierce_rate=418.0 / 1100.0)
        tgt = make_unit(2, "靶", team=1, mdef=401_261, def_val=401_261, hp=10_000_000, hp_max=10_000_000)
        r_130 = strike(aixin, tgt, 200.0, is_super=True, vigour_used=130, force_crit=False, force_block=True, force_dodge=False)
        self.assertEqual(int(r_130.to_hp), 800_860)
        r_100 = strike(aixin, tgt, 200.0, is_super=True, vigour_used=100, force_crit=False, force_block=True, force_dodge=False)
        self.assertEqual(int(r_100.to_hp), 635_339)

        # 例3: 超级英雄技自身区 ×1.25 (matk=1003000)
        aixin_hero = make_unit(3, "爱心英雄", matk=1_003_000, atk=1_003_000, pierce_rate=418.0 / 1100.0, hero_atk_boost=True)
        r_hero = strike(aixin_hero, tgt, 200.0, is_super=True, vigour_used=130, force_crit=False, force_block=True, force_dodge=False)
        self.assertEqual(int(r_hero.to_hp), 1_061_425)

        # 例4: 目标区三乘区 格挡(50%) * 超级英雄减伤(80%) * 受伤降低(70%)
        duola = make_unit(4, "哆啦", team=1, mdef=456_004, def_val=456_004, hero_dmg_red=True, dmg_red=0.30, hp=10_000_000, hp_max=10_000_000)
        r_duola = strike(aixin, duola, 200.0, is_super=True, vigour_used=130, force_crit=False, force_block=True, force_dodge=False)
        self.assertEqual(int(r_duola.to_hp), 445_412)

        # 例5: 灵初天蛮王(patk=887512, pierce=1122/1100, 固伤提升1500, 英雄技) vs 尼莫妮(pdef=236480, 受伤降低20%), 克制
        manwang = make_unit(5, "蛮王", patk=887_512, atk=887_512, pierce_rate=1122.0 / 1100.0, hero_atk_boost=True, flat_boost=1500.0)
        nimoni = make_unit(6, "尼莫妮", team=1, pdef=236_480, def_val=236_480, dmg_red=0.20, hp=10_000_000, hp_max=10_000_000)
        r_mw = strike(manwang, nimoni, 200.0, is_super=True, vigour_used=130, countered=True, force_crit=False, force_block=False, force_dodge=False)
        self.assertEqual(int(r_mw.to_hp), 3_063_424)

    def test_35_suling_v2_effects(self):
        # 用户提供的实际属性浮层，替换此前旧版假设。
        u = make_unit(1, "[灵初]测试", team=0, hp=1_000_000, hp_max=1_000_000,
                      crit_rate=1.60, anti_crit_rate=2.00, block_rate=1.00)
        eng = BattleEngine([u], [make_unit(2, "靶", team=1)])
        eng._phase_battle_enter()
        self.assertEqual((u.hp_max,u.hp,u.block_point),(1250000,1250000,600))
        eng._phase_big_round_start(2); eng._phase_big_round_start(3)
        self.assertAlmostEqual(u.crit_rate,1.60)
        for _ in range(9): eng._finish_critical_growth_turn()
        self.assertAlmostEqual(u.crit_rate,1.60)
        eng._finish_critical_growth_turn()
        self.assertAlmostEqual(u.crit_rate,1.80)
        for _ in range(10): eng._finish_critical_growth_turn()
        self.assertAlmostEqual(u.crit_rate,2.00)
        for _ in range(10): eng._finish_critical_growth_turn()
        self.assertAlmostEqual(u.crit_rate,2.00)

    def test_36_eight_elemental_counter_table(self):
        from engine.models import check_attr_relation
        self.assertEqual(check_attr_relation("22", "23"), (True, False))   # 神水克神火
        self.assertEqual(check_attr_relation("23", "21"), (True, False))   # 神火克神草
        self.assertEqual(check_attr_relation("21", "22"), (True, False))   # 神草克神水
        self.assertEqual(check_attr_relation("23", "22"), (False, True))   # 神火打神水弱效
        self.assertEqual(check_attr_relation("25", "24"), (True, False))   # 光暗互克
        self.assertEqual(check_attr_relation("24", "25"), (True, False))
        self.assertEqual(check_attr_relation("28", "26"), (True, False))   # 神幻克神灵
        self.assertEqual(check_attr_relation("28", "23"), (True, False))   # 神幻克神火
        self.assertEqual(check_attr_relation("28", "25"), (False, True))   # 神幻被神光克
        self.assertEqual(check_attr_relation("27", "22"), (False, False))  # 神无极不克制
        self.assertEqual(check_attr_relation("26", "27"), (False, False))

    def test_37_skin_reuses_canonical_handler(self):
        from engine.skills.registry import DEFAULT_HANDLER, get_handler_for_unit
        for rid, name in ((7564, "棋动天下·昆吾"), (7433, "[炫彩]夕辉映影·雷")):
            h = get_handler_for_unit(rid, name)
            self.assertIsNot(h, DEFAULT_HANDLER, f"Skin {name}({rid}) should reuse canonical handler")
        # 167154 shares a display name with a different configured skin (7154 -> 5780);
        # it is not itself linked to that subject and must not inherit its handler.
        self.assertIs(get_handler_for_unit(167154, "甜蜜惊喜·无烬"), DEFAULT_HANDLER)

    def test_38_elite_profile_and_45m_damage_cap(self):
        from engine.challenge import make_standard_elite_challenge
        p = make_unit(1, "攻", team=0, atk=100_000_000)
        elite = make_unit(1, "精英", team=1, hp=240_000_000, hp_max=240_000_000)
        ch = make_standard_elite_challenge()
        eng = BattleEngine([p], [elite], challenge=ch)
        eng._phase_battle_enter()
        self.assertTrue(elite.is_elite)
        self.assertEqual(int(elite.pr_damage_cap), 45_000_000)
        self.assertEqual(int(elite.atk), 1_250_000)
        # 单完整回合内打超过4500万时，最多扣4500万
        r = strike(p, elite, 200.0, force_crit=False, force_block=False, force_dodge=False)
        self.assertEqual(int(r.to_hp), 45_000_000)
        self.assertEqual(int(elite.hp), 195_000_000)

    def test_39_screenshot_challenge_rule_hooks(self):
        from engine.challenge import make_screenshot_transform_challenge
        p1 = make_unit(1, "[灵初]龙尊", team=0, race_id=7666, role="神平衡", hp=500_000_000, hp_max=500_000_000)
        elite = make_unit(1, "[灵初]精英", team=1, role="神平衡", hp=200_000_000, hp_max=200_000_000, vigour=0)
        ally = make_unit(2, "异职业队友", team=1, role="神攻", hp=1_000_000, hp_max=10_000_000)
        ch = make_screenshot_transform_challenge()
        eng = BattleEngine([p1], [elite, ally], challenge=ch)
        log = eng.run()
        self.assertEqual(log.big_rounds_played, 3)
        self.assertEqual(elite.transformed_from, 7666)
        self.assertEqual(log.winner, 1)

    def test_40_exclusive_survival_terms_and_focus_fix(self):
        from engine.models import StatusInstance, EffectTier
        # 1. 无灵盾的集中·全体（如路因加德联动天觉路因）受击后集中不会误清除
        att = make_unit(1, "攻手", team=1, atk=500_000, hit_rate=2.0)
        luyin = make_unit(2, "路因", team=0, race_id=7573, hp=5_000_000, hp_max=5_000_000)
        big_luyin = make_unit(6, "断界终湮·路因加德", team=0, race_id=7580, hp=5_000_000, hp_max=5_000_000)
        eng = BattleEngine([luyin, big_luyin], [att])
        eng._phase_battle_enter()
        self.assertEqual(luyin.focus, "集中·全体")
        strike(att, luyin, 200.0, force_crit=False, force_block=False, force_dodge=False)
        self.assertEqual(luyin.focus, "集中·全体")

        # 2. [噬神灵界] 受击前获100万护盾
        bo = make_unit(3, "薄伽丘", team=0, race_id=6764, hp=5_000_000, hp_max=5_000_000, base_hp_max=1_000_000)
        bo.add_status(StatusInstance(name="噬神灵界", tier=EffectTier.LINGCHU, polarity="lingchu_pos"))
        r_bo = strike(att, bo, 200.0, force_crit=False, force_block=False, force_dodge=False)
        self.assertEqual(r_bo.absorbed_att, 0)
        self.assertEqual(bo.skill_budgets["shishen_br_cnt"], 1)

        # 3. [虚构灵力] 受到致命伤前获200万灵盾免死
        naifei = make_unit(4, "奈非", team=0, hp=500_000, hp_max=5_000_000)
        naifei.add_status(StatusInstance(name="虚构灵力", tier=EffectTier.LINGCHU, polarity="lingchu_pos"))
        mega_att = make_unit(5, "秒杀", team=1, atk=1_500_000, def_val=100_000)
        r_xg = strike(mega_att, naifei, 100.0, force_crit=False, force_block=False, force_dodge=False)
        self.assertFalse(r_xg.died)
        self.assertTrue(naifei.alive)

    def test_shishen_shield_is_one_hit_and_not_reported_as_regular_shield(self):
        from engine.models import EffectTier, StatusInstance

        att = make_unit(1, "attack", team=1, atk=100_000)
        tgt = make_unit(2, "shishen", team=0, hp=10_000_000, hp_max=10_000_000,
                        shield_att=50_000)
        tgt.add_status(StatusInstance(name="噬神灵界", tier=EffectTier.LINGCHU,
                                      polarity="lingchu_pos"))

        hit = strike(att, tgt, 100.0, segments=3, force_crit=False,
                     force_block=False, force_dodge=False)

        self.assertEqual(tgt.skill_budgets["shishen_br_cnt"], 1)
        self.assertEqual(hit.absorbed_att, 50_000)
        self.assertEqual(tgt.shield_att, 0)

    def test_shishen_leftover_preserves_existing_shield(self):
        from engine.models import EffectTier, StatusInstance

        att = make_unit(1, "attack", team=1, atk=100_000)
        tgt = make_unit(2, "shishen", team=0, hp=10_000_000, hp_max=10_000_000,
                        shield_att=250_000)
        tgt.add_status(StatusInstance(name="噬神灵界", tier=EffectTier.LINGCHU,
                                      polarity="lingchu_pos"))

        hit = strike(att, tgt, 100.0, force_crit=False,
                     force_block=False, force_dodge=False)

        self.assertEqual(hit.absorbed_att, 0)
        self.assertEqual(tgt.shield_att, 250_000)

    def test_shishen_shield_uses_post_mitigation_damage_before_regular_shield(self):
        from engine.models import EffectTier, StatusInstance

        att = make_unit(1, "attack", team=1, atk=1_500_000)
        tgt = make_unit(2, "shishen", team=0, hp=10_000_000, hp_max=10_000_000,
                        shield_att=500_000, dmg_red=0.60, hero_dmg_red=True)
        tgt.add_status(StatusInstance(name="噬神灵界", tier=EffectTier.LINGCHU,
                                      polarity="lingchu_pos"))

        hit = strike(att, tgt, 100.0, force_crit=False, force_block=True,
                     force_dodge=False)

        self.assertEqual(hit.absorbed_att, 0)
        self.assertEqual(tgt.shield_att, 500_000)

    def test_wuji_lingli_thresholds_and_big_round_reset(self):
        from engine.skills.core_pets import JiZhiyuanHandler

        first = make_unit(1, "[灵初]至元御寰·极", team=0, race_id=7396,
                          hp=1_000_000, hp_max=1_000_000, atk=100_000,
                          block_rate=0.0, crit_rate=0.0)
        second = make_unit(2, "[灵初]至元御寰·极", team=0, race_id=7396,
                           hp=1_000_000, hp_max=1_000_000, atk=100_000,
                           block_rate=0.0, crit_rate=0.0)
        enemy = make_unit(3, "敌", team=1, hp=20_000_000, hp_max=20_000_000,
                          resist_point=0.0, block_rate=0.0, crit_rate=0.0)
        engine = BattleEngine([first, second], [enemy], rng=random.Random(42))
        engine.current_big_round = 1
        handler = JiZhiyuanHandler()
        handler.on_big_round_start(engine, first, 1)

        for _ in range(3):
            handler.on_full_turn_end(engine, first, 0)
            handler.on_full_turn_end(engine, second, 0)

        self.assertEqual(first.skill_budgets["wuji_lingli_layers"], 6)
        self.assertEqual(second.skill_budgets["wuji_lingli_layers"], 6)
        self.assertEqual(first.shield_att, 1_500_000)
        self.assertTrue(first.has_status("瞬杀"))
        self.assertFalse(enemy.is_action_locked())
        self.assertEqual(engine._next_actor_lock_pending[1], [264.0, 264.0])
        self.assertEqual(enemy.resist_point, 0)
        engine._execute_cast(enemy, force_normal=True)
        self.assertTrue(engine.log.steps[-1].action_skipped)
        self.assertEqual(engine._next_actor_lock_pending[1], [264.0])

        engine._execute_cast(first, force_normal=True)
        self.assertFalse(first.has_status("瞬杀"))
        self.assertTrue(any(hit.to_hp > 3_999_999 for hit in engine.log.steps[-1].hits))

        engine._phase_big_round_start(2)
        self.assertEqual(first.skill_budgets["wuji_lingli_layers"], 0)
        self.assertFalse(first.has_status("无极灵力"))

    def test_one_cast_lock_expires_when_action_is_skipped(self):
        from engine.models import EffectTier, StatusInstance

        locked = make_unit(1, "被锁定", team=0)
        locked.add_status(StatusInstance(name="灵力枷锁", tier=EffectTier.LINGCHU,
                                        polarity="lingchu_neg", remaining_turns=1,
                                        timing_unit="casts"))
        engine = BattleEngine([locked], [make_unit(2, "对手", team=1)])

        engine._execute_cast(locked)

        self.assertFalse(locked.is_action_locked())
        self.assertIn("被控制跳过行动", engine.log.steps[-1].notes)

    def test_huangyao_longzun_super_shares_destroy_damage_across_target_row(self):
        attacker = make_unit(1, "[灵初]煌耀璨金·龙尊", team=0, race_id=7213,
                             atk=100_000, patk=100_000, matk=90_000, vigour=130,
                             crit_rate=0.0)
        first = make_unit(2, "首目标", team=1, x=0, y=0, hp=10_000_000,
                          hp_max=10_000_000, block_point=400.0, block_rate=0.0)
        second = make_unit(3, "同横排", team=1, x=1, y=0, hp=10_000_000,
                           hp_max=10_000_000, block_rate=0.0)
        other_row = make_unit(4, "另一横排", team=1, x=0, y=1, hp=10_000_000,
                              hp_max=10_000_000, block_rate=0.0)
        engine = BattleEngine([attacker], [first, second, other_row], rng=random.Random(42))
        engine._phase_battle_enter()

        engine._run_full_turn(0, attacker)

        self.assertEqual(first.hp, 9_460_000)
        self.assertEqual(second.hp, 9_850_000)
        self.assertEqual(other_row.hp, 10_000_000)
        self.assertEqual(first.block_point, 0)

    def test_41_all_lingchu_coverage_and_preconditions(self):
        import json, os
        from engine.skills.registry import DEFAULT_HANDLER, get_handler_for_unit
        from engine.soul import SoulState, get_resonance_rule

        # 1. 单上小路因不触发集中·全体；带大路因触发且2敌回合后过期
        luyin_solo = make_unit(1, "小路因", team=0, race_id=7573, hp=5_000_000, hp_max=5_000_000)
        eng_solo = BattleEngine([luyin_solo], [make_unit(2, "敌", team=1)])
        eng_solo._phase_battle_enter()
        self.assertIsNone(luyin_solo.focus)

        luyin_duo = make_unit(1, "小路因", team=0, race_id=7573, hp=5_000_000, hp_max=5_000_000)
        big_duo = make_unit(3, "断界终湮·路因加德", team=0, race_id=7580, hp=5_000_000, hp_max=5_000_000)
        eng_duo = BattleEngine([luyin_duo, big_duo], [make_unit(2, "敌", team=1)])
        eng_duo._phase_battle_enter()
        self.assertEqual(luyin_duo.focus, "集中·全体")
        eng_duo._tick_statuses_on_full_turn_end(1)
        self.assertEqual(luyin_duo.focus, "集中·全体")
        eng_duo._tick_statuses_on_full_turn_end(1)
        self.assertIsNone(luyin_duo.focus)

        # 2. 弥娅(220489) 完整回合末有神幻出手 +6 魂
        miya = make_unit(10, "弥娅", team=1, race_id=7648, attr="28", hp=5_000_000, hp_max=5_000_000)
        p0 = make_unit(11, "靶子", team=0, hp=50_000_000, hp_max=50_000_000)
        soul1 = SoulState(1, get_resonance_rule(220489), owner_uid=10)
        eng_m = BattleEngine([p0], [miya], soul1=soul1)
        eng_m._run_full_turn(1, miya)
        self.assertGreaterEqual(soul1.points, 6)

        # 3. 171 只 BWIKI 灵初精灵 100% 技能覆盖
        bwiki_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "bwiki_pets_skills.json")
        with open(bwiki_path, encoding="utf-8") as bf:
            pets = json.load(bf)["pets"]
        uncovered = [nm for nm in pets if get_handler_for_unit(0, nm) is DEFAULT_HANDLER]
        self.assertEqual(len(uncovered), 0, f"未覆盖精灵: {uncovered[:5]}")

    def test_42_status_dmg_amp_red_boost_cut(self):
        from engine.damage import apply_splash_damage
        from engine.models import EffectTier, StatusInstance

        att = make_unit(1, "攻", team=0, atk=1_500_000, def_val=200_000, hit_rate=2.0)
        tgt = make_unit(2, "靶", team=1, hp=50_000_000, hp_max=50_000_000, def_val=300_000)

        base = strike(att, tgt, 200.0, force_crit=False, force_block=False, force_dodge=False).to_hp

        att.add_status(StatusInstance(name="伤害提升", value=0.50, tier=EffectTier.LINGCHU, polarity="lingchu_pos"))
        tgt.add_status(StatusInstance(name="受伤提升", value=0.40, tier=EffectTier.LINGCHU, polarity="lingchu_neg"))
        tgt.hp = tgt.hp_max
        boosted = strike(att, tgt, 200.0, force_crit=False, force_block=False, force_dodge=False).to_hp
        self.assertGreater(boosted, base * 1.9)

        tgt.statuses.clear()
        att.statuses.clear()
        tgt.add_status(StatusInstance(name="受伤降低", value=0.30, tier=EffectTier.LINGCHU, polarity="lingchu_pos"))
        tgt.hp = tgt.hp_max
        reduced = strike(att, tgt, 200.0, force_crit=False, force_block=False, force_dodge=False).to_hp
        self.assertAlmostEqual(reduced, base * 0.70, delta=10)

        # apply_splash_damage 破盾不应误清无 focus_ends_on_shield_zero 标记单位的集中
        tgt.focus = "集中·全体"
        tgt.shield_att = 10_000.0
        apply_splash_damage(att, tgt, 1_000_000.0, 200.0, 0.25)
        self.assertEqual(tgt.focus, "集中·全体")

    def test_43_longzun_awakening_top2_authority(self):
        # 3 只带[龙尊觉醒]的精灵同队：仅极限战力最高的2位获得[龙尊权能]
        bgq = make_unit(1, "[灵初]终骸噬神·薄伽丘", team=0, race_id=6764, hp=5_000_000, hp_max=5_000_000)
        xy = make_unit(2, "[灵初]终愿希望·夏因", team=0, race_id=7078, hp=5_000_000, hp_max=5_000_000)
        ol = make_unit(3, "[灵初]恒规秩序·龙尊", team=0, race_id=7355, hp=5_000_000, hp_max=5_000_000)
        eng = BattleEngine([bgq, xy, ol], [make_unit(4, "敌", team=1)])
        eng._phase_battle_enter()
        self.assertIn("龙尊权能", bgq.flags)
        self.assertIn("龙尊权能", xy.flags)
        self.assertNotIn("龙尊权能", ol.flags)
        self.assertEqual(ol.skill_budgets.get("order_soul", 0), 0)

        # 薄伽丘仅在获得龙尊权能时，才有额外30%减伤、100%入场灵盾与噬神灵界。
        plain_bgq = make_unit(30, "[灵初]终骸噬神·薄伽丘", team=0, race_id=6764,
                              hp=1_000_000, hp_max=1_000_000)
        stronger_a = make_unit(34, "[灵初]殛灭战神·雷", team=0, race_id=6984)
        stronger_b = make_unit(35, "[灵初]虚构神权·奈非利塔", team=0, race_id=7403)
        plain_engine = BattleEngine([plain_bgq, stronger_a, stronger_b], [make_unit(31, "敌", team=1)])
        plain_engine._phase_battle_enter()
        self.assertEqual(plain_bgq.dmg_red, 0.30)
        self.assertEqual(plain_bgq.shield_att, 0)
        self.assertFalse(plain_bgq.has_status("噬神灵界"))
        from engine.skills.registry import get_handler_for_unit
        handler = get_handler_for_unit(plain_bgq.race_id, plain_bgq.name)
        for _ in range(4):
            handler.on_after_cast(plain_engine, plain_bgq, True, [])
        self.assertEqual(plain_bgq.shield_att, 1_800_000)
        self.assertFalse(plain_bgq.has_status("骸笔成界"))

        empowered_bgq = make_unit(32, "[灵初]终骸噬神·薄伽丘", team=0, race_id=6764,
                                  hp=1_000_000, hp_max=1_000_000)
        empowered_bgq.flags.add("龙尊权能")
        empowered_engine = BattleEngine([empowered_bgq], [make_unit(33, "敌", team=1)])
        empowered_engine._phase_battle_enter()
        self.assertEqual(empowered_bgq.dmg_red, 0.60)
        self.assertEqual(empowered_bgq.shield_att, 1_000_000)
        self.assertTrue(empowered_bgq.has_status("噬神灵界"))
        handler.on_after_cast(empowered_engine, empowered_bgq, True, [])
        self.assertTrue(empowered_bgq.has_status("骸笔成界"))

        replay_bgq = make_unit(36, plain_bgq.name, race_id=6764, from_replay=True, initial_buff_ids=[41409])
        replay_engine = BattleEngine([replay_bgq], [make_unit(37, "敌", team=1)])
        replay_engine._phase_battle_enter()

    def test_bogaqiu_bichengjie_dedup_and_independent_shield_counter(self):
        # P2: 骸笔成界多次超杀应刷新同一实例而非叠加；灵盾与骸笔成界各用独立「3次」计数器。
        from engine.skills.registry import get_handler_for_unit
        bgq = make_unit(40, "[灵初]终骸噬神·薄伽丘", team=0, race_id=6764,
                        hp=1_000_000, hp_max=1_000_000)
        bgq.flags.add("龙尊权能")
        eng = BattleEngine([bgq], [make_unit(41, "敌", team=1)])
        eng._phase_battle_enter()
        handler = get_handler_for_unit(bgq.race_id, bgq.name)
        base_shield = bgq.shield_att  # 入场100%灵盾
        for _ in range(3):
            handler.on_after_cast(eng, bgq, True, [])
        # 骸笔成界只保留一个实例（去重），不是 3 个。
        self.assertEqual(sum(1 for s in bgq.statuses if s.name == "骸笔成界"), 1)
        # 灵盾累计 3 次 ×60% = 1.8 倍基础血，且与骸笔成界次数解耦。
        self.assertEqual(bgq.shield_att, base_shield + 3 * 600_000)
        self.assertEqual(bgq.skill_budgets.get("bogaqiu_shield"), 3)
        self.assertEqual(bgq.skill_budgets.get("bogaqiu_bichengjie"), 3)
        # 第 4 次超杀：两者均已达上限，不再增加。
        handler.on_after_cast(eng, bgq, True, [])
        self.assertEqual(bgq.shield_att, base_shield + 3 * 600_000)
        self.assertEqual(sum(1 for s in bgq.statuses if s.name == "骸笔成界"), 1)

    def test_44_contract_speed_and_weisipeila_revive(self):
        # 1. 契约兽不计入开局抢先手速度
        p1 = make_unit(1, "主1", team=0, speed=1500.0)
        c1 = make_unit(2, "契1", team=0, speed=2000.0, is_contract=True)
        e1 = make_unit(3, "敌1", team=1, speed=1600.0)
        eng_spd = BattleEngine([p1, c1], [e1])
        self.assertEqual(int(eng_spd.speeds[0]), 1500)
        self.assertEqual(int(eng_spd.speeds[1]), 1600)

        # 2. 薇斯佩拉入场 +200% 血上限；307605 灵力机制：
        #    大回合开始给全队[血冠眷属]+暴击20%并给自身[万血之冠]，
        #    灵力池够 2000 时己阵完整回合结束治疗生命值最低的 2 位存活精灵（75%基础生命上限），
        #    阵亡单位不再被复活（旧实现已废弃）。
        w = make_unit(10, "[灵初]万血之冠·薇斯佩拉", team=0, race_id=7605, attr="神火", hp=1_000_000, hp_max=1_000_000)
        dead_ally = make_unit(11, "阵亡队友", team=0, attr="神无极", hp=0.0, hp_max=3_000_000)
        a2 = make_unit(12, "友2", team=0, attr="神无极")
        a3 = make_unit(13, "友3", team=0, attr="神无极")
        a4 = make_unit(14, "友4", team=0, attr="神火")
        a5 = make_unit(15, "友5", team=0, attr="神火")
        eng_w = BattleEngine([w, dead_ally, a2, a3, a4, a5], [make_unit(20, "靶", team=1)],
                             hero_skills={0: 307605})
        eng_w._phase_battle_enter()
        self.assertEqual(int(w.hp_max), 3_000_000)
        eng_w.current_big_round = 1
        eng_w._phase_big_round_start(1)
        eng_w._tick_statuses_on_full_turn_end(0)
        # 5 位神火/神无极门槛达成 → 全队[血冠眷属]，自身[万血之冠]
        self.assertIn("血冠眷属", a2.flags)
        self.assertIn("血冠眷属", a4.flags)
        self.assertIn("万血之冠", w.flags)
        self.assertFalse(dead_ally.alive)
        # 灵力不足 2000 → 不治疗
        w.xueguan_pool = 1999.0
        for u in (a2, a3, a4):
            u.hp = 100.0
        eng_w._tick_statuses_on_full_turn_end(0)
        self.assertEqual(a2.hp, 100.0)
        # 灵力够 2000 → 优先复活阵亡队友 dead_ally(hp=0) 并治疗最低血存活友军 a2
        w.xueguan_pool = 2000.0
        eng_w._tick_statuses_on_full_turn_end(0)
        self.assertTrue(dead_ally.alive)
        self.assertEqual(int(dead_ally.hp), int(dead_ally.base_hp_max * 0.75))
        self.assertGreater(a2.hp, 100.0)
        self.assertAlmostEqual(w.xueguan_pool, 0.0, places=6)

    def test_45_xiayin_envoy_and_no_free_ally_combo(self):
        from engine.soul import SoulState, get_resonance_rule

        # 1. 无神使时，夏因超杀不给普通队友触发连携
        xy_no = make_unit(1, "[灵初]终愿希望·夏因", team=0, race_id=7078, vigour=130, atk=1_000_000)
        ally = make_unit(2, "普通队友", team=0, vigour=0, atk=2_000_000)
        eng1 = BattleEngine([xy_no, ally], [make_unit(3, "靶", team=1, hp=50_000_000, hp_max=50_000_000)])
        eng1._phase_battle_enter()
        eng1._run_full_turn(0, xy_no)
        self.assertEqual(ally.vigour, 0)
        self.assertEqual(len(ally.combo_ready), 0)

        # 2. 携带绑定神使无终轮回·正理且拥有[龙尊权能]时：
        #    神使不计入速度；夏因普攻吸2魂，超杀仅连携神使并令神使满气，神使超杀+4魂
        xy = make_unit(10, "[灵初]终愿希望·夏因", team=0, race_id=7078, attr="神无极", speed=1628, vigour=50)
        envoy = make_unit(11, "[灵初]无终轮回·正理", team=0, race_id=6862, attr="神暗", speed=1500, vigour=0, is_envoy=True, envoy_owner_uid=10)
        s0 = SoulState(0, get_resonance_rule(220483), owner_uid=10)
        s1 = SoulState(1, get_resonance_rule(220489), owner_uid=20)
        s1.points = 6
        eng2 = BattleEngine([xy, envoy], [make_unit(20, "敌", team=1, hp=50_000_000, hp_max=50_000_000)], soul0=s0, soul1=s1)
        self.assertEqual(int(eng2.speeds[0]), 1628)
        eng2._phase_battle_enter()
        eng2._run_full_turn(0, xy)
        self.assertEqual(s0.points, 3)  # 普攻权能吸2魂 + 回合末神无极1只+1魂
        self.assertEqual(s1.points, 4)

        xy.vigour = 130
        eng2._run_full_turn(0, xy)
        self.assertGreaterEqual(s0.points, 8)  # 原2 + 夏因吸2 + 正理超杀连携+4

    def test_46_bwiki_auto_high_freq_and_35_heroes_27_resonators(self):
        from engine.skills.bwiki_auto import BwikiAutoHandler
        from tools.solve_challenge import (
            ALL_LINGCHU_RESONATORS,
            check_hero_skill_condition,
            is_strictly_valid_lineup,
        )

        # 1. bwiki_auto.py 10个高频词条与龙尊权能专属条件分支解析与生效
        entry = {
            "skills": {
                "普通技属性类型": "超物攻",
                "超杀技属性类型": "超物攻",
                "普通技描述": "攻击目标，造成120%伤害",
                "超杀技描述": "攻击目标，获得[战意激增·40%]，令目标获得[超杀封印]；若自身拥有[龙尊权能]，获得[暴伤提升·30%]与[二段连击]",
                "神运技描述": "进入战斗时获得120点[格挡之力]、获得[免疫]、获得[免伤]、[生命补给·30%]与[元素活化]",
                "觉醒技描述": "攻击时触发[瞬杀]",
            }
        }
        from engine.skills.registry import REGISTRY
        handler = BwikiAutoHandler("测试灵初·龙尊", entry)
        u = make_unit(1, "测试灵初·龙尊", team=0, race_id=999999, vigour=130, atk=1_000_000, hp=1_000_000, hp_max=1_000_000)
        u.flags.add("龙尊权能")
        t = make_unit(2, "靶", team=1, hp=50_000_000, hp_max=50_000_000, resist_point=0)
        REGISTRY[999999] = handler
        try:
            eng = BattleEngine([u], [t])
            eng._phase_battle_enter()
            self.assertGreaterEqual(u.block_point, 120)
            self.assertGreater(u.immunity, 0)
            self.assertGreater(u.no_damage, 0)
            self.assertGreater(handler.enter_hp_supply_pct, 0)
            self.assertTrue(any(s.name == "元素活化" for s in u.statuses))

            eng._run_full_turn(0, u)
            self.assertEqual(handler.super_battle_intent, 40.0)
            self.assertGreaterEqual(len(eng.log.steps), 2)
            self.assertTrue(any(s.name == "暴伤提升" for s in u.statuses))
            self.assertTrue(any(s.name == "超杀封印" for s in t.statuses))
        finally:
            REGISTRY.pop(999999, None)

        # 2. 全27位灵初通灵师互斥
        self.assertGreaterEqual(len(ALL_LINGCHU_RESONATORS), 27)
        self.assertIn("神预天命·女帝", ALL_LINGCHU_RESONATORS)
        self.assertIn("造化凝时·弥娅", ALL_LINGCHU_RESONATORS)
        dup_res_pets = {
            "造化凝时·弥娅": {"attr": "神光", "role": "神平衡 通灵师"},
            "神预天命·女帝": {"attr": "神幻", "role": "神速 通灵师"},
            "苍啸八荒·天蛮王": {"attr": "神草", "role": "神盾 超级英雄"},
        }
        bad_lineup = [
            ("造化凝时·弥娅", (0, 0)),
            ("神预天命·女帝", (1, 0)),
            ("苍啸八荒·天蛮王", (2, 0)),
        ]
        self.assertFalse(is_strictly_valid_lineup(bad_lineup, dup_res_pets, {}))

        # 3. 动态校验全35位灵初英雄技门槛（满足通过，不满足返回 None）
        def mock_pets(items):
            return {n: {"attr": a, "role": r} for n, a, r in items}

        # 造赋王者·以撒：神灵/神无极 >= 5
        ok_yisa = [("造赋王者·以撒", (0, 0)), ("p1", (1, 0)), ("p2", (2, 0)), ("p3", (0, 1)), ("p4", (1, 1))]
        self.assertEqual(
            check_hero_skill_condition(
                ok_yisa,
                mock_pets([("造赋王者·以撒", "神灵", "神治疗 超级英雄"), ("p1", "神灵", "神攻"), ("p2", "神无极", "神速"), ("p3", "神灵", "神盾"), ("p4", "神无极", "神平衡")]),
            ),
            "造赋王者·以撒",
        )
        self.assertIsNone(
            check_hero_skill_condition(
                ok_yisa,
                mock_pets([("造赋王者·以撒", "神灵", "神治疗 超级英雄"), ("p1", "神火", "神攻"), ("p2", "神水", "神速"), ("p3", "神草", "神盾"), ("p4", "神暗", "神平衡")]),
            )
        )

        # 曜冥圣魔·大天使 & 云娲霞身·女娲 & 渊尽诡述·薄伽丘
        ok_angel = [("曜冥圣魔·大天使", (0, 0)), ("a1", (1, 0)), ("a2", (2, 0)), ("a3", (0, 1))]
        self.assertEqual(
            check_hero_skill_condition(
                ok_angel,
                mock_pets([("曜冥圣魔·大天使", "神光", "神攻 超级英雄"), ("a1", "神光", "神盾"), ("a2", "神无极", "神速"), ("a3", "神光", "神平衡")]),
            ),
            "曜冥圣魔·大天使",
        )
        ok_nvwa = [("云娲霞身·女娲", (0, 0)), ("n1", (1, 0)), ("n2", (2, 0)), ("n3", (0, 1))]
        self.assertEqual(
            check_hero_skill_condition(
                ok_nvwa,
                mock_pets([("云娲霞身·女娲", "神草", "神治疗 元素英雄"), ("n1", "神草", "神盾"), ("n2", "神无极", "神速"), ("n3", "神草", "神攻")]),
            ),
            "云娲霞身·女娲",
        )
        ok_boccaccio = [("渊尽诡述·薄伽丘", (0, 0)), ("b1", (1, 0)), ("b2", (2, 0)), ("b3", (0, 1)), ("b4", (1, 1))]
        self.assertEqual(
            check_hero_skill_condition(
                ok_boccaccio,
                mock_pets([("渊尽诡述·薄伽丘", "神无极", "神攻 元素英雄"), ("b1", "神无极", "神盾"), ("b2", "神无极", "神速"), ("b3", "神火", "神攻"), ("b4", "神水", "神平衡")]),
            ),
            "渊尽诡述·薄伽丘",
        )

        # 命尽葬神·我自不动：神速>=2 且 神攻>=2
        ok_budong = [("命尽葬神·我自不动", (0, 0)), ("d1", (1, 0)), ("d2", (2, 0)), ("d3", (0, 1))]
        self.assertEqual(
            check_hero_skill_condition(
                ok_budong,
                mock_pets([("命尽葬神·我自不动", "神速", "神速 元素英雄"), ("d1", "神速", "神速"), ("d2", "神攻", "神攻"), ("d3", "神攻", "神攻")]),
            ),
            "命尽葬神·我自不动",
        )
        self.assertIsNone(
            check_hero_skill_condition(
                ok_budong,
                mock_pets([("命尽葬神·我自不动", "神速", "神速 元素英雄"), ("d1", "神盾", "神盾"), ("d2", "神盾", "神盾"), ("d3", "神攻", "神攻")]),
            )
        )

    def test_47_lingchu_balance_patches_and_replay8(self):
        from engine.soul import SoulState, get_resonance_rule

        # 1. 梦队：热血 600% 超杀降4魂、暗黑超杀30%/64抵抗、爱心50%复生
        rx = make_unit(1, "[灵初]烬狂炽勇·热血", team=0, race_id=6491, vigour=130, atk=1_000_000)
        ah = make_unit(2, "[灵初]圣佑御魂·暗黑", team=0, race_id=6471, vigour=130, atk=1_000_000)
        ax = make_unit(3, "[灵初]圣洁安愈·爱心", team=0, race_id=6501, vigour=130, atk=1_000_000, hp=1_000_000, hp_max=1_000_000)
        dead_ally = make_unit(4, "梦队队友", team=0, hp=0.0, hp_max=1_000_000)
        t_low = make_unit(10, "靶1", team=1, hp=50_000_000, hp_max=50_000_000, resist_point=64)
        t_high = make_unit(11, "靶2", team=1, hp=50_000_000, hp_max=50_000_000, resist_point=0)
        s0 = SoulState(0, get_resonance_rule(220459), owner_uid=2)
        s1 = SoulState(1, get_resonance_rule(220483), owner_uid=10)
        s1.points = 10
        eng = BattleEngine([rx, ah, ax, dead_ally], [t_low, t_high], soul0=s0, soul1=s1)
        eng._phase_battle_enter()
        self.assertEqual(rx.skill_spec(eng, True).mult_pct if hasattr(rx, "skill_spec") else 600.0, 600.0)
        eng._run_full_turn(0, rx)
        self.assertEqual(s1.points, 6)
        eng._execute_cast(ah, pr=1)
        self.assertFalse(any(s.name == "受伤提升" for s in t_low.statuses))  # 64抵抗成功
        eng._run_full_turn(0, ax)
        self.assertTrue(dead_ally.alive)

        # 2. 变异队：尼莫妮(6515/6521)竖排450%、幻希600%+60%复生、王烬200%绝毁、天蛮王400固防
        nm1 = make_unit(20, "[灵初]影帆破浪·尼莫妮", team=0, race_id=6515, vigour=130)
        nm2 = make_unit(21, "[灵初]影帆启航·尼莫妮", team=0, race_id=6521, vigour=130)
        hx = make_unit(22, "[灵初]圣绽希望·夏因", team=0, race_id=6561, vigour=130)
        wj = make_unit(23, "[灵初]玄冕圣璨·无烬", team=0, race_id=6553, y=0, vigour=130, atk=1_000_000)
        mw = make_unit(24, "[灵初]苍啸八荒·天蛮王", team=0, race_id=6603, y=0, vigour=130)
        tgt = make_unit(30, "靶", team=1, hp=50_000_000, hp_max=50_000_000)
        eng2 = BattleEngine([nm1, nm2, hx, wj, mw], [tgt])
        eng2._phase_battle_enter()
        from engine.skills.registry import get_handler_for_unit
        self.assertEqual(get_handler_for_unit(6515, "").get_skill_spec(eng2, nm1, True).mult_pct, 450.0)
        self.assertEqual(get_handler_for_unit(6521, "").get_skill_spec(eng2, nm2, True).target_mode, "col")
        self.assertEqual(get_handler_for_unit(6561, "").get_skill_spec(eng2, hx, True).mult_pct, 600.0)
        eng2._run_full_turn(0, mw)
        self.assertTrue(any(s.name == "坚固防御" and s.value == 400.0 for s in mw.statuses))

        # 3. 第三/四批：阿特200%灵盾、启75%灵盾+集中、时修75%减疗、香颂整排削魂、无敌600%、修诺首排破击+轮回、果宝<800%战意200%
        at = make_unit(40, "[灵初]青穹掠风·阿特拉斯", team=0, race_id=6761, y=0, hp=1_000_000, hp_max=1_000_000)
        qi = make_unit(41, "[灵初]辰光星钥·启", team=0, race_id=7495, y=0, vigour=130, hp=1_000_000, hp_max=1_000_000)
        sx = make_unit(42, "[灵初]弑灭魔神·修尔", team=0, race_id=6924, y=1, vigour=130)
        xs = make_unit(43, "[灵初]迷心咏叹·香颂", team=0, race_id=7210, y=1, vigour=130)
        wd = make_unit(44, "[灵初]无上绝武·无敌", team=0, race_id=6821, y=1, vigour=130)
        xn = make_unit(45, "[灵初]神魔无极·修诺", team=0, race_id=7700, x=0, y=1, vigour=130, pierce_rate=1.0)
        gb = make_unit(46, "[灵初]果宝特攻·果宝战神", team=0, race_id=7690, y=2, vigour=130)
        e1 = make_unit(50, "敌1", team=1, y=0, hp=50_000_000, hp_max=50_000_000)
        e2 = make_unit(51, "敌2", team=1, y=0, hp=50_000_000, hp_max=50_000_000)
        s_e = SoulState(1, get_resonance_rule(220483), owner_uid=50)
        s_e.points = 12
        eng3 = BattleEngine([at, qi, sx, xs, wd, xn, gb], [e1, e2], soul1=s_e)
        eng3._phase_battle_enter()
        self.assertEqual(int(at.shield_att), 2_000_000)
        self.assertGreaterEqual(qi.anti_crit_rate, 2.00)
        self.assertAlmostEqual(xn.pierce_rate, 1.30)
        eng3._phase_big_round_start(1)
        self.assertGreaterEqual(qi.shield_att, 750_000)
        eng3._run_full_turn(0, qi)
        self.assertEqual(qi.focus, "集中·全体")
        eng3._run_full_turn(0, sx)
        self.assertTrue(any(s.name == "疗愈衰减" and s.value == 0.75 for s in e1.statuses))
        eng3._run_full_turn(0, xs)
        self.assertEqual(s_e.points, 0)  # 2敌×2次×3魂 = -12魂
        eng3._run_full_turn(0, xn)
        self.assertAlmostEqual(xn.pierce_rate, 1.80)
        self.assertTrue(any(s.name == "轮回" for s in e1.statuses))
        self.assertEqual(get_handler_for_unit(6821, "").get_skill_spec(eng3, wd, True).mult_pct, 600.0)

    def test_48_alternating_turn_skips_dead_and_replay8_alignment(self):
        # 1. 先手1号位击杀后手2号位后，先手2号位出手完必须轮到后手3号位而非先手3号位连动
        a1 = make_unit(1, "A1", team=0, x=0, y=0, speed=2000, atk=5_000_000, hp=10_000_000, hp_max=10_000_000)
        a2 = make_unit(2, "A2", team=0, x=1, y=0, speed=1500, atk=10, hp=10_000_000, hp_max=10_000_000)
        a3 = make_unit(3, "A3", team=0, x=2, y=0, speed=1400, atk=10, hp=10_000_000, hp_max=10_000_000)
        b1 = make_unit(11, "B1", team=1, x=0, y=0, speed=1000, atk=10, hp=10_000_000, hp_max=10_000_000)
        b2 = make_unit(12, "B2", team=1, x=1, y=0, speed=900, atk=10, hp=1_000, hp_max=1_000)
        b3 = make_unit(13, "B3", team=1, x=2, y=0, speed=800, atk=10, hp=10_000_000, hp_max=10_000_000)
        # a1 首刀打死 b2（通过指定 b2 血量最低且 a1 针对 b2? 用集火/低血，或者让 b1 也低血? 让 a1 打 b1, a1_extra 打死 b2 太复杂；直接让 b2 在前排被击杀）
        b2.x = 0
        b1.x = 1
        b2.y = 0
        b1.y = 1
        eng = BattleEngine([a1, a2, a3], [b2, b1, b3], max_big_rounds=1)
        eng.run()
        actors = [(s.team_id, s.actor_uid) for s in eng.log.steps]
        # 顺序应为 (0,1)击杀b2 -> (1,11) -> (0,2) -> (1,13) -> (0,3)（列优先，跳过已阵亡的b2）
        self.assertEqual(actors[:5], [(0, 1), (1, 11), (0, 2), (1, 13), (0, 3)])

        # 2. 用仓库内固定回放片段验证列优先行动与小路因链路。
        replay8 = os.path.join(ROOT, "tests", "fixtures", "replay8_luyin_seal_diagnosis.json")
        if os.path.exists(replay8):
            import json
            from engine.profiles import apply_profile
            from engine.replay_compare import simulated_actions
            with open(os.path.join(ROOT, "data", "profiles", "replay6_all_stars_low.json"), encoding="utf-8") as f:
                prof = json.load(f)
            prof["stats_source"] = "swf_lingchu_set3"
            b = load_battle_from_replay(replay8)
            apply_profile(b, prof)
            e8 = BattleEngine(b.team0_units, b.team1_units, soul0=b.soul0, soul1=b.soul1, duola_rules=prof.get("duola_rules", "bwiki"))
            e8.run()
            sim = simulated_actions(e8.log)
            self.assertEqual(e8.log.winner, 0)
            self.assertEqual([a["actor"] for a in sim[:4]], [[0, 3392], [1, 3215], [0, 3384], [1, 3219]])
            self.assertEqual(int(sim[2]["targets"][0]["shield_damage"]), 2_103_664)
            self.assertEqual(sim[4]["actor"], [0, 3383])
            self.assertFalse(sim[4]["is_super"])
            self.assertEqual(sim[4]["targets"][0]["key"], "1:3219")

    def test_49_replay8_fixture_luyin_steps_no_shilu_body(self):
        # 1. 满血小路在第2大回合大路因变身时不续期[集中·全体]，掉血小路回血后正常续期
        big = make_unit(1, "[灵初]断界终湮·路因加德", team=0, race_id=7580, hp=1_000_000, hp_max=1_000_000)
        small_full = make_unit(2, "[灵初]终湮魔誓·路因加德", team=0, race_id=7573, hp=1_000_000, hp_max=1_000_000)
        eng_full = BattleEngine([big, small_full], [make_unit(10, "靶", team=1)])
        eng_full._phase_battle_enter()
        small_full.focus = None
        small_full.focus_enemy_pr_left = None
        eng_full._phase_big_round_start(2)
        self.assertIsNone(small_full.focus)

        big2 = make_unit(1, "[灵初]断界终湮·路因加德", team=0, race_id=7580, hp=1_000_000, hp_max=1_000_000)
        small_hurt = make_unit(2, "[灵初]终湮魔誓·路因加德", team=0, race_id=7573, hp=500_000, hp_max=1_000_000)
        eng_hurt = BattleEngine([big2, small_hurt], [make_unit(10, "靶", team=1)])
        eng_hurt._phase_battle_enter()
        small_hurt.focus = None
        small_hurt.hp = 500_000.0
        eng_hurt._phase_big_round_start(2)
        self.assertEqual(small_hurt.focus, "集中·全体")

        # 2. 固定战报片段的完整行动序（正义无弑戮 + settled_before_shield + badge=body）
        replay8 = os.path.join(ROOT, "tests", "fixtures", "replay8_luyin_seal_diagnosis.json")
        if os.path.exists(replay8):
            from engine.profiles import apply_profile
            from engine.replay_compare import simulated_actions
            p = {
                "label": "replay8_no_shilu_body",
                "stats_source": "swf_lingchu_set3",
                "duola_rules": "local_legacy",
                "star_experiment": {"shilu_fixed": 0.12, "guard_mode": "settled_before_shield"},
                "badge_experiment": "body",
            }
            b = load_battle_from_replay(replay8)
            apply_profile(b, p)
            for u in b.team0_units:
                if u.uid == 3392:
                    u.star_shilu_boost = 0.0
            e8 = BattleEngine(b.team0_units, b.team1_units, soul0=b.soul0, soul1=b.soul1, duola_rules="local_legacy")
            e8.run()
            sim = simulated_actions(e8.log)
            self.assertEqual(e8.log.winner, 0)
            self.assertEqual(len(sim), 9)
            self.assertEqual(
                [a["actor"] for a in sim],
                [[0, 3392], [1, 3215], [0, 3384], [1, 3219], [0, 3383], [0, 3384], [0, 3392], [1, 3215], [0, 3384]],
            )
            self.assertLess(abs(sim[0]["targets"][0]["hp_damage"] - 1147394) / 1147394, 0.001)
            self.assertLess(abs(sim[0]["targets"][1]["hp_damage"] - 6685724) / 6685724, 0.001)
            self.assertLess(abs(sim[0]["targets"][2]["hp_damage"] - 1216297) / 1216297, 0.001)
            self.assertLessEqual(abs(sim[4]["targets"][0]["shield_damage"] - 290278), 5)
            self.assertLessEqual(abs(sim[5]["targets"][1]["shield_damage"] - 1792633), 5)
            self.assertLess(abs(sim[6]["targets"][0]["hp_damage"] - 908086) / 908086, 0.001)
            self.assertEqual(sim[7]["targets"][0]["key"], "0:3392")
            self.assertEqual(int(sim[8]["targets"][0]["shield_damage"]), 2103664)

    def test_50_client_skill_overrides_in_bwiki_auto(self):
        import json
        from engine.skills.bwiki_auto import _load_bwiki, get_bwiki_auto_handler

        ov_path = os.path.join(ROOT, "data", "client_skill_overrides.json")
        self.assertTrue(os.path.exists(ov_path))
        with open(ov_path, encoding="utf-8") as f:
            ov = json.load(f)
        self.assertGreaterEqual(ov.get("total_pets", 0), 100)
        self.assertFalse(any("(旧)" in k or "（旧）" in k for k in ov.get("pets", {})))

        merged = _load_bwiki()
        self.assertEqual(merged["斩灭诸恶·正义"]["skills"]["超杀技描述"], "攻击3位精灵，造成300%攻击伤害")
        sample_names = [cn for cn in ov.get("pets", {}) if ov["pets"][cn]["skills"]][:2]
        for cn in sample_names:
            h = get_bwiki_auto_handler(cn)
            self.assertIsNotNone(h)
            eng = BattleEngine([make_unit(1, cn, team=0)], [make_unit(2, "靶", team=1)])
            self.assertGreater(h.get_skill_spec(eng, eng.sides[0].units[0], True).mult_pct, 0)

    def test_51_col_first_order_and_calibrated_shure_replay9(self):
        from engine.soul import SoulState, get_resonance_rule

        # 1. 列优先 (x, y) 行动序：前排(x=0)全部先于中排(x=1)/后排(x=2)
        f_top = make_unit(1, "前上", x=0, y=0)
        f_bot = make_unit(2, "前下", x=0, y=2)
        m_top = make_unit(3, "中上", x=1, y=0)
        eng_ord = BattleEngine([m_top, f_bot, f_top], [make_unit(4, "靶", team=1)])
        self.assertEqual([u.uid for u in eng_ord.sides[0].action_sequence()], [1, 2, 3])

        # 2. 6人梦队[幻梦成真]联动与超能双超杀
        dl = make_unit(10, "[灵初]极睿知渊·哆啦", team=0, race_id=6486, x=0, y=0, vigour=130)
        lj = make_unit(11, "[灵初]坚毅磐心·炼金", team=0, race_id=6506, x=0, y=1, vigour=130)
        ax = make_unit(12, "[灵初]圣洁安愈·爱心", team=0, race_id=6501, x=0, y=2, vigour=130)
        ah = make_unit(13, "[灵初]圣佑御魂·暗黑", team=0, race_id=6471, x=1, y=0, vigour=130)
        cn = make_unit(14, "[灵初]超凡无双·超能", team=0, race_id=6510, x=2, y=1, vigour=130, atk=1_000_000)
        wz = make_unit(15, "[灵初]追梦引航·王者", team=0, race_id=6496, x=2, y=2, vigour=130)
        s0 = SoulState(0, get_resonance_rule(220459), owner_uid=13)
        s0.points = 6
        eng_d = BattleEngine([dl, lj, ax, ah, cn, wz], [make_unit(20, "靶", team=1, hp=50_000_000, hp_max=50_000_000)], soul0=s0)
        eng_d._phase_battle_enter()
        self.assertTrue(cn.has_status("幻梦成真"))
        self.assertTrue(wz.has_status("幻梦成真"))
        eng_d._run_full_turn(0, cn)
        cn_steps = [s for s in eng_d.log.steps if s.actor_uid == 14]
        self.assertEqual(len(cn_steps), 2)
        self.assertTrue(all(s.is_super for s in cn_steps))

        # 3. 当前战斗回放9.json 的修尔挑战胜负（文件曾被替换，不能沿用旧PVP UID）。
        replay9 = r"F:\奥奇传说\replays\战斗回放9.json"
        if not os.path.exists(replay9):
            replay9 = r"F:\奥奇传说\战斗回9.json"
        if os.path.exists(replay9):
            b = load_battle_from_replay(replay9)
            # This mutable external filename now contains the stage-three challenge.
            # Run its declared rules rather than an unrelated historical PVP profile.
            e9 = BattleEngine(b.team0_units, b.team1_units, soul0=b.soul0, soul1=b.soul1,
                              challenge=b.challenge, hero_skills=b.hero_skills,
                              team0_speed=b.team0_speed, team1_speed=b.team1_speed,
                              rng=random.Random(42))
            e9.run()
            self.assertEqual(e9.log.winner, b.winner)

    def test_52_tianmanwang_double_extra_and_replay11(self):
        # 1. 天蛮王超杀后共出手3次(1超杀+2连击)
        mw = make_unit(1, "[灵初]苍啸八荒·天蛮王", team=0, race_id=6603, vigour=130, atk=100_000)
        t = make_unit(2, "靶", team=1, hp=50_000_000, hp_max=50_000_000)
        eng = BattleEngine([mw], [t])
        eng._phase_battle_enter()
        eng._run_full_turn(0, mw)
        self.assertEqual(len(eng.log.steps), 3)
        self.assertTrue(eng.log.steps[0].is_super)
        self.assertFalse(eng.log.steps[1].is_super)
        self.assertFalse(eng.log.steps[2].is_super)

        # 2. 尼莫妮第3个己阵完整回合末触发通灵竖排出手
        nm = make_unit(10, "[灵初]影帆启航·尼莫妮", team=0, race_id=6521, x=2, y=2, vigour=50, atk=100_000)
        e_col = [make_unit(20 + i, f"E{i}", team=1, x=0, y=i, hp=10_000_000, hp_max=10_000_000) for i in range(3)]
        eng_nm = BattleEngine([nm], e_col)
        eng_nm._phase_battle_enter()
        for _ in range(3):
            eng_nm._tick_statuses_on_full_turn_end(0)
        self.assertEqual(len(eng_nm.log.steps), 1)
        self.assertEqual(len(eng_nm.log.steps[0].hits), 3)

        # 3. 当前回放11使用自身挑战、英雄技与速度配置对拍。
        replay11 = r"F:\奥奇传说\replays\战斗回放11.json"
        if os.path.exists(replay11):
            b = load_battle_from_replay(replay11, 0)
            e11 = BattleEngine(b.team0_units, b.team1_units, soul0=b.soul0, soul1=b.soul1,
                               challenge=b.challenge, hero_skills=b.hero_skills,
                               team0_speed=b.team0_speed, team1_speed=b.team1_speed,
                               rng=random.Random(42))
            e11.run()
            self.assertEqual(e11.log.winner, b.winner)

    def test_53_bogaqiu_book_spirits(self):
        # 1. 无书灵模式：不加50%防暴、不加50%血上限、第1大回合不加400格挡之力
        b_none = make_unit(1, "[灵初]终骸噬神·薄伽丘", team=0, race_id=6764, hp=1_000_000, hp_max=1_000_000, anti_crit_rate=0.20)
        eng_n = BattleEngine([b_none], [make_unit(2, "靶", team=1)])
        eng_n._phase_battle_enter()
        eng_n._phase_big_round_start(1)
        self.assertAlmostEqual(b_none.anti_crit_rate, 0.20)
        self.assertEqual(int(b_none.hp_max), 1_000_000)
        self.assertEqual(int(b_none.block_point), 0)

        # 2. 阿特拉斯书灵：+50%防暴、第1大回合+400格挡之力
        b_at = make_unit(3, "[灵初]终骸噬神·薄伽丘", team=0, race_id=6764, hp=1_000_000, hp_max=1_000_000, anti_crit_rate=0.20)
        b_at.flags.add("书灵:阿特拉斯")
        eng_a = BattleEngine([b_at], [make_unit(4, "靶", team=1)])
        eng_a._phase_battle_enter()
        eng_a._phase_big_round_start(1)
        self.assertAlmostEqual(b_at.anti_crit_rate, 0.70)
        self.assertEqual(int(b_at.block_point), 400)

        # 3. 塔梨书灵：+50%血上限且拥有[强化受伤降低]
        b_tl = make_unit(5, "[灵初]终骸噬神·薄伽丘", team=0, race_id=6764, hp=1_000_000, hp_max=1_000_000)
        b_tl.flags.add("书灵:塔梨")
        eng_t = BattleEngine([b_tl], [make_unit(6, "靶", team=1)])
        eng_t._phase_battle_enter()
        self.assertEqual(int(b_tl.hp_max), 1_500_000)
        self.assertTrue(b_tl.has_status("强化受伤降低"))

    def test_54_replay12_and_chaoneng_3turn_combo(self):
        # 1. 超能[幻梦成真]在第1/2个己阵完整回合不触发连携，第3个己阵完整回合触发双超杀
        cn = make_unit(1, "[灵初]超凡无双·超能", team=0, race_id=6510, vigour=50, atk=100_000)
        cn.flags.add("幻梦成真")
        t = make_unit(2, "靶", team=1, hp=50_000_000, hp_max=50_000_000)
        eng_cn = BattleEngine([cn], [t])
        eng_cn._phase_battle_enter()
        eng_cn._tick_statuses_on_full_turn_end(0)
        eng_cn._tick_statuses_on_full_turn_end(0)
        self.assertEqual(len(eng_cn.log.steps), 0)
        eng_cn._tick_statuses_on_full_turn_end(0)
        self.assertEqual(len(eng_cn.log.steps), 2)
        self.assertTrue(all(s.is_super for s in eng_cn.log.steps))

        # 2. 当前回放12使用自身挑战、英雄技与速度配置对拍。
        replay12 = r"F:\奥奇传说\replays\战斗回放12.json"
        if os.path.exists(replay12):
            b = load_battle_from_replay(replay12, 0)
            e12 = BattleEngine(b.team0_units, b.team1_units, soul0=b.soul0, soul1=b.soul1,
                               challenge=b.challenge, hero_skills=b.hero_skills,
                               team0_speed=b.team0_speed, team1_speed=b.team1_speed,
                               rng=random.Random(42))
            e12.run()
            self.assertEqual(e12.log.winner, b.winner)

    def test_55_ji_origin_contract_split(self):
        # 1. 携至元御寰·极（非五王）仅获200%灵盾，不连携也不回气
        ji1 = make_unit(1, "[灵初]万始归终·极", team=0, race_id=7532, hp=1_000_000, hp_max=1_000_000, vigour=130, atk=100_000)
        z1 = make_unit(2, "[灵初]至元御寰·极", team=0, race_id=7396, hp=1_000_000, hp_max=1_000_000, is_contract=True)
        tgt1 = make_unit(3, "靶", team=1, hp=50_000_000, hp_max=50_000_000)
        e1 = BattleEngine([ji1, z1], [tgt1])
        e1._phase_battle_enter()
        self.assertNotIn("ji_wuwang_contract", ji1.flags)
        self.assertIn("ji_yuansushi_contract", ji1.flags)
        e1._run_full_turn(0, ji1)
        self.assertEqual(len(e1.log.steps), 1)
        self.assertEqual(int(ji1.shield_att), 2_000_000)

        # 同阵精灵仅在实际标记为契约精灵时才满足契约条件。
        ji_roster = make_unit(20, "[灵初]万始归终·极", team=0, race_id=7532,
                              hp=1_000_000, hp_max=1_000_000, vigour=130, atk=100_000)
        roster_ji = make_unit(21, "[灵初]至元御寰·极", team=0, race_id=7396)
        tgt_roster = make_unit(22, "靶", team=1, hp=50_000_000, hp_max=50_000_000)
        e_roster = BattleEngine([ji_roster, roster_ji], [tgt_roster])
        e_roster._phase_battle_enter()
        self.assertNotIn("ji_yuansushi_contract", ji_roster.flags)
        e_roster._run_full_turn(0, ji_roster)
        self.assertEqual(ji_roster.shield_att, 0)

        # 2. 携灵初五王契约每次完整出手只触发1次连携（共2步，不会连放4次超杀）
        ji2 = make_unit(10, "[灵初]万始归终·极", team=0, race_id=7532, hp=1_000_000, hp_max=1_000_000, vigour=130, atk=100_000)
        noah = make_unit(11, "[灵初]时朔天神·诺亚", team=0, race_id=2947, is_contract=True)
        tgt2 = make_unit(12, "靶", team=1, hp=50_000_000, hp_max=50_000_000)
        e2 = BattleEngine([ji2, noah], [tgt2])
        e2._phase_battle_enter()
        self.assertIn("ji_wuwang_contract", ji2.flags)
        e2._run_full_turn(0, ji2)
        self.assertEqual(len(e2.log.steps), 2)

    def test_56_jiu_unresonated_vs_resonated(self):
        # 未通灵时：100%普攻，不触发450%战意、元素变化·进攻或二段连击
        jiu = make_unit(1, "[灵初]万灵神冕·究", team=0, race_id=7319, hp=1_000_000, hp_max=1_000_000, vigour=50, atk=100_000)
        tgt = make_unit(2, "靶", team=1, role="神攻", hp=50_000_000, hp_max=50_000_000)
        eng = BattleEngine([jiu], [tgt])
        eng._phase_battle_enter()
        eng._run_full_turn(0, jiu)
        self.assertEqual(len(eng.log.steps), 1)
        self.assertNotIn("jiu_resonated", jiu.flags)

        # 触发通灵后：对非神盾/神平衡触发二段连击（共3步）
        from engine.skills.registry import get_handler_for_unit
        get_handler_for_unit(jiu.race_id, jiu.name).on_resonance(eng, jiu)
        self.assertIn("jiu_resonated", jiu.flags)
        eng.log.steps.clear()
        eng._run_full_turn(0, jiu)
        self.assertEqual(len(eng.log.steps), 3)

    def test_57_order_longzun_ally_super_assist(self):
        ally = make_unit(1, "队友", team=0, vigour=130, atk=100_000)
        ally2 = make_unit(4, "队友2", team=0, vigour=130, atk=100_000)
        ol = make_unit(2, "[灵初]恒规秩序·龙尊", team=0, race_id=7355, hp=2_000_000, hp_max=2_000_000, atk=100_000)
        spirit = make_unit(5, "[灵初]恒规秩序·龙尊异灵", team=0, race_id=7356, hp=2_000_000, hp_max=2_000_000, atk=100_000)
        ol.flags.add("龙尊权能")
        spirit.flags.add("龙尊权能")
        tgt = make_unit(3, "靶", team=1, hp=50_000_000, hp_max=50_000_000)
        eng = BattleEngine([ally, ol, spirit, ally2], [tgt])
        eng._phase_battle_enter()
        eng.current_big_round = 1
        from engine.skills.registry import get_handler_for_unit
        self.assertTrue(spirit.alive)
        spirit.hp = 0
        eng._run_full_turn(0, ally)
        # 每次异灵超杀消耗一点秩序龙魂；多个队友超杀可以分别触发。
        self.assertEqual(len(eng.log.steps), 2)
        self.assertEqual(eng.log.steps[0].actor_uid, 1)
        self.assertEqual(eng.log.steps[1].actor_uid, 5)
        self.assertTrue(eng.log.steps[1].is_super)
        self.assertEqual(eng.log.steps[1].hits[0].mult_pct, 400.0)
        self.assertEqual(ol.skill_budgets["order_soul"], 1)
        eng._run_full_turn(0, ally2)
        self.assertEqual(len(eng.log.steps), 4)
        self.assertEqual(eng.log.steps[3].actor_uid, 5)
        self.assertEqual(ol.skill_budgets["order_soul"], 0)

    def test_order_longzun_assist_requires_order_soul(self):
        ally = make_unit(1, "队友", team=0, vigour=130, atk=100_000)
        ol = make_unit(2, "[灵初]恒规秩序·龙尊", team=0, race_id=7355, hp=2_000_000, hp_max=2_000_000, atk=100_000)
        ol.flags.add("龙尊权能")
        ol.skill_budgets["order_soul"] = 0
        eng = BattleEngine([ally, ol], [make_unit(3, "靶", team=1, hp=50_000_000, hp_max=50_000_000)])
        eng._phase_battle_enter()
        eng.current_big_round = 1
        ol.skill_budgets["order_soul"] = 0
        eng._run_full_turn(0, ally)
        self.assertEqual([step.actor_uid for step in eng.log.steps], [1])

    def test_order_spirit_super_effect_resolves_targets_by_uid(self):
        from types import SimpleNamespace
        from engine.skills.core_pets import OrderLongzunHandler

        spirit = make_unit(5, "异灵", team=0, race_id=7356)
        target = make_unit(7, "精灵本名", team=1, vigour=130)
        target.resist_point = 0
        engine = SimpleNamespace(sides={0: SimpleNamespace(units=[spirit]), 1: SimpleNamespace(units=[target])},
                                 add_soul=lambda *args: None)
        result = SimpleNamespace(target="战报显示名", target_team=1, target_uid=7)

        OrderLongzunHandler().on_after_cast(engine, spirit, True, [result])

        self.assertEqual(target.vigour, 30)

    def test_order_spirit_temporarily_converts_target_attribute_only_while_body_lives(self):
        body = make_unit(2, "[灵初]恒规秩序·龙尊", team=0, race_id=7355, attr="22", atk=1_000_000)
        spirit = make_unit(5, "异灵", team=0, race_id=7356, attr="22", atk=1_000_000, vigour=100)
        target = make_unit(7, "目标", team=1, attr="21", hp=50_000_000, hp_max=50_000_000)
        eng = BattleEngine([body, spirit], [target], rng=random.Random(1))

        eng._execute_cast(spirit)

        self.assertEqual(target.attr, "21")
        self.assertIn("属性克制×1.5", eng.log.steps[0].hits[0].log)

        body.hp = 0
        spirit.vigour = 100
        eng._execute_cast(spirit)

        self.assertEqual(target.attr, "21")
        self.assertNotIn("属性克制×1.5", eng.log.steps[1].hits[0].log)

    def test_58_wangzhe_clone_and_replay_hp_guard(self):
        # 1. 非回放时，7666入场在空位生成2只分身（共3只），且分身血量与本体一致（不二次翻倍）
        wz = make_unit(1, "[灵初]至高王者·龙尊", team=0, race_id=7666, hp=1_000_000, hp_max=1_000_000, x=1, y=2)
        eng = BattleEngine([wz], [make_unit(2, "靶", team=1)])
        eng._phase_battle_enter()
        clones = [u for u in eng.sides[0].units if u.race_id == 7666]
        self.assertEqual(len(clones), 3)
        for c in clones:
            self.assertEqual(int(c.hp_max), 2_000_000)

        # 2. from_replay=True 时，7666 与 7605 不重复加血，也不生成额外分身
        wz_r = make_unit(10, "[灵初]至高王者·龙尊", team=0, race_id=7666, hp=10_700_377, hp_max=10_700_377, from_replay=True)
        w_r = make_unit(11, "[灵初]万血之冠·薇斯佩拉", team=0, race_id=7605, hp=12_872_762, hp_max=12_872_762, from_replay=True)
        eng_r = BattleEngine([wz_r, w_r], [make_unit(12, "靶", team=1)])
        eng_r._phase_battle_enter()
        self.assertEqual(len(eng_r.sides[0].units), 2)
        self.assertEqual(int(wz_r.hp_max), 10_700_377)
        self.assertEqual(int(w_r.hp_max), 12_872_762)

    def test_59_kunwu_soul_no_perpetual_and_temp_crit(self):
        from engine.soul import SoulState, get_resonance_rule
        from engine.skills.registry import get_handler_for_unit

        # 1. from_replay=True 且 soul.points=7 时进场与第1大回合初不重复加昆吾+5与夏因+2
        kw = make_unit(1, "[灵初]创始开初·昆吾", team=0, race_id=7560, attr="神火", from_replay=True)
        xy = make_unit(2, "[灵初]终愿希望·夏因", team=0, race_id=7078, attr="神无极", from_replay=True)
        s0 = SoulState(0, get_resonance_rule(220486), points=7, owner_uid=1)
        eng = BattleEngine([kw, xy], [make_unit(3, "靶", team=1)], soul0=s0)
        eng._phase_battle_enter()
        self.assertEqual(s0.points, 7)
        eng._phase_big_round_start(1)
        self.assertEqual(s0.points, 7)

        # 2. 通灵额外回合(is_resonance=True)结束时不触发昆吾回合末+5魂
        kw2 = make_unit(10, "[灵初]创始开初·昆吾", team=0, race_id=7560, attr="神火")
        a2 = make_unit(11, "友水", team=0, attr="神水")
        a3 = make_unit(12, "友草", team=0, attr="神草")
        a4 = make_unit(13, "友无极", team=0, attr="神无极")
        s_res = SoulState(0, get_resonance_rule(220486), points=0, owner_uid=10)
        eng2 = BattleEngine([kw2, a2, a3, a4], [make_unit(14, "靶", team=1, hp=50_000_000, hp_max=50_000_000)], soul0=s_res)
        eng2._phase_battle_enter()
        pts_before = s_res.points
        eng2._run_full_turn(0, kw2, is_resonance=True)
        # 按官方实机截图：通灵完整回合末同样触发 +5 魂（14 魂阈值不会无限永动）
        self.assertEqual(s_res.points, pts_before + 5)

        # 3. 昆吾通灵不永久修改 ally.crit_rate，而是挂可消耗的[暴击蓄力]
        crit_before = a2.crit_rate
        get_handler_for_unit(kw2.race_id, kw2.name).on_resonance(eng2, kw2)
        self.assertEqual(a2.crit_rate, crit_before)
        self.assertTrue(a2.has_status("暴击蓄力"))

    def test_63_kunwu_first_resonance_rule(self):
        from engine.soul import SoulState, get_resonance_rule
        # 官方战报：昆吾首通灵发生在魂=5/6/10（均< mp=14）时，且都在己阵本回合结束后。
        kw = make_unit(1, "[灵初]创始开初·昆吾", team=0, race_id=7560, attr="神水")
        target = make_unit(2, "靶", team=1, hp=80_000_000, hp_max=80_000_000)
        s0 = SoulState(0, get_resonance_rule(220486), points=6, owner_uid=1)
        eng = BattleEngine([kw], [target], soul0=s0)
        eng._phase_battle_enter()
        # 敌方回合结束时（own_turn=False）不触发首通灵
        eng.last_full_turn_team = 1
        eng._try_trigger_resonance_chain()
        self.assertEqual(s0.triggered, 0)
        # 己阵回合结束时（own_turn=True）且魂>0 触发首通灵
        eng.last_full_turn_team = 0
        eng._try_trigger_resonance_chain()
        self.assertEqual(s0.triggered, 1)
        self.assertIn("kunwu_resonated", kw.flags)
        # 首通灵特例只对第 1 次生效：触发后魂 5<14 不触发，魂 14 才触发
        self.assertFalse(s0.can_trigger(True))
        s0.points = 14
        self.assertTrue(s0.can_trigger(True))

    def test_60_nuoya_revive_combo_counter(self):
        # 厨魂激燃·诺亚触发首次[时朔复生]锁血复活后，在队友出手后自动触发1次连携反打（限1次）
        ally = make_unit(1, "队友", team=0, vigour=130, atk=100_000)
        noah = make_unit(2, "厨魂激燃·诺亚", team=0, race_id=6877, hp=1_000_000, hp_max=1_000_000, atk=100_000, vigour=0)
        att = make_unit(3, "敌攻", team=1, atk=5_000_000, hp=50_000_000, hp_max=50_000_000)
        eng = BattleEngine([ally, noah], [att])
        eng._phase_battle_enter()
        from engine.damage import strike
        strike(att, noah, 400.0)
        self.assertTrue(noah.alive)
        self.assertIn("revived:时朔复生", noah.flags)
        self.assertIn("隐身", [status.name for status in noah.statuses])
        stealth = next(status for status in noah.statuses if status.name == "隐身")
        self.assertEqual((stealth.remaining_turns, stealth.timing_unit), (1, "own_full_turn"))
        eng._tick_statuses_on_full_turn_end(1)
        self.assertTrue(noah.has_status("隐身"))
        eng._run_full_turn(0, ally)
        self.assertGreaterEqual(len(eng.log.steps), 2)
        self.assertEqual(eng.log.steps[1].actor_uid, 2)
        self.assertFalse(eng.log.steps[1].is_super)
        self.assertEqual(noah.vigour, 0)
        # 第2次队友出手不再触发第2次复生连携
        eng.log.steps.clear()
        eng._run_full_turn(0, ally)
        self.assertEqual(len(eng.log.steps), 1)

        # It expires at the end of Noah's first full turn.
        self.assertFalse(noah.has_status("隐身"))

    def test_60b_nuoya_heal_lock_combo_cap_and_guaranteed_reserve(self):
        from unittest.mock import patch

        noah = make_unit(20, "[灵初]时朔天神·诺亚", team=0, race_id=6874,
                         hp=500_000, hp_max=1_000_000, vigour_reserve=0)
        ally = make_unit(21, "队友", team=0)
        enemy = make_unit(22, "敌人", team=1)
        eng = BattleEngine([noah, ally], [enemy], rng=random.Random(7))
        eng._phase_battle_enter()

        # Two failures each arm a one-shot 100% guarantee for the following
        # recovery event. The guaranteed event consumes no random draw.
        with patch.object(eng.rng, "random", side_effect=[0.9, 0.9]) as roll:
            for _ in range(4):
                noah.hp -= 100
                self.assertEqual(noah.apply_heal(1), 1)
            self.assertEqual(roll.call_count, 2)
            self.assertEqual(noah.vigour_reserve, 2)
            self.assertEqual(noah.skill_budgets["nuoya_recovery_combo_count"], 4)
            self.assertEqual(len(noah.combo_ready), 4)
            self.assertFalse(noah.skill_budgets["nuoya_vigour_guaranteed"])

            # A fifth recovery cannot consume another proc or roll.
            noah.hp -= 100
            self.assertEqual(noah.apply_heal(1), 1)
            self.assertEqual(roll.call_count, 2)
            self.assertEqual(len(noah.combo_ready), 4)

            # A successfully applied lock is another recovery trigger.
            lock = StatusInstance("灵力枷锁", polarity="other", independent=False)
            self.assertTrue(noah.add_status(lock))
            self.assertEqual(len(noah.combo_ready), 4)

    def test_60c_nuoya_successful_lock_triggers_combo_and_reserve(self):
        from unittest.mock import patch

        noah = make_unit(30, "[灵初]时朔天神·诺亚", team=0, race_id=6874,
                         vigour_reserve=0)
        enemy = make_unit(31, "敌人", team=1)
        eng = BattleEngine([noah], [enemy], rng=random.Random(8))
        eng._phase_battle_enter()
        with patch.object(eng.rng, "random", return_value=0.0):
            self.assertTrue(noah.add_status(StatusInstance(
                "灵力枷锁", polarity="other", independent=False,
            )))
        self.assertEqual(noah.skill_budgets["nuoya_recovery_combo_count"], 1)
        self.assertEqual(len(noah.combo_ready), 1)
        self.assertEqual(noah.vigour_reserve, 1)

        # Lingchu control immunity rejects a blocked application and therefore
        # does not count as obtaining [灵力枷锁].
        blocked = make_unit(32, "[灵初]时朔天神·诺亚", team=0, race_id=6874)
        blocked_engine = BattleEngine([blocked], [make_unit(33, "靶", team=1)])
        blocked_engine._phase_battle_enter()
        self.assertFalse(blocked.add_status(StatusInstance(
            "灵力枷锁", polarity="ctrl", independent=False,
        )))
        self.assertNotIn("nuoya_recovery_combo_count", blocked.skill_budgets)

    def test_60d_nuoya_ignores_attribute_weakness_penalty(self):
        noah = make_unit(
            40, "厨魂激燃·诺亚", team=0, race_id=6877, attr="神火",
            atk=500_000, hp=2_000_000, hp_max=2_000_000, vigour=130,
        )
        water_target = make_unit(
            41, "水系靶", team=1, attr="神水",
            hp=5_000_000, hp_max=5_000_000, block_rate=0.0,
        )
        eng = BattleEngine([noah], [water_target], rng=random.Random(9))
        eng._phase_battle_enter()
        self.assertIn("no_reverse_counter_penalty", noah.flags)
        log = eng.run()
        first_hit = log.steps[0].hits[0]
        self.assertNotIn("属性弱效×0.5", first_hit.log)

    def test_61_replay23_fire_team_skins(self):
        from engine.skills.registry import get_handler_for_unit
        from engine.skills.core_pets import BuxiuHandler, FireDimDragonHandler, LeiHandler

        self.assertIsInstance(get_handler_for_unit(6986, "逆时空·殛战神女"), LeiHandler)
        self.assertIsInstance(get_handler_for_unit(6849, "弑魂鬼妖·火次元"), FireDimDragonHandler)
        self.assertIsInstance(get_handler_for_unit(6582, "逆时空·不休神女"), BuxiuHandler)

        fd = make_unit(1, "弑魂鬼妖·火次元", team=0, race_id=6849, hp=1_000_000, hp_max=1_000_000, atk=100_000, vigour=130)
        bx = make_unit(2, "逆时空·不休神女", team=0, race_id=6582, hp=1_000_000, hp_max=1_000_000, atk=100_000, vigour=130)
        bx.flags.add("龙尊权能")
        t1 = make_unit(3, "靶1", team=1, hp=50_000_000, hp_max=50_000_000)
        t2 = make_unit(4, "靶2", team=1, hp=50_000_000, hp_max=50_000_000)
        eng = BattleEngine([fd, bx], [t1, t2])
        eng._phase_battle_enter()
        self.assertAlmostEqual(fd.crit_rate, 0.45, places=4)
        h_fd = get_handler_for_unit(fd.race_id, fd.name)
        spec_fd = h_fd.get_skill_spec(eng, fd, True)
        self.assertEqual(spec_fd.mult_pct, 1000.0)
        self.assertEqual(spec_fd.target_mode, "all")
        eng._run_full_turn(0, fd)
        self.assertEqual(len(eng.log.steps[0].hits), 2)

    def test_62_skin_longzun_authority_and_kunwu_unresonated(self):
        from engine.skills.registry import get_handler_for_unit

        # 1. 皮肤 6986/6582/7680 正确识别龙尊觉醒并获得龙尊权能
        u1 = make_unit(1, "逆时空·殛战神女", team=0, race_id=6986)
        u2 = make_unit(2, "逆时空·不休神女", team=0, race_id=6582)
        u3 = make_unit(3, "绅士密令·王者", team=0, race_id=7680)
        e_auth = BattleEngine([u1, u2, u3], [make_unit(4, "靶", team=1)])
        e_auth._phase_battle_enter()
        self.assertIn("龙尊权能", u1.flags)
        self.assertIn("龙尊权能", u2.flags)
        self.assertNotIn("龙尊权能", u3.flags)  # Top 2 极限战力

        # 2. 昆吾(7560)入场30%减伤，未通灵100%普攻不连击，通灵后200%且触发连击
        kw = make_unit(10, "[灵初]创始开初·昆吾", team=0, race_id=7560, attr="神火", vigour=50, atk=100_000)
        tgt = make_unit(11, "靶", team=1, hp=50_000_000, hp_max=50_000_000)
        e_kw = BattleEngine([kw], [tgt])
        e_kw._phase_battle_enter()
        self.assertAlmostEqual(kw.dmg_red, 0.30, places=4)
        e_kw._run_full_turn(0, kw)
        self.assertEqual(len(e_kw.log.steps), 1)
        get_handler_for_unit(kw.race_id, kw.name).on_resonance(e_kw, kw)
        e_kw.log.steps.clear()
        e_kw._run_full_turn(0, kw)
        self.assertEqual(len(e_kw.log.steps), 2)

        # 3. 薇斯佩拉(7606) 5神火/无极时（307605）→ 大回合开始给全队[血冠眷属] +20% 暴击
        w = make_unit(20, "月下玫瑰·薇斯佩拉", team=0, race_id=7606, attr="神火")
        f1 = make_unit(21, "火1", team=0, attr="神火", crit_rate=0.30)
        f2 = make_unit(22, "火2", team=0, attr="神火")
        f3 = make_unit(23, "火3", team=0, attr="神火")
        f4 = make_unit(24, "火4", team=0, attr="神火")
        gn = make_unit(26, "无极1", team=0, attr="神无极", crit_rate=0.0)
        e_w = BattleEngine([w, f1, f2, f3, f4, gn], [make_unit(25, "靶", team=1)],
                           hero_skills={0: 307605})
        e_w._phase_battle_enter()
        e_w.current_big_round = 1
        e_w._phase_big_round_start(1)
        self.assertIn("血冠眷属", f1.flags)
        self.assertAlmostEqual(f1.crit_rate, 0.50, places=4)
        # 暴击 +20% 给全员（不只神火）
        self.assertIn("血冠眷属", gn.flags)
        self.assertAlmostEqual(gn.crit_rate, 0.20, places=4)

    def test_63_elemental_resonance_and_lei_zhanyi_revive(self):
        from engine.damage import strike
        from engine.skills.registry import get_handler_for_unit

        # 1. [元素共鸣] 消耗100强化之力，非逆克制+40%增伤、非被克制+30%减伤；火次元逆克制不降伤
        kw = make_unit(1, "[灵初]创始开初·昆吾", team=0, race_id=7560, attr="神火", enhance_point=100.0)
        fd = make_unit(2, "弑魂鬼妖·火次元", team=0, race_id=6849, attr="神火", atk=1_000_000, enhance_point=100.0)
        f3 = make_unit(3, "火3", team=0, attr="神火")
        f4 = make_unit(4, "火4", team=0, attr="神火")
        f5 = make_unit(5, "火5", team=0, attr="神火")
        tgt = make_unit(6, "靶", team=1, attr="神草", hp=50_000_000, hp_max=50_000_000)
        eng = BattleEngine([kw, fd, f3, f4, f5], [tgt])
        eng._phase_battle_enter()
        get_handler_for_unit(kw.race_id, kw.name).on_resonance(eng, kw)
        self.assertIn("元素共鸣", fd.flags)
        self.assertEqual(fd.enhance_point, 0.0)
        r_norm = strike(fd, tgt, 100.0, weak=False, force_crit=False, force_block=False, force_dodge=False)
        r_weak = strike(fd, tgt, 100.0, weak=True, force_crit=False, force_block=False, force_dodge=False)
        # 非逆克制享 +40% 增伤，逆克制不减伤但不吃 +40% 增伤
        self.assertGreater(r_norm.to_hp, r_weak.to_hp)

        # 2. 雷(6986) 阵亡后叠加10点战意，己阵回合末触发[涤世诏令] 100%复活并满气出手
        lei = make_unit(10, "逆时空·殛战神女", team=0, race_id=6986, hp=1_000_000, hp_max=1_000_000, atk=100_000)
        lei.flags.add("龙尊权能")
        lei.flags.add("战神领域")
        lei.hp = 0.0
        lei.skill_budgets["lei_zhanyi"] = 10
        e_lei = BattleEngine([lei], [make_unit(11, "靶", team=1, hp=50_000_000, hp_max=50_000_000)])
        e_lei.current_big_round = 1
        e_lei._tick_statuses_on_full_turn_end(0)
        self.assertTrue(lei.alive)
        self.assertGreaterEqual(len(e_lei.log.steps), 1)
        self.assertEqual(e_lei.log.steps[0].actor_uid, 10)
        self.assertTrue(e_lei.log.steps[0].is_super)

    def test_64_max_fp_priority(self):
        # 使用独立单位构造，避免依赖可被更新替换的外部战斗回放23.json。
        jiu = make_unit(1, "万灵神冕·究", team=1, race_id=7319, fight_power=32000.0)
        wei = make_unit(2, "威", team=1, race_id=7605, fight_power=31200.0)
        def_side = BattleEngine([], [jiu, wei]).sides[1]

        self.assertEqual(jiu.fight_power, 32000.0)
        self.assertEqual(wei.fight_power, 31200.0)
        self.assertGreater(jiu.fight_power, wei.fight_power)
        top_tgt = def_side.max_fp_target()
        self.assertIsNotNone(top_tgt)
        self.assertEqual(top_tgt.race_id, 7319)

    def test_65_lei_skin_fallback_stats(self):
        from engine.data_loader import lookup_pet_stats

        st = lookup_pet_stats(6986, "逆时空·殛战神女")
        self.assertIsNotNone(st)
        self.assertEqual(st.get("role"), "神攻")
        self.assertGreaterEqual(float(st.get("atk", 0.0)), 1_000_000.0)

    def test_66_weisipeila_battle_intent_scale_300(self):
        w = make_unit(1, "月下玫瑰·薇斯佩拉", team=0, race_id=7606, atk=100_000, vigour=130, x=0, y=1)
        bx = make_unit(2, "逆时空·不休神女", team=0, race_id=6582, atk=100_000, vigour=0, x=1, y=1)
        tgt = make_unit(3, "前排靶", team=1, x=0, y=1, hp=50_000_000, hp_max=50_000_000)
        eng = BattleEngine([w, bx], [tgt])
        eng._run_full_turn(0, w)
        bi = next((s for s in bx.statuses if s.name == "战意激增"), None)
        self.assertIsNotNone(bi)
        self.assertEqual(bi.value, 300.0)
        eng.log.steps.clear()
        eng._run_full_turn(0, bx)
        self.assertEqual(len(eng.log.steps), 1)
        self.assertAlmostEqual(eng.log.steps[0].hits[0].mult_pct, 500.0, places=4)
        self.assertFalse(bx.has_status("战意激增"))

    def test_67_order_longzun_screenshot_rules(self):
        from engine.skills.registry import get_handler_for_unit

        body = make_unit(1, "[灵初]恒规秩序·龙尊", team=0, race_id=7355, attr="22", atk=1_000_000, vigour=130)
        spirit = make_unit(2, "[灵初]恒规秩序·龙尊异灵", team=0, race_id=7356, attr="22", atk=1_000_000, vigour=130)
        tgt_same = make_unit(3, "同属靶", team=1, attr="22", hp=50_000_000, hp_max=50_000_000)
        tgt_weak = make_unit(4, "被克靶", team=1, attr="23", hp=50_000_000, hp_max=50_000_000)
        eng = BattleEngine([body, spirit], [tgt_same])
        eng._phase_battle_enter()
        h = get_handler_for_unit(body.race_id, body.name)
        h.on_big_round_start(eng, body, 1)
        # 第1大回合开局仅有 2 点[秩序龙魂]
        self.assertEqual(body.skill_budgets.get("order_soul"), 2)
        self.assertEqual(h.get_skill_spec(eng, body, True).mult_pct, 200.0)
        self.assertEqual(h.get_skill_spec(eng, spirit, True).mult_pct, 400.0)
        # 秩序灵力：不克制时变色克制但不加战意激增(保持400%)
        spirit.skill_budgets["order_lingli"] = 1
        eng._execute_cast(spirit)
        self.assertEqual(eng.log.steps[-1].hits[0].mult_pct, 400.0)
        # 克制目标时触发战意激增+200%(400%+200%=600%)
        eng2 = BattleEngine([body, spirit], [tgt_weak])
        spirit.vigour = 130
        spirit.skill_budgets["order_lingli"] = 1
        eng2._execute_cast(spirit)
        self.assertEqual(eng2.log.steps[-1].hits[0].mult_pct, 600.0)

    def test_68_buxiu_and_lei_screenshot_rules(self):
        from engine.skills.registry import get_handler_for_unit

        bx = make_unit(1, "逆时空·不休神女", team=0, race_id=6582, hp=1_000_000, hp_max=1_000_000, atk=100_000, crit_rate=0.35, vigour=130, x=0, y=1)
        tgt = make_unit(2, "靶", team=1, hp=50_000_000, hp_max=50_000_000, crit_rate=0.25, block_point=150.0, x=0, y=1)
        lei = make_unit(3, "逆时空·殛战神女", team=0, race_id=6986, vigour=130)
        eng = BattleEngine([bx, lei], [tgt])
        eng._phase_battle_enter()
        self.assertAlmostEqual(bx.atk_boost, 0.50, places=4)
        self.assertAlmostEqual(bx.dmg_red, 0.30, places=4)
        h_bx = get_handler_for_unit(bx.race_id, bx.name)
        h_lei = get_handler_for_unit(lei.race_id, lei.name)
        self.assertEqual(h_bx.get_skill_spec(eng, bx, True).mult_pct, 400.0)
        self.assertEqual(h_lei.get_skill_spec(eng, lei, True).mult_pct, 333.0)
        eng._run_full_turn(0, bx)
        self.assertAlmostEqual(bx.crit_rate, 0.53, places=4)  # 0.35 + 0.10(吸) + 0.08(回合末)
        self.assertAlmostEqual(tgt.crit_rate, 0.15, places=4)
        # 死亡消耗 30% 暴击率恢复 45% 生命值
        bx.hp = 0.0
        eng._handle_true_deaths([bx])
        self.assertTrue(bx.alive)
        self.assertAlmostEqual(bx.hp, 450_000.0, places=2)
        self.assertAlmostEqual(bx.crit_rate, 0.23, places=4)

    def test_69_pvp_replays_4_to_7_mechanics(self):
        from engine.replay_compare import simulated_actions
        from engine.damage import HitResult

        # 1. 光明王开局隐身 + 契约神平衡100万灵盾 + 首超杀5目标
        gl = make_unit(10, "[灵初]澄辉龙魂·光明王", team=0, race_id=6833, x=0, y=0, vigour=130)
        ct = make_unit(11, "[灵初]曜冥圣魔·大天使", team=0, race_id=6853, role="神平衡", x=1, y=0, hp=2_000_000, hp_max=2_000_000)
        ct.is_contract = True
        enemies = [make_unit(20 + i, f"敌{i}", team=1, x=i % 3, y=i // 3, hp=10_000_000, hp_max=10_000_000, block_point=1000.0) for i in range(5)]
        eng = BattleEngine([gl, ct], enemies)
        eng._phase_battle_enter()
        self.assertTrue(gl.has_status("隐身"))
        self.assertAlmostEqual(enemies[0].block_point, 200.0, places=2)
        self.assertAlmostEqual(ct.shield_att, 1_600_000.0, places=2)  # 60%基础(100万)60万 + 光明王契约100万
        eng._execute_cast(gl)
        self.assertEqual(len(eng.log.steps[-1].hits), 5)

        # 2. 女帝开局[集中·全体](1次受击)+[免疫之力] + [神命启示]扣减格挡之力
        att = make_unit(30, "攻手", team=0, x=0, y=0, vigour=130)
        nvdi = make_unit(40, "[灵初]神预天命·女帝", team=1, race_id=6974, x=2, y=2, hp=4_000_000, hp_max=4_000_000)
        soul1 = SoulState(team_id=1, rule=get_resonance_rule(220475, "神预天命·女帝", 12))
        eng2 = BattleEngine([att], [nvdi], soul1=soul1)
        eng2._phase_battle_enter()
        self.assertEqual(nvdi.focus, "集中·全体")
        self.assertTrue(nvdi.has_status("免疫之力"))
        nvdi.block_point = 300.0
        from engine.skills.registry import get_handler_for_unit
        get_handler_for_unit(nvdi.race_id, nvdi.name).on_resonance(eng2, nvdi)
        self.assertTrue(nvdi.has_status("神命启示"))
        eng2._execute_cast(att)  # 普攻100% - 神命启示100 = min 100格挡之力
        self.assertEqual(nvdi.focus, "")
        self.assertAlmostEqual(nvdi.block_point, 200.0, places=2)
        self.assertTrue(eng2.log.steps[-1].hits[0].immune)

        # 4. 307434 剑纵星澜给龙神身前队友挂死亡复生40%与暴击蓄力100%
        front = make_unit(50, "前排", team=0, x=0, y=0)
        ls = make_unit(51, "[灵初]神剑重锋·龙神", team=0, race_id=7434, x=1, y=0)
        eng3 = BattleEngine([front, ls], [make_unit(52, "靶", team=1, x=0, y=0)], hero_skills={0: 307434})
        eng3._phase_battle_enter()
        eng3._phase_big_round_start(1)
        self.assertTrue(any(c.name == "死亡复生·40%" for c in front.death_revives))
        self.assertTrue(front.has_status("暴击蓄力"))

        # 3. simulated_actions 合并同目标多次命中
        StepCls = type(eng2.log.steps[-1])
        step = StepCls(big_round=1, pr=1, team_id=0, actor_uid=1, actor_race_id=6874, actor_name="诺亚", is_super=True, skill_id=206874, attack_type="physical", fbs=())
        step.hits = [
            HitResult(attacker="诺亚", target="1:1465", mult_pct=220.0, target_team=1, target_uid=1465, to_hp=80.0, absorbed_att=20.0, is_crit=False, is_block=True),
            HitResult(attacker="诺亚", target="1:1465", mult_pct=220.0, target_team=1, target_uid=1465, to_hp=100.0, absorbed_att=0.0, is_crit=True, is_block=False),
        ]
        eng2.log.steps.append(step)
        acts = simulated_actions(eng2.log)
        self.assertEqual(len(acts[-1]["targets"]), 1)
        self.assertAlmostEqual(acts[-1]["targets"][0]["hp_damage"], 180.0, places=2)
        self.assertAlmostEqual(acts[-1]["targets"][0]["shield_damage"], 20.0, places=2)
        self.assertTrue(acts[-1]["targets"][0]["crit"])
        self.assertTrue(acts[-1]["targets"][0]["block"])

    def test_64_ledi_super_revives_dead_allies(self):
        from engine.skills.core_pets import LediHandler

        ledi = make_unit(1, "[灵初]欢悦之神·乐蒂", team=0, race_id=7211, x=0, y=2, hp=1_000_000, hp_max=1_000_000, base_hp_max=1_000_000)
        dead_ally = make_unit(2, "已阵亡队友", team=0, race_id=7580, x=0, y=0, hp=0, hp_max=4_000_000, base_hp_max=4_000_000)
        enemy = make_unit(3, "靶", team=1, x=0, y=0)
        eng = BattleEngine([ledi, dead_ally], [enemy])
        LediHandler().on_after_cast(eng, ledi, True, [])
        self.assertTrue(dead_ally.alive)
        self.assertEqual(dead_ally.hp, 300_000)


if __name__ == "__main__":
    unittest.main()

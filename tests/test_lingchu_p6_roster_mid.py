"""灵初 P6 批次 19 只精灵专属 SkillHandler 的单元测试。"""

import types
import unittest

from engine.models import Unit, check_attr_relation
from engine.runner import BattleEngine
from engine.skills.registry import REGISTRY, get_handler_for_unit

ROSTER = {
    6989: ("不移之月·影月", "YingyueAutoHandler"),
    6996: ("继承嫡光·以世", "YishiAutoHandler"),
    7004: ("铠甲勇士·炎龙侠", "YanlongAutoHandler"),
    7012: ("神昼光冕·拉斐尔", "RafaelAutoHandler"),
    7061: ("绮梦沉沦·盖西瑞", "GaisiruiAutoHandler"),
    7090: ("破晓魔王·莉莉丝", "LilithAutoHandler"),
    7096: ("万象虚允·奈非利塔", "NefelitaAutoHandler"),
    7111: ("芙蓉国色·大乔", "DaqiaoAutoHandler"),
    7131: ("赤妖劫火·御神", "YushenAutoHandler"),
    7150: ("残像美神·玻丽娅", "BoliyaAutoHandler"),
    7155: ("彷徨之风·泽非尔", "ZefeierAutoHandler"),
    7156: ("甜心焦点·茜茜", "XixiSweetAutoHandler"),
    7217: ("森域灵汐·卡雅", "KayaAutoHandler"),
    7225: ("渊夜无终·超神", "ChaoshenAutoHandler"),
    7253: ("幻彩画境·缪斯", "MuseAutoHandler"),
    166621: ("破竹武圣·熊猫", "PandaAutoHandler"),
    166686: ("紫宸华绶·菲娜娜", "FeinanaAutoHandler"),
    166909: ("夜影狼主·修尔", "XiuerAutoHandler"),
    167056: ("眠月王者·诺雅", "NuoyaAutoHandler"),
}


def make_unit(uid, race_id, name, team=0, *, x=None, y=0, attr="神火", role="神平衡",
              hp=1_000_000, hp_max=1_000_000, base_hp_max=1_000_000, **kw):
    return Unit(
        uid=uid,
        race_id=race_id,
        name=name,
        team_id=team,
        x=(uid % 3) if x is None else x,
        y=y,
        attr=attr,
        role=role,
        hp=hp,
        hp_max=hp_max,
        base_hp_max=base_hp_max,
        **kw,
    )


def spy_soul(engine):
    rec = []
    engine.add_soul = lambda tid, delta, reason="": rec.append((tid, delta))
    return rec


def hit(target, died=False, countered=False, dodged=False, to_hp=1000):
    return types.SimpleNamespace(
        target_team=target.team_id,
        target_uid=target.uid,
        died=died,
        countered=countered,
        dodged=dodged,
        to_hp=to_hp,
    )


class RosterRegistrationTests(unittest.TestCase):
    def test_all_19_registered_with_expected_class(self):
        for rid, (_cname, cls_name) in ROSTER.items():
            self.assertIn(rid, REGISTRY)
            self.assertEqual(type(REGISTRY[rid]).__name__, cls_name)

    def test_routing_by_race_id_returns_registered_handler(self):
        for rid in ROSTER:
            self.assertIs(get_handler_for_unit(rid), REGISTRY[rid])

    def test_skill_specs_match_official_shape(self):
        self.assertEqual((REGISTRY[6989].super_spec.mult_pct, REGISTRY[6989].super_spec.target_mode,
                          REGISTRY[6989].super_spec.total_share), (600.0, "row", True))
        self.assertEqual((REGISTRY[7156].super_spec.mult_pct, REGISTRY[7156].super_spec.target_mode), (150.0, "col"))
        self.assertEqual((REGISTRY[166686].super_spec.mult_pct, REGISTRY[166686].super_spec.total_share), (900.0, True))
        self.assertEqual(REGISTRY[167056].super_spec.mult_pct, 400.0)
        self.assertEqual(REGISTRY[166621].super_spec.mult_pct, 300.0)


class YingyueTests(unittest.TestCase):
    def test_super_drops_base_and_per_immunity_soul(self):
        yue = make_unit(1, 6989, "不移之月·影月", role="神速", immunity=1)
        ally = make_unit(2, 8002, "ally", immunity=1)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([yue, ally], [enemy])
        rec = spy_soul(engine)
        REGISTRY[6989].on_after_cast(engine, yue, True, [])
        # 固定 2 魂 + 两位带[免疫]的己方精灵各 1 魂
        self.assertEqual(sum(d for t, d in rec if t == 1), -(2 + 2))

    def test_before_cast_immunity_needs_zhanshen_last_round_once_per_big_round(self):
        yue = make_unit(1, 6989, "不移之月·影月", role="神速")
        ally = make_unit(2, 8002, "灵初战神", role="神攻")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([yue, ally], [enemy])
        h = REGISTRY[6989]
        h.on_team_cast_completed(engine, yue, ally, True)
        h.on_full_turn_end(engine, yue, 0)
        h.on_before_cast(engine, yue, True, [])
        self.assertEqual(yue.immunity, 1)
        engine.current_big_round = 0
        h.on_before_cast(engine, yue, True, [])
        self.assertEqual(yue.immunity, 1)  # 同一大回合不叠加

    def test_big_round_marks_highest_hp_row_ally(self):
        yue = make_unit(1, 6989, "不移之月·影月", role="神速", y=1, hp_max=500_000, base_hp_max=500_000)
        tank = make_unit(2, 8002, "tank", y=1, hp_max=2_000_000, base_hp_max=2_000_000)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([yue, tank], [enemy])
        REGISTRY[6989].on_big_round_start(engine, yue, 1)
        self.assertTrue(tank.has_status("影月幽华"))
        self.assertFalse(yue.has_status("影月幽华"))


class YishiTests(unittest.TestCase):
    def test_super_mult_upgraded_with_immunity(self):
        ys = make_unit(1, 6996, "继承嫡光·以世", role="神平衡", immunity=1)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([ys], [enemy])
        spec = REGISTRY[6996].get_skill_spec(engine, ys, True)
        self.assertEqual(spec.mult_pct, 600.0)

    def test_super_grants_immunity_capped_at_three(self):
        ys = make_unit(1, 6996, "继承嫡光·以世", role="神平衡", hp=1_000_000)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([ys], [enemy])
        spy_soul(engine)
        for _ in range(4):
            REGISTRY[6996].on_after_cast(engine, ys, True, [])
        self.assertEqual(ys.immunity, 3)
        self.assertEqual(ys.skill_budgets.get("bwiki_super_cnt"), 3)


class YanlongTests(unittest.TestCase):
    def test_enter_full_boost_scales_with_block_rate(self):
        yl = make_unit(1, 7004, "铠甲勇士·炎龙侠", role="神平衡", block_rate=0.5)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([yl], [enemy])
        REGISTRY[7004].on_battle_enter(engine, yl)
        self.assertEqual(yl.full_boost, 144.0)
        self.assertEqual(yl.dmg_red, 0.0)

    def test_first_big_round_column_option(self):
        col1 = make_unit(1, 7004, "铠甲勇士·炎龙侠", x=0, role="神平衡")
        col3 = make_unit(2, 7005, "铠甲勇士·炎龙侠", x=2, role="神平衡")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([col1, col3], [enemy])
        h = REGISTRY[7004]
        h.on_big_round_start(engine, col1, 1)
        self.assertEqual(col1.block_point, 600.0)
        self.assertAlmostEqual(col1.get_total_dmg_red(), 0.30)
        h.on_big_round_start(engine, col3, 1)
        self.assertEqual(col3.skill_budgets.get("yanlong_super_bonus"), 300.0)
        spec = h.get_skill_spec(engine, col3, True)
        self.assertEqual(spec.mult_pct, 700.0)


class RafaelTests(unittest.TestCase):
    def test_first_super_grants_top2_block_and_capped_shield(self):
        raf = make_unit(1, 7012, "神昼光冕·拉斐尔", role="神速")
        a = make_unit(2, 8002, "big", hp_max=5_000_000, base_hp_max=5_000_000)
        b = make_unit(3, 8003, "mid", hp_max=3_000_000, base_hp_max=3_000_000)
        c = make_unit(4, 8004, "low", hp_max=1_000_000, base_hp_max=1_000_000)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([raf, a, b, c], [enemy])
        spy_soul(engine)
        REGISTRY[7012].on_after_cast(engine, raf, True, [])
        self.assertEqual(a.block_point, 400.0)
        self.assertEqual(b.block_point, 400.0)
        self.assertEqual(c.block_point, 0.0)
        self.assertEqual(a.shield_att, 2_000_000.0)

    def test_second_super_grants_four_soul(self):
        raf = make_unit(1, 7012, "神昼光冕·拉斐尔", role="神速")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([raf], [enemy])
        rec = spy_soul(engine)
        h = REGISTRY[7012]
        h.on_after_cast(engine, raf, True, [])
        h.on_after_cast(engine, raf, True, [])
        self.assertIn((0, 4), rec)

    def test_being_hit_heals_lowest_ally_twice(self):
        raf = make_unit(1, 7012, "神昼光冕·拉斐尔", role="神速")
        hurt = make_unit(2, 8002, "hurt", hp=100, base_hp_max=1_000_000, hp_max=5_000_000)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([raf, hurt], [enemy])
        h = REGISTRY[7012]
        h.on_being_hit(engine, raf, enemy, hit(enemy), False)
        self.assertEqual(hurt.hp, 100 + 1_000_000)
        h.on_being_hit(engine, raf, enemy, hit(enemy), False)
        h.on_being_hit(engine, raf, enemy, hit(enemy), False)
        self.assertEqual(raf.skill_budgets.get("rafael_heal_uses"), 2)


class GaisiruiTests(unittest.TestCase):
    def test_super_shield_focus_and_mark_capped_at_three(self):
        g = make_unit(1, 7061, "绮梦沉沦·盖西瑞", role="神盾")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([g], [enemy])
        h = REGISTRY[7061]
        for _ in range(4):
            h.on_after_cast(engine, g, True, [])
        self.assertEqual(g.shield_att, 7_500_000.0)
        self.assertEqual(g.focus, "集中·纵向")
        self.assertTrue(g.has_status("沉梦初醒"))
        self.assertEqual(g.skill_budgets.get("gaisirui_super_cnt"), 3)

    def test_shielded_being_hit_gains_soul(self):
        g = make_unit(1, 7061, "绮梦沉沦·盖西瑞", role="神盾")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([g], [enemy])
        rec = spy_soul(engine)
        g.shield_att = 1000.0
        REGISTRY[7061].on_being_hit(engine, g, enemy, hit(enemy), False)
        self.assertIn((0, 1), rec)

    def test_round1_increases_hp(self):
        g = make_unit(1, 7061, "绮梦沉沦·盖西瑞", role="神盾")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([g], [enemy])
        REGISTRY[7061].on_big_round_start(engine, g, 1)
        self.assertEqual(g.hp_max, 1_400_000)


class NefelitaTests(unittest.TestCase):
    def test_normal_prefers_countered_attribute(self):
        nef = make_unit(1, 7096, "万象虚允·奈非利塔", role="神平衡", attr="神火")
        weak = make_unit(9, 9000, "weak", team=1, attr="神草")
        neutral = make_unit(10, 9001, "neutral", team=1, attr="神水")
        engine = BattleEngine([nef], [weak, neutral])
        target = REGISTRY[7096].select_targets(engine, nef, False, REGISTRY[7096].normal_spec, engine.sides[1])
        expected = weak if check_attr_relation("神火", "神草")[0] else neutral
        self.assertEqual([t.uid for t in target], [expected.uid])

    def test_super_applies_fifty_percent_shield_and_life_supply(self):
        nef = make_unit(1, 7096, "万象虚允·奈非利塔", role="神平衡")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([nef], [enemy])
        REGISTRY[7096].on_after_cast(engine, nef, True, [])
        self.assertEqual(nef.shield_att, 500_000.0)
        supplies = [s for s in nef.statuses if s.name == "生命补给"]
        self.assertTrue(supplies)
        self.assertEqual(supplies[0].value, 4_000_000.0)

    def test_early_rounds_grant_crit_charge_and_raise_shield_floor(self):
        nef = make_unit(1, 7096, "万象虚允·奈非利塔", role="神平衡")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([nef], [enemy])
        REGISTRY[7096].on_big_round_start(engine, nef, 2)
        self.assertTrue(nef.has_status("暴击蓄力"))
        self.assertEqual(nef.shield_att, 2_000_000.0)


class DaqiaoTests(unittest.TestCase):
    def test_counter_attack_drops_one_soul(self):
        dq = make_unit(1, 7111, "芙蓉国色·大乔", role="神速")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([dq], [enemy])
        rec = spy_soul(engine)
        REGISTRY[7111].on_after_hit(engine, dq, enemy, hit(enemy, countered=True), False)
        self.assertIn((1, -1), rec)

    def test_super_triggers_double_hit(self):
        self.assertTrue(REGISTRY[7111].super_double_hit)


class YushenTests(unittest.TestCase):
    def test_enter_full_boost_scales_with_crit_rate(self):
        ys = make_unit(1, 7131, "赤妖劫火·御神", role="神平衡", crit_rate=0.25)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([ys], [enemy])
        REGISTRY[7131].on_battle_enter(engine, ys)
        self.assertEqual(ys.full_boost, float(round(0.25 * 388)))

    def test_super_applies_soul_lock_when_resist_insufficient(self):
        ys = make_unit(1, 7131, "赤妖劫火·御神", role="神平衡")
        enemy = make_unit(9, 9000, "enemy", team=1, resist_point=0)
        engine = BattleEngine([ys], [enemy])
        REGISTRY[7131].on_before_cast(engine, ys, True, [enemy])
        self.assertTrue(enemy.has_status("灵力枷锁"))


class BoliyaTests(unittest.TestCase):
    def test_targets_min_fight_power(self):
        bl = make_unit(1, 7150, "残像美神·玻丽娅", role="神速")
        strong = make_unit(9, 9000, "strong", team=1, fight_power=30000)
        weak = make_unit(10, 9001, "weak", team=1, fight_power=20000)
        engine = BattleEngine([bl], [strong, weak])
        t = REGISTRY[7150].select_targets(engine, bl, True, REGISTRY[7150].super_spec, engine.sides[1])
        self.assertEqual([u.uid for u in t], [weak.uid])

    def test_drop_soul_once_per_big_round(self):
        bl = make_unit(1, 7150, "残像美神·玻丽娅", role="神速")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([bl], [enemy])
        rec = spy_soul(engine)
        h = REGISTRY[7150]
        h.on_after_cast(engine, bl, True, [])
        h.on_after_cast(engine, bl, True, [])
        self.assertEqual(sum(1 for t, d in rec if d == -2), 1)

    def test_three_supers_apply_confuse(self):
        bl = make_unit(1, 7150, "残像美神·玻丽娅", role="神速")
        enemy = make_unit(9, 9000, "enemy", team=1, resist_point=0)
        engine = BattleEngine([bl], [enemy])
        spy_soul(engine)
        h = REGISTRY[7150]
        for _ in range(3):
            h.on_after_cast(engine, bl, True, [])
        self.assertTrue(enemy.has_status("灵力迷惑"))


class ZefeierTests(unittest.TestCase):
    def test_super_grants_shield_when_above_half_hp(self):
        z = make_unit(1, 7155, "彷徨之风·泽非尔", role="神平衡", hp=1_000_000)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([z], [enemy])
        REGISTRY[7155].on_after_cast(engine, z, True, [])
        self.assertEqual(z.shield_att, 1_500_000.0)
        self.assertAlmostEqual(sum(s.value for s in z.statuses if s.name == "受伤降低"), 0.20)

    def test_super_no_shield_below_half_hp(self):
        z = make_unit(1, 7155, "彷徨之风·泽非尔", role="神平衡", hp=400_000)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([z], [enemy])
        REGISTRY[7155].on_after_cast(engine, z, True, [])
        self.assertEqual(z.shield_att, 0.0)

    def test_round_start_wind_gathering_requires_four_attrs(self):
        z = make_unit(1, 7155, "彷徨之风·泽非尔", role="神平衡", y=0, attr="神草")
        a = make_unit(2, 8002, "灵初风神", attr="神火", y=0)
        e1 = make_unit(9, 9000, "e1", team=1, attr="神水", y=0)
        e2 = make_unit(10, 9001, "e2", team=1, attr="神暗", y=0)
        engine = BattleEngine([z, a], [e1, e2])
        REGISTRY[7155].on_big_round_start(engine, z, 1)
        self.assertTrue(z.has_status("神风聚灵"))


class XixiTests(unittest.TestCase):
    def test_super_adds_destroy_damage_and_has_atk_boost(self):
        xx = make_unit(1, 7156, "甜心焦点·茜茜", role="神速", atk=100_000, patk=100_000)
        target = make_unit(9, 9000, "enemy", team=1, hp=5_000_000, hp_max=5_000_000)
        engine = BattleEngine([xx], [target])
        before = target.hp
        REGISTRY[7156].on_after_cast(engine, xx, True, [hit(target)])
        self.assertLess(target.hp, before)
        self.assertEqual(REGISTRY[7156].atk_boost, 0.4)


class KayaTests(unittest.TestCase):
    def test_super_seeds_front_speed_ally_and_absorbs_soul(self):
        k = make_unit(1, 7217, "森域灵汐·卡雅", role="神速", y=0, x=1)
        front = make_unit(2, 8002, "front", role="神速", y=0, x=0)
        back = make_unit(3, 8003, "back", role="神速", y=0, x=2)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([k, front, back], [enemy])
        rec = spy_soul(engine)
        h = REGISTRY[7217]
        h.on_before_cast(engine, k, True, [])
        self.assertTrue(front.has_status("圣庭之种"))
        h.on_after_cast(engine, k, True, [])
        self.assertIn((1, -2), rec)


class ChaoshenTests(unittest.TestCase):
    def test_super_grants_dodge_and_life_supply_capped(self):
        ch = make_unit(1, 7225, "渊夜无终·超神", role="神速", x=1, y=0)
        front = make_unit(2, 8002, "front", role="神速", x=0, y=0)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([ch, front], [enemy])
        h = REGISTRY[7225]
        for _ in range(4):
            h.on_after_cast(engine, ch, True, [])
        self.assertTrue(ch.has_status("群星闪避"))
        self.assertTrue(front.has_status("生命补给"))
        self.assertEqual(ch.skill_budgets.get("chaoshen_super_cnt"), 3)


class MuseTests(unittest.TestCase):
    def test_super_applies_damage_cut_when_six_attrs(self):
        m = make_unit(1, 7253, "幻彩画境·缪斯", role="神速")
        allies = [
            make_unit(10 + i, 8000 + i, f"a{i}", attr=attr)
            for i, attr in enumerate(["神火", "神水", "神草", "神光", "神暗", "神灵"])
        ]
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([m] + allies, [enemy])
        REGISTRY[7253].on_after_cast(engine, m, True, [])
        self.assertTrue(enemy.has_status("伤害降低"))
        self.assertAlmostEqual(enemy.get_total_atk_cut(), 0.60)

    def test_counter_hit_drops_three_soul_capped(self):
        m = make_unit(1, 7253, "幻彩画境·缪斯", role="神速")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([m], [enemy])
        rec = spy_soul(engine)
        h = REGISTRY[7253]
        for _ in range(4):
            h.on_being_hit(engine, m, enemy, hit(enemy, countered=True), False)
        self.assertEqual(sum(1 for t, d in rec if d == -3), 3)


class PandaTests(unittest.TestCase):
    def test_enter_grants_sixty_percent_shield(self):
        p = make_unit(1, 166621, "破竹武圣·熊猫", role="神平衡")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([p], [enemy])
        REGISTRY[166621].on_battle_enter(engine, p)
        self.assertEqual(p.shield_att, 600_000.0)
        self.assertIn("免疫控制", p.flags)

    def test_big_round_refills_vigour_from_second(self):
        p = make_unit(1, 166621, "破竹武圣·熊猫", role="神平衡", vigour=10, vigour_max=100)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([p], [enemy])
        REGISTRY[166621].on_big_round_start(engine, p, 2)
        self.assertEqual(p.vigour, 100)

    def test_full_turn_end_shield_and_flat_boost_when_full_hp(self):
        p = make_unit(1, 166621, "破竹武圣·熊猫", role="神平衡", hp=1_000_000, hp_max=1_000_000)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([p], [enemy])
        REGISTRY[166621].on_full_turn_end(engine, p, 0)
        self.assertEqual(p.shield_att, 250_000.0)
        self.assertEqual(p.flat_boost, 1250.0)


class FeinanaTests(unittest.TestCase):
    def test_super_targets_frontmost_of_each_row(self):
        fn = make_unit(1, 166686, "紫宸华绶·菲娜娜", role="神攻")
        e1 = make_unit(9, 9000, "e1", team=1, y=0, x=0)
        e2 = make_unit(10, 9001, "e2", team=1, y=0, x=2)
        e3 = make_unit(11, 9002, "e3", team=1, y=1, x=1)
        engine = BattleEngine([fn], [e1, e2, e3])
        t = REGISTRY[166686].select_targets(engine, fn, True, REGISTRY[166686].super_spec, engine.sides[1])
        self.assertEqual({u.uid for u in t}, {e1.uid, e3.uid})

    def test_before_cast_full_boost_and_decay_on_shieldless(self):
        fn = make_unit(1, 166686, "紫宸华绶·菲娜娜", role="神攻", crit_rate=0.0)
        shieldless = make_unit(9, 9000, "e", team=1, role="神平衡", shield_att=0.0)
        engine = BattleEngine([fn], [shieldless])
        REGISTRY[166686].on_before_cast(engine, fn, True, [shieldless])
        self.assertEqual(fn.full_boost, 4000.0)
        self.assertTrue(shieldless.has_status("疗愈衰减"))
        self.assertAlmostEqual(fn.crit_rate, 0.10)
        REGISTRY[166686].on_after_cast(engine, fn, True, [])
        self.assertEqual(fn.full_boost, 0.0)


class XiuerTests(unittest.TestCase):
    def test_super_drops_vigour_and_schedules_dodge_spirit(self):
        x = make_unit(1, 166909, "夜影狼主·修尔", role="神速")
        enemy = make_unit(9, 9000, "enemy", team=1, vigour=100, resist_point=0)
        engine = BattleEngine([x], [enemy])
        h = REGISTRY[166909]
        h.on_after_cast(engine, x, True, [hit(enemy)])
        self.assertEqual(enemy.vigour, 0)
        for _ in range(3):
            h.on_full_turn_end(engine, x, 0)
        self.assertEqual(engine.sides[0].dodge_spirit, 200.0)

    def test_enter_grants_strategic_dodge_and_one_time_spirit(self):
        x = make_unit(1, 166909, "夜影狼主·修尔", role="神速")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([x], [enemy])
        h = REGISTRY[166909]
        h.on_battle_enter(engine, x)
        self.assertTrue(x.has_status("战略闪避"))
        h.on_being_hit(engine, x, enemy, hit(enemy), False)
        self.assertEqual(engine.sides[0].dodge_spirit, 800.0)
        h.on_being_hit(engine, x, enemy, hit(enemy), False)
        self.assertEqual(engine.sides[0].dodge_spirit, 800.0)


class NuoyaTests(unittest.TestCase):
    def test_targets_last_enemy_slot(self):
        n = make_unit(1, 167056, "眠月王者·诺雅", role="神速")
        e1 = make_unit(9, 9000, "e1", team=1, y=0, x=0)
        last = make_unit(10, 9001, "last", team=1, y=2, x=2)
        engine = BattleEngine([n], [e1, last])
        t = REGISTRY[167056].select_targets(engine, n, True, REGISTRY[167056].super_spec, engine.sides[1])
        self.assertEqual([u.uid for u in t], [last.uid])

    def test_super_grants_team_immunity_capped(self):
        n = make_unit(1, 167056, "眠月王者·诺雅", role="神速")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([n], [enemy])
        h = REGISTRY[167056]
        for _ in range(5):
            h.on_after_cast(engine, n, True, [])
        self.assertEqual(engine.sides[0].team_immunity, 3)

    def test_counter_attack_drops_one_soul(self):
        n = make_unit(1, 167056, "眠月王者·诺雅", role="神速")
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([n], [enemy])
        rec = spy_soul(engine)
        REGISTRY[167056].on_after_hit(engine, n, enemy, hit(enemy, countered=True), False)
        self.assertIn((1, -1), rec)


if __name__ == "__main__":
    unittest.main()

import random
import types
import unittest

from engine.models import EffectTier, StatusInstance, Unit
from engine.runner import BattleEngine
from engine.skills.registry import REGISTRY, get_handler_for_unit


def make_unit(uid: int, race_id: int, name: str, team: int = 0, *, x=0, y=0,
              hp=1_000_000.0, atk=100_000.0, attr="27", role="", **kw) -> Unit:
    return Unit(
        uid=uid,
        race_id=race_id,
        name=name,
        team_id=team,
        x=x,
        y=y,
        attr=attr,
        role=role,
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


class ShenyunP2RegistrationTests(unittest.TestCase):
    def test_handlers_registered(self):
        self.assertEqual(type(get_handler_for_unit(5235)).__name__, "ShenyunAngel5235Handler")
        self.assertEqual(type(get_handler_for_unit(5451)).__name__, "ShenyunWujin5451Handler")
        self.assertEqual(type(get_handler_for_unit(6226)).__name__, "ShenyunBaiqishi6226Handler")
        self.assertEqual(type(get_handler_for_unit(6236)).__name__, "TulusHandler")


class ShenyunAngel5235Tests(unittest.TestCase):
    def _engine(self):
        angel = make_unit(1, 5235, "神熠圣魔·大天使", attr="25")
        low_a = make_unit(2, 9001, "低血A", x=0, y=1, hp=100.0)
        low_b = make_unit(3, 9002, "低血B", x=1, y=1, hp=200.0)
        e1 = make_unit(4, 9003, "敌一", team=1, x=0, y=0)
        e2 = make_unit(5, 9004, "敌二", team=1, x=1, y=1)
        return BattleEngine([angel, low_a, low_b], [e1, e2]), angel, low_a, low_b, e1, e2

    def test_enter_flags_and_super_revives(self):
        engine, angel, low_a, low_b, *_ = self._engine()
        handler = REGISTRY[5235]
        handler.on_battle_enter(engine, angel)
        self.assertIn("免疫初级负面", angel.flags)
        self.assertEqual(angel.no_damage, 1)
        handler.on_before_cast(engine, angel, True, [])
        self.assertTrue(any(charge.name == "复生·Ⅱ" for charge in low_a.death_revives))
        self.assertTrue(any(charge.name == "复生·Ⅱ" for charge in low_b.death_revives))

    def test_super_gives_allies_35_vigour(self):
        engine, angel, low_a, *_ = self._engine()
        angel.vigour = 10
        low_a.vigour = 20
        REGISTRY[5235].on_after_cast(engine, angel, True, [])
        self.assertEqual(angel.vigour, 45)
        self.assertEqual(low_a.vigour, 55)

    def test_hero_skill_gives_two_revives_when_all_targets_hit(self):
        engine, angel, low_a, low_b, e1, e2 = self._engine()
        engine.hero_skills[0] = 305235
        results = [
            types.SimpleNamespace(target_uid=e1.uid, target_team=1, dodged=False),
            types.SimpleNamespace(target_uid=e2.uid, target_team=1, dodged=False),
        ]
        REGISTRY[5235].on_ally_after_cast(engine, angel, angel, False, results)
        self.assertTrue(any(charge.name == "复生·Ⅱ" for charge in low_a.death_revives))
        self.assertTrue(any(charge.name == "复生·Ⅱ" for charge in low_b.death_revives))


class ShenyunWujin5451Tests(unittest.TestCase):
    def _engine(self):
        wujin = make_unit(1, 5451, "圣璨玄暝·无烬", attr="23", role="神平衡")
        ally_a = make_unit(2, 9001, "友A", x=0, y=1, role="神平衡")
        ally_b = make_unit(3, 9002, "友B", x=1, y=1, role="神平衡")
        e1 = make_unit(4, 9003, "敌一", team=1, x=0, y=0, hp=900_000)
        e2 = make_unit(5, 9004, "敌二", team=1, x=1, y=1, hp=2_000_000)
        return BattleEngine([wujin, ally_a, ally_b], [e1, e2]), wujin, e1, e2

    def test_enter_grants_shield_iii(self):
        engine, wujin, *_ = self._engine()
        REGISTRY[5451].on_battle_enter(engine, wujin)
        self.assertAlmostEqual(wujin.shield_att, 0.9 * (wujin.pdef + wujin.mdef))

    def test_super_adds_shield_and_destroys_lowest_two(self):
        engine, wujin, e1, e2 = self._engine()
        handler = REGISTRY[5451]
        handler.on_battle_enter(engine, wujin)
        before = (e1.hp, e2.hp)
        handler.on_after_cast(engine, wujin, True, [])
        self.assertLess(e1.hp, before[0])
        self.assertLess(e2.hp, before[1])
        self.assertAlmostEqual(
            wujin.shield_att,
            2 * 0.9 * (wujin.pdef + wujin.mdef),
        )

    def test_hero_skill_three_times_per_big_round(self):
        engine, wujin, e1, _ = self._engine()
        engine.hero_skills[0] = 305451
        handler = REGISTRY[5451]
        handler.on_big_round_start(engine, wujin, 1)
        before = e1.hp
        for _ in range(4):
            handler.on_ally_after_cast(engine, wujin, wujin, False, [])
        self.assertEqual(wujin.skill_budgets["shenyun_5451_hero_count"], 3)
        self.assertLess(e1.hp, before)

    def _duel(self, *, wujin_hp=2_000_000.0, atk=20_000.0):
        wujin = make_unit(1, 5451, "圣璨玄暝·无烬", attr="23", role="神平衡",
                          hp=2_000_000.0)
        attacker = make_unit(2, 9001, "攻击者", team=1, hp=2_000_000.0, atk=atk)
        engine = BattleEngine([wujin], [attacker], rng=random.Random(42))
        engine._phase_battle_enter()
        wujin.hp = wujin_hp
        return engine, wujin, attacker

    def test_being_hit_marks_attacker_with_extra_damage_i(self):
        engine, wujin, attacker = self._duel(wujin_hp=1_500_000.0)
        hit = types.SimpleNamespace(dodged=False, to_hp=-50_000.0)
        REGISTRY[5451].on_being_hit(engine, wujin, attacker, hit, False)
        self.assertTrue(attacker.has_status("额外伤害·Ⅰ"))
        self.assertFalse(attacker.has_status("毁灭伤害·Ⅰ"))
        self.assertAlmostEqual(
            next(s.value for s in attacker.statuses if s.name == "额外伤害·Ⅰ"),
            0.25 * max(wujin.atk, wujin.patk, wujin.matk),
        )
        self.assertEqual(attacker.hp, 2_000_000.0)  # 挂标不即时结算

    def test_being_hit_at_full_hp_escalates_to_destroy_damage(self):
        engine, wujin, attacker = self._duel(wujin_hp=2_000_000.0)
        hit = types.SimpleNamespace(dodged=False, to_hp=-8_000.0)
        REGISTRY[5451].on_being_hit(engine, wujin, attacker, hit, False)
        self.assertTrue(attacker.has_status("毁灭伤害·Ⅰ"))
        self.assertFalse(attacker.has_status("额外伤害·Ⅰ"))

    def test_being_hit_ignored_on_dodge_or_dead_attacker(self):
        engine, wujin, attacker = self._duel(wujin_hp=1_500_000.0)
        handler = REGISTRY[5451]
        handler.on_being_hit(engine, wujin, attacker,
                             types.SimpleNamespace(dodged=True, to_hp=0.0), False)
        self.assertFalse(attacker.has_status("额外伤害·Ⅰ"))
        attacker.hp = 0.0
        handler.on_being_hit(engine, wujin, attacker,
                             types.SimpleNamespace(dodged=False, to_hp=0.0), False)
        self.assertFalse(attacker.has_status("额外伤害·Ⅰ"))

    def test_marker_settles_after_attacker_full_turn(self):
        engine, wujin, attacker = self._duel(wujin_hp=1_500_000.0)
        REGISTRY[5451].on_being_hit(
            engine, wujin, attacker,
            types.SimpleNamespace(dodged=False, to_hp=-50_000.0), False,
        )
        before = attacker.hp
        engine._run_full_turn(1, attacker)
        self.assertEqual(before - attacker.hp, 25_000.0)  # 25% × 100k 双攻
        self.assertFalse(attacker.has_status("额外伤害·Ⅰ"))


class ExtraDamageTierTests(unittest.TestCase):
    def _settle(self, name, *, atk=100_000.0, target_flat_reduce=0.0):
        source = make_unit(1, 9002, "来源", atk=atk, hp=5_000_000.0)
        target = make_unit(2, 9003, "目标", team=1, hp=5_000_000.0, atk=20_000.0)
        target.flat_reduce = target_flat_reduce
        engine = BattleEngine([source], [target], rng=random.Random(42))
        target.statuses.append(
            StatusInstance(
                name=name, value=0.25, tier=EffectTier.HIGH, polarity="high_neg",
                source_unit_id=source.uid, source_team_id=0,
                remaining_turns=1, timing_unit="hits", independent=True,
            )
        )
        before = target.hp
        engine._apply_extra_damage_statuses(target)
        return before - target.hp, target

    def test_extra_damage_tiers_scale_25_50_75_100(self):
        for name, pct in (("额外伤害·Ⅰ", 0.25), ("额外伤害·Ⅱ", 0.50),
                          ("额外伤害·Ⅲ", 0.75), ("额外伤害·Ⅳ", 1.00)):
            loss, target = self._settle(name)
            self.assertEqual(loss, pct * 100_000.0, name)
            self.assertFalse(target.has_status(name))

    def test_destroy_damage_tiers_pierce_flat_reduce(self):
        for name, pct in (("毁灭伤害·Ⅰ", 0.25), ("毁灭伤害·Ⅱ", 0.50),
                          ("毁灭伤害·Ⅲ", 0.75), ("毁灭伤害·Ⅳ", 1.00)):
            loss, _ = self._settle(name, target_flat_reduce=30_000.0)
            self.assertEqual(loss, pct * 100_000.0, name)

    def test_extra_damage_flat_is_reduced_by_flat_reduce(self):
        loss, _ = self._settle("额外伤害·Ⅰ", target_flat_reduce=30_000.0)
        self.assertEqual(loss, 0.0)


class ShenyunBaiqishi6226Tests(unittest.TestCase):
    def _engine(self, role=""):
        bai = make_unit(1, 6226, "圣卫白骑士·寺", attr="26", role=role)
        e1 = make_unit(2, 9001, "敌一", team=1, x=0, y=0)
        e2 = make_unit(3, 9002, "敌二", team=1, x=1, y=1, hp=2_000_000)
        return BattleEngine([bai], [e1, e2]), bai, e1, e2

    def test_enter_stealth_and_no_attacker_boost(self):
        engine, bai, *_ = self._engine()
        handler = REGISTRY[6226]
        handler.on_battle_enter(engine, bai)
        self.assertTrue(bai.has_status("隐身"))
        self.assertAlmostEqual(bai.patk, 140_000.0)
        self.assertAlmostEqual(bai.pierce_rate, 1.20)
        self.assertIn("免疫无法行动", bai.flags)

    def test_max_fp_spec_and_super_combo(self):
        engine, bai, e1, e2 = self._engine()
        handler = REGISTRY[6226]
        spec = handler.get_skill_spec(engine, bai, True)
        self.assertEqual((spec.mult_pct, spec.target_mode), (100.0, "max_fp"))
        handler.on_before_cast(engine, bai, True, [e2])
        self.assertTrue(e2.has_status("受伤提升"))
        self.assertAlmostEqual(e2.get_total_dmg_amp(), 0.30)
        handler.on_after_cast(engine, bai, True, [])
        self.assertEqual(len(engine._extra_hit_queue), 2)


class Tulus6236Tests(unittest.TestCase):
    def test_tulus_enter_guards(self):
        tulus = make_unit(1, 6236, "真理刻识·图鲁斯", role="神盾")
        engine = BattleEngine([tulus], [make_unit(2, 9001, "敌", team=1)])
        REGISTRY[6236].on_battle_enter(engine, tulus)
        for flag in ("免疫初级负面", "反弹伤害归零", "免疫无法行动", "免疫气势降低", "非直接伤害归零"):
            self.assertIn(flag, tulus.flags)


class ShenyunQilin5237Tests(unittest.TestCase):
    def _engine(self):
        qilin = make_unit(1, 5237, "星芒辰辉·玉麒麟", attr="25", role="神盾")
        ally1 = make_unit(2, 9001, "友一", x=0, y=1, attr="27")
        ally2 = make_unit(3, 9002, "友二", x=1, y=2, attr="25")
        e1 = make_unit(4, 9003, "敌一", team=1, x=0, y=0)
        e2 = make_unit(5, 9004, "敌二", team=1, x=1, y=1)
        return BattleEngine([qilin, ally1, ally2], [e1, e2]), qilin, ally1, ally2, e1, e2

    def test_enter_and_defence_expiry(self):
        engine, qilin, *_ = self._engine()
        handler = REGISTRY[5237]
        handler.on_battle_enter(engine, qilin)
        self.assertIn("免疫初级负面", qilin.flags)
        self.assertAlmostEqual(qilin.pdef, 210_000.0)
        for _ in range(3):
            handler.on_being_hit(engine, qilin, None, types.SimpleNamespace(), False)
        self.assertAlmostEqual(qilin.pdef, 10_000.0)
        self.assertAlmostEqual(qilin.mdef, 10_000.0)

    def test_super_shields_front_rows_once_and_sets_hit_soul(self):
        engine, qilin, ally1, ally2, *_ = self._engine()
        handler = REGISTRY[5237]
        handler.on_battle_enter(engine, qilin)
        handler.on_after_cast(engine, qilin, True, [])
        for ally in (qilin, ally1, ally2):
            self.assertAlmostEqual(ally.shield_bb, 0.6 * (qilin.pdef + qilin.mdef))
        before = qilin.shield_bb
        handler.on_after_cast(engine, qilin, True, [])
        self.assertAlmostEqual(qilin.shield_bb, before)
        self.assertEqual(qilin.skill_budgets["shenyun_5237_hit_soul"], 1)

    def test_hero_skill_shields_actor_on_multi_target(self):
        engine, qilin, ally1, ally2, e1, e2 = self._engine()
        engine.hero_skills[0] = 305237
        results = [
            types.SimpleNamespace(target_uid=e1.uid, target_team=1, dodged=False),
            types.SimpleNamespace(target_uid=e2.uid, target_team=1, dodged=False),
        ]
        handler = REGISTRY[5237]
        handler.on_battle_enter(engine, qilin)
        handler.on_ally_after_cast(engine, qilin, ally1, False, results)
        self.assertGreater(ally1.shield_bb, 0.0)
        handler.on_ally_after_cast(engine, qilin, ally2, False, results)
        handler.on_ally_after_cast(engine, qilin, qilin, False, results)
        self.assertEqual(qilin.skill_budgets["shenyun_5237_hero_shields"], 2)


class ShenyunPinganshen6360Tests(unittest.TestCase):
    def _engine(self):
        ping = make_unit(1, 6360, "圣祝天护·平安神", attr="27", role="神平衡")
        dead1 = make_unit(2, 9001, "亡一", hp=0.0, x=0, y=1)
        dead2 = make_unit(3, 9002, "亡二", hp=0.0, x=1, y=1)
        e1 = make_unit(4, 9003, "敌一", team=1, x=0, y=0)
        return BattleEngine([ping, dead1, dead2], [e1]), ping, dead1, dead2, e1

    def test_enter_hp_boost_and_damage_reduction(self):
        engine, ping, *_ = self._engine()
        REGISTRY[6360].on_battle_enter(engine, ping)
        self.assertAlmostEqual(ping.hp_max, 2_000_000.0)
        self.assertAlmostEqual(ping.hp, 2_000_000.0)
        self.assertAlmostEqual(ping.dmg_red, 0.60)
        self.assertIn("非直接伤害归零", ping.flags)

    def test_super_grants_revive_iii_to_four_lowest(self):
        engine, ping, dead1, dead2, _ = self._engine()
        handler = REGISTRY[6360]
        handler.on_battle_enter(engine, ping)
        handler.on_after_cast(engine, ping, True, [])
        self.assertTrue(dead1.death_revives)
        self.assertTrue(dead2.death_revives)
        self.assertEqual(dead1.death_revives[-1].name, "复生·Ⅲ")

    def test_peace_power_revives_and_confuses_next_enemy(self):
        engine, ping, dead1, dead2, e1 = self._engine()
        handler = REGISTRY[6360]
        handler.on_battle_enter(engine, ping)
        handler.on_full_turn_end(engine, ping, ended_team_id=1)
        self.assertTrue(dead1.death_revives)
        self.assertTrue(dead2.death_revives)
        self.assertTrue(e1.has_status("强力迷惑"))


class ShenyunYishi5299Tests(unittest.TestCase):
    def _engine(self):
        yishi = make_unit(1, 5299, "继承兆示·以世", attr="26", role="神平衡")
        ally1 = make_unit(2, 9001, "友一", x=0, y=1, attr="27")
        ally2 = make_unit(3, 9002, "友二", x=1, y=1, attr="26")
        e1 = make_unit(4, 9003, "敌一", team=1, x=0, y=0)
        e2 = make_unit(5, 9004, "敌二", team=1, x=1, y=0)
        return BattleEngine([yishi, ally1, ally2], [e1, e2]), yishi, ally1, ally2, e1, e2

    def test_enter_immunity(self):
        engine, yishi, *_ = self._engine()
        REGISTRY[5299].on_battle_enter(engine, yishi)
        self.assertEqual(yishi.immunity, 1)
        self.assertIn("攻击无视免疫", yishi.flags)

    def test_super_double_when_two_immune_allies(self):
        engine, yishi, ally1, ally2, e1, e2 = self._engine()
        ally1.immunity = 1
        ally2.immunity = 1
        spec = REGISTRY[5299].get_skill_spec(engine, yishi, True)
        self.assertEqual((spec.mult_pct, spec.target_mode), (200.0, "row"))
        targets = REGISTRY[5299].select_targets(engine, yishi, True, spec, engine.sides[1])
        self.assertEqual([target.uid for target in targets], [e1.uid, e2.uid])

    def test_super_grants_immunity_and_vigour_three_times(self):
        engine, yishi, *_ = self._engine()
        handler = REGISTRY[5299]
        handler.on_battle_enter(engine, yishi)
        yishi.vigour = 0
        for _ in range(3):
            handler.on_after_cast(engine, yishi, True, [])
        self.assertEqual(yishi.immunity, 4)
        self.assertEqual(yishi.vigour, 130)

    def test_hero_skill_gives_lowest_vigour_ally_soul_once_per_round(self):
        engine, yishi, ally1, ally2, *_ = self._engine()
        engine.hero_skills[0] = 305299
        ally1.vigour = 10
        ally2.vigour = 40
        handler = REGISTRY[5299]
        hit = types.SimpleNamespace(immune=True)
        handler.on_ally_being_hit(engine, yishi, engine.sides[1].units[0], ally1, hit, False)
        self.assertEqual(ally1.vigour, 110)
        handler.on_ally_being_hit(engine, yishi, engine.sides[1].units[0], ally2, hit, False)
        self.assertEqual(ally2.vigour, 40)


class ShenyunDishitian5474Tests(unittest.TestCase):
    def _engine(self):
        di = make_unit(1, 5474, "星穹圣王·帝释天", attr="25", role="神平衡")
        e1 = make_unit(2, 9003, "敌神攻", team=1, x=0, y=0, attr="24", role="神攻")
        e2 = make_unit(3, 9004, "敌二", team=1, x=1, y=0)
        return BattleEngine([di], [e1, e2]), di, e1, e2

    def test_enter_buffs_and_stealth(self):
        engine, di, *_ = self._engine()
        before_hit = di.hit_rate
        REGISTRY[5474].on_battle_enter(engine, di)
        self.assertAlmostEqual(di.hit_rate, before_hit + 1.20)
        self.assertTrue(di.has_status("隐身"))
        self.assertIn("免疫初级负面", di.flags)

    def test_super_transforms_into_target_and_reverts(self):
        engine, di, e1, _ = self._engine()
        handler = REGISTRY[5474]
        handler.on_battle_enter(engine, di)
        handler.on_before_cast(engine, di, True, [e1])
        handler.on_after_cast(engine, di, True, [])
        self.assertEqual(di.race_id, e1.race_id)
        self.assertEqual(di.name, e1.name)
        self.assertIsNotNone(getattr(di, "_sd5474_orig", None))
        handler.on_big_round_start(engine, di, 3)
        self.assertEqual(di.race_id, 5474)
        self.assertEqual(di.name, "星穹圣王·帝释天")

    def test_transform_cast_uses_counter_attr_and_bonus(self):
        engine, di, e1, _ = self._engine()
        handler = REGISTRY[5474]
        handler.on_battle_enter(engine, di)
        handler.on_before_cast(engine, di, True, [e1])
        handler.on_after_cast(engine, di, True, [])
        before_amp = di.dmg_amp
        handler.on_before_cast(engine, di, True, [e1])
        self.assertEqual(di.attr, "神光")
        self.assertGreater(di.dmg_amp, before_amp)
        handler.on_after_cast(engine, di, False, [])
        self.assertLess(di.dmg_amp, before_amp + 0.20)


if __name__ == "__main__":
    unittest.main()

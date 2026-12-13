import unittest

from engine.damage import HitResult
from engine.models import DamageKind, StatusInstance, Unit
from engine.runner import BattleEngine
from engine.soul import SoulState, get_resonance_rule
from engine.skills.bwiki_auto import BwikiAutoHandler, get_bwiki_auto_handler
from engine.skills.registry import get_handler_for_unit


def make_unit(uid, team, name, race_id, *, attr="27", hp=1_000_000,
              hp_max=1_000_000, x=0, y=0, role=""):
    return Unit(
        uid=uid,
        team_id=team,
        name=name,
        race_id=race_id,
        attr=attr,
        hp=hp,
        hp_max=hp_max,
        base_hp_max=hp_max,
        atk=100_000,
        x=x,
        y=y,
        role=role,
    )


def make_engine(ally, enemy, *, own_soul=0, enemy_soul=0):
    return BattleEngine(
        [ally],
        [enemy],
        soul0=SoulState(0, get_resonance_rule(220483), points=own_soul),
        soul1=SoulState(1, get_resonance_rule(220489), points=enemy_soul),
    )


class TestBogaqiu7342ConfiguredSuperShield(unittest.TestCase):
    def test_super_shield_uses_configured_three_use_cap(self):
        actor = make_unit(1, 0, "[灵初]渊尽诡述·薄伽丘", 7342, hp_max=10)
        enemy = make_unit(2, 1, "敌人", 9000)
        engine = make_engine(actor, enemy)
        # 7342 已由专属 BojiaqiuYuanjinHandler 接管路由（lingchu_meta_new 注册），
        # 本用例旨在校验“数据驱动 BwikiAutoHandler”的配置解析，故显式取配置处理器。
        handler = get_bwiki_auto_handler("渊尽诡述·薄伽丘")

        self.assertEqual(handler.super_shield_pct, 0.5)
        self.assertEqual(handler.super_limit, 3)
        for _ in range(4):
            handler.on_after_cast(engine, actor, True, [])

        self.assertEqual(actor.shield_att, 15)
        self.assertEqual(actor.skill_budgets["bwiki_super_cnt"], 3)


class TestKaya7217ConfiguredSoulMechanics(unittest.TestCase):
    def setUp(self):
        self.actor = make_unit(21, 0, "[灵初]森域灵汐·卡雅", 7217)
        self.enemy = make_unit(22, 1, "敌人", 9000)
        self.engine = make_engine(self.actor, self.enemy, own_soul=1, enemy_soul=10)
        self.handler = get_handler_for_unit(self.actor.race_id, self.actor.name)

    def test_received_damage_drops_enemy_soul_three_times(self):
        hit = HitResult("敌人", self.actor.name, 200, to_hp=1, target_uid=self.actor.uid)

        for _ in range(4):
            self.handler.on_being_hit(self.engine, self.actor, self.enemy, hit, False)

        self.assertEqual(self.engine.souls[1].points, 4)
        self.assertEqual(self.actor.skill_budgets["bwiki_received_drop_soul_uses"], 3)

    def test_miss_or_zero_damage_does_not_consume_received_soul_use(self):
        no_damage = HitResult("敌人", self.actor.name, 200, target_uid=self.actor.uid)
        miss = HitResult("敌人", self.actor.name, 200, dodged=True, target_uid=self.actor.uid)

        self.handler.on_being_hit(self.engine, self.actor, self.enemy, no_damage, False)
        self.handler.on_being_hit(self.engine, self.actor, self.enemy, miss, False)

        self.assertEqual(self.engine.souls[1].points, 10)
        self.assertNotIn("bwiki_received_drop_soul_uses", self.actor.skill_budgets)

    def test_unrelated_conditional_soul_clause_is_not_parsed_as_kaya_effect(self):
        handler = BwikiAutoHandler("fixture", {"skills": {
            "神运技描述": (
                "受到伤害后，若自身生命值没有减少，则降低敌阵4点通灵之魂"
                "（每个大回合可触发2次）"
            ),
        }})

        self.assertEqual(handler.received_drop_soul, 0)
        self.assertIsNone(handler.received_drop_soul_uses)


class TestYinzhi6722RoundResources(unittest.TestCase):
    def test_native_flat_reduction_and_first_three_round_resources(self):
        actor = make_unit(31, 0, "[灵初]乐律神音·音织", 6722, hp_max=4503)
        enemy = make_unit(32, 1, "敌人", 9000)
        engine = make_engine(actor, enemy)

        engine._phase_battle_enter()
        self.assertEqual(actor.flat_reduce, 4500)
        self.assertEqual(actor.shield_att, 0)
        self.assertEqual(actor.block_point, 0)
        actor.shield_att = 123

        for big_round in (1, 2, 3):
            engine._phase_big_round_start(big_round)

        self.assertEqual(actor.shield_att, 123 + 4050)
        self.assertEqual(actor.block_point, 1200)

        engine._phase_big_round_start(4)
        self.assertEqual(actor.shield_att, 123 + 4050)
        self.assertEqual(actor.block_point, 1200)

    def test_old_trial_identity_does_not_inherit_the_native_override(self):
        actor = make_unit(33, 0, "[灵初]乐律神音·音织(旧)", 7430)
        handler = get_handler_for_unit(actor.race_id, actor.name)

        self.assertNotEqual(type(handler).__name__, "YinzhiAutoHandler")
        self.assertFalse(hasattr(handler, "round_resource_uses"))


class TestYishi6996ConfiguredImmunity(unittest.TestCase):
    def setUp(self):
        self.actor = make_unit(41, 0, "[灵初]继承嫡光·以世", 6996)
        self.enemy = make_unit(42, 1, "敌人", 9000)
        self.engine = make_engine(self.actor, self.enemy)
        self.handler = get_handler_for_unit(self.actor.race_id, self.actor.name)

    def test_personal_entry_immunity_enables_600_percent_super(self):
        self.engine.sides[0].team_immunity = 1
        self.engine._phase_battle_enter()

        self.assertEqual(self.actor.immunity, 1)
        self.assertEqual(self.handler.get_skill_spec(self.engine, self.actor, True).mult_pct, 600)

    def test_shared_immunity_does_not_enable_conditional_super_multiplier(self):
        self.engine.sides[0].team_immunity = 1
        self.assertEqual(self.actor.immunity, 0)
        self.assertEqual(self.handler.get_skill_spec(self.engine, self.actor, True).mult_pct, 400)

    def test_only_two_real_immunity_triggers_grant_soul(self):
        immune_hit = HitResult("敌人", self.actor.name, 200, immune=True,
                               target_uid=self.actor.uid)
        ordinary_hit = HitResult("敌人", self.actor.name, 200,
                                 target_uid=self.actor.uid)

        self.handler.on_being_hit(self.engine, self.actor, self.enemy, ordinary_hit, False)
        for _ in range(3):
            self.handler.on_being_hit(self.engine, self.actor, self.enemy, immune_hit, False)

        self.assertEqual(self.engine.souls[0].points, 4)
        self.assertEqual(self.actor.skill_budgets["bwiki_passive_immune_soul_uses"], 2)


class TestAlois6618ConfiguredEffects(unittest.TestCase):
    def setUp(self):
        self.actor = make_unit(51, 0, "[灵初]堕王残冕·阿洛伊斯", 6618)
        self.enemy = make_unit(52, 1, "敌人", 9000)
        self.handler = get_handler_for_unit(self.actor.race_id, self.actor.name)

    def test_super_applies_two_six_turn_effects_before_cast(self):
        engine = make_engine(self.actor, self.enemy)

        self.handler.on_before_cast(engine, self.actor, False, [])
        self.assertFalse(self.actor.statuses)
        self.handler.on_before_cast(engine, self.actor, True, [])
        self.assertEqual(
            {(s.name, s.value, s.remaining_turns, s.timing_unit, s.applied_before_cast)
             for s in self.actor.statuses},
            {
                ("伤害提升", 0.5, 6, "own_full_turn", True),
                ("受伤降低", 0.5, 6, "own_full_turn", True),
            },
        )

        for _ in range(5):
            engine._tick_statuses_on_full_turn_end(0)
        self.assertTrue(all(s.remaining_turns == 1 for s in self.actor.statuses))
        engine._tick_statuses_on_full_turn_end(0)
        self.assertFalse(self.actor.statuses)

    def test_entry_targets_no_more_than_four_unambiguous_balance_allies(self):
        allies = [
            make_unit(53, 0, "已死亡队友", 9001, hp=0, role="神平衡"),
            make_unit(54, 0, "未入场契约队友", 9002, role="神平衡"),
            make_unit(55, 0, "强化不足队友", 9003, role="神平衡"),
            make_unit(56, 0, "强化充足队友", 9004, role="神平衡"),
            make_unit(57, 0, "追击虚影", 9005, role="神平衡"),
        ]
        allies[0].enhance_point = 88
        allies[1].is_contract = True
        allies[1].summoned_entered = False
        allies[1].enhance_point = 88
        allies[2].enhance_point = 87
        allies[3].enhance_point = 176
        allies[4].is_phantom = True
        engine = BattleEngine([self.actor, *allies], [self.enemy])

        self.handler.on_battle_enter(engine, self.actor)
        self.handler.on_battle_enter(engine, self.actor)

        self.assertTrue(any(s.name == "伤害提升" for s in allies[0].statuses))
        self.assertTrue(any(s.name == "伤害提升" for s in allies[1].statuses))
        self.assertFalse(any(s.name == "伤害提升" for s in allies[2].statuses))
        self.assertTrue(any(s.name == "伤害提升" for s in allies[3].statuses))
        self.assertFalse(any(s.name == "伤害提升" for s in allies[4].statuses))
        self.assertEqual((allies[0].enhance_point, allies[1].enhance_point,
                          allies[2].enhance_point, allies[3].enhance_point),
                         (0, 0, 87, 88))

    def test_entry_defers_when_last_four_selection_requires_unknown_order(self):
        allies = [
            make_unit(60 + i, 0, f"神平衡{i}", 9100 + i, role="神平衡")
            for i in range(5)
        ]
        engine = BattleEngine([self.actor, *allies], [self.enemy])

        self.handler.on_battle_enter(engine, self.actor)

        self.assertTrue(all(not ally.statuses for ally in allies))
        self.assertTrue(all(ally.enhance_point == 220 for ally in allies))

    def test_entry_boost_is_removed_only_below_thirty_percent(self):
        ally = make_unit(70, 0, "神平衡", 9100, role="神平衡")
        engine = BattleEngine([self.actor, ally], [self.enemy])
        self.handler.on_battle_enter(engine, self.actor)
        sourced = next(s for s in ally.statuses if s.name == "伤害提升")
        ally.add_status(StatusInstance(name="伤害提升", value=0.1))
        hit = HitResult("敌人", self.actor.name, 200, to_hp=1, target_uid=self.actor.uid)

        self.actor.hp = 300_000
        self.handler.on_being_hit(engine, self.actor, self.enemy, hit, False)
        self.assertIn(sourced, ally.statuses)

        self.actor.hp = 299_999
        self.handler.on_being_hit(engine, self.actor, self.enemy, hit, False)
        self.assertNotIn(sourced, ally.statuses)
        self.assertEqual(sum(s.value for s in ally.statuses if s.name == "伤害提升"), 0.1)


class TestWhiteKnight7188ConfiguredEffects(unittest.TestCase):
    def test_entry_grants_permanent_forty_percent_boost_once(self):
        actor = make_unit(80, 0, "圣冕白骑士·寺", 7188)
        target = make_unit(79, 1, "目标", 9000)
        handler = get_handler_for_unit(actor.race_id, actor.name)
        engine = make_engine(actor, target)

        handler.on_battle_enter(engine, actor)
        self.assertAlmostEqual(actor.atk_boost, 0.40)
        handler.on_battle_enter(engine, actor)
        self.assertAlmostEqual(actor.atk_boost, 0.40)

    def test_super_dmg_taken_resistance_cost_uses_skill_text_value(self):
        actor = make_unit(81, 0, "圣冕白骑士·寺", 7188)
        target = make_unit(82, 1, "目标", 9000)
        handler = get_handler_for_unit(actor.race_id, actor.name)
        engine = make_engine(actor, target)

        target.resist_point = 176
        handler.on_before_cast(engine, actor, True, [target])
        self.assertEqual(target.resist_point, 0)
        self.assertFalse(target.has_status("受伤提升"))

        target.resist_point = 175.98
        handler.on_before_cast(engine, actor, True, [target])
        self.assertAlmostEqual(target.resist_point, 175.98)
        self.assertTrue(target.has_status("受伤提升"))

    def test_entry_condition_and_sixth_team_cast(self):
        knight = make_unit(83, 0, "圣冕白骑士·寺", 7188, role="神速")
        ally = make_unit(84, 0, "队友", 9000, role="神平衡")
        enemy = make_unit(85, 1, "敌人", 9001, hp=20_000_000, hp_max=20_000_000)
        engine = BattleEngine([knight, ally], [enemy])
        handler = get_handler_for_unit(knight.race_id, knight.name)

        handler.on_battle_enter(engine, knight)
        self.assertTrue(knight.has_status("净邪断魄"))
        self.assertTrue(knight.has_status("隐身"))

        attacker = make_unit(86, 0, "执行出手的队友", 9002, role="神攻")
        engine.sides[0].units.append(attacker)
        for _ in range(5):
            engine._execute_cast(attacker, fbs=False)
        self.assertEqual(knight.skill_budgets["white_knight_team_casts"], 5)
        self.assertEqual(knight.vigour_reserve, 0)
        self.assertEqual(len(knight.combo_ready), 0)

        engine._execute_cast(attacker, fbs=False)
        self.assertEqual(knight.skill_budgets["white_knight_team_casts"], 6)
        self.assertEqual(knight.vigour_reserve, 100)
        self.assertEqual(len(knight.combo_ready), 1)
        engine._execute_cast(attacker, fbs=False)
        self.assertEqual(knight.skill_budgets["white_knight_team_casts"], 6)
        self.assertEqual(knight.vigour_reserve, 100)
        self.assertEqual(len(knight.combo_ready), 1)

    def test_two_attackers_suppress_conditional_entry_statuses(self):
        knight = make_unit(87, 0, "圣冕白骑士·寺", 7188, role="神速")
        attackers = [
            make_unit(88, 0, "攻手1", 9003, role="神攻"),
            make_unit(89, 0, "攻手2", 9004, role="神攻"),
        ]
        enemy = make_unit(90, 1, "敌人", 9005)
        engine = BattleEngine([knight, *attackers], [enemy])

        get_handler_for_unit(knight.race_id, knight.name).on_battle_enter(engine, knight)

        self.assertFalse(knight.has_status("净邪断魄"))
        self.assertFalse(knight.has_status("隐身"))


class TestSupergodDragon7170ConfiguredEffects(unittest.TestCase):
    def setUp(self):
        self.dragon = make_unit(91, 0, "星宙超神·龙尊", 7170)
        self.dragon.flags.add("龙尊权能")
        self.enemy = make_unit(92, 1, "敌人", 9000, hp=20_000_000, hp_max=20_000_000)
        self.enemy.resist_point = 0
        self.enemy.resist_base = 0
        self.engine = make_engine(self.dragon, self.enemy)
        self.handler = get_handler_for_unit(self.dragon.race_id, self.dragon.name)

    def test_big_round_soul_and_superdragon_assist(self):
        self.engine._phase_big_round_start(1)
        self.assertEqual(self.engine.souls[0].points, 2)
        self.assertTrue(self.enemy.has_status("灵力枷锁"))
        self.assertTrue(self.enemy.has_status("超星标记"))

        self.engine._phase_big_round_start(2)
        self.assertEqual(self.engine.souls[0].points, 4)

    def test_super_grants_one_breath_charge_used_before_enemy_cast(self):
        self.handler.on_after_cast(self.engine, self.dragon, True, [])
        self.assertEqual(self.engine.souls[0].points, 2)
        self.assertEqual(self.dragon.skill_budgets["superdragon_breath_charges"], 1)

        hp_before = self.enemy.hp
        self.engine._execute_cast(self.enemy, fbs=False)

        self.assertLess(self.enemy.hp, hp_before)
        self.assertEqual(self.dragon.skill_budgets["superdragon_breath_charges"], 0)
        self.assertTrue(any("超星龙息" in event for event in self.engine.log.events))

    def test_locked_enemy_does_not_consume_breath_charge(self):
        self.dragon.skill_budgets["superdragon_breath_charges"] = 1
        self.enemy.add_status(StatusInstance("灵力枷锁"))

        self.engine._execute_cast(self.enemy, fbs=False)

        self.assertEqual(self.dragon.skill_budgets["superdragon_breath_charges"], 1)
        self.assertFalse(any("超星龙息" in event for event in self.engine.log.events))

    def test_lineage_skin_charge_survives_source_death_and_is_consumed(self):
        skin = make_unit(93, 0, "星际统领·龙尊", 7171, hp=0)
        skin.summoned_entered = True
        skin.flags.add("龙尊权能")
        handler = get_handler_for_unit(skin.race_id, skin.name)
        handler.on_after_cast(self.engine, skin, True, [])
        self.assertEqual(skin.skill_budgets["superdragon_breath_charges"], 1)
        skin.hp = 0
        enemy = make_unit(94, 1, "敌人", 9000, hp=20_000_000, hp_max=20_000_000)
        engine = make_engine(skin, enemy)

        engine._execute_cast(enemy, fbs=False)

        self.assertEqual(skin.skill_budgets["superdragon_breath_charges"], 0)
        self.assertTrue(any("超星龙息" in event for event in engine.log.events))

    def test_lineage_skin_gets_round_start_assist(self):
        skin = make_unit(95, 0, "星际统领·龙尊", 7171)
        skin.flags.add("龙尊权能")
        enemy = make_unit(96, 1, "敌人", 9000)
        enemy.resist_point = 0
        enemy.resist_base = 0
        engine = make_engine(skin, enemy)

        engine._phase_big_round_start(1)

        self.assertTrue(enemy.has_status("灵力枷锁"))
        self.assertTrue(enemy.has_status("超星标记"))


class TestLiaoshi7148ConfiguredStats(unittest.TestCase):
    def test_hp_and_max_hp_use_official_he_timing_wording(self):
        actor = make_unit(93, 0, "燎狮王者·龙炎", 7148, role="神平衡")
        enemy = make_unit(94, 1, "敌人", 9000)
        engine = make_engine(actor, enemy)
        handler = get_handler_for_unit(actor.race_id, actor.name)

        self.assertEqual(handler.enter_hp_pct, 0.60)
        handler.on_battle_enter(engine, actor)

        self.assertEqual(actor.hp_max, 1_600_000)
        self.assertEqual(actor.hp, 1_600_000)
        self.assertAlmostEqual(actor.dmg_red, 0.30)
        self.assertIn("免疫气势降低", actor.flags)


class TestMoonShadow6913ConfiguredEffects(unittest.TestCase):
    def test_contract_entry_and_super_resources_have_separate_three_use_budget(self):
        actor = make_unit(95, 0, "寂夜御影·月影王", 6913, role="神速")
        contract = make_unit(96, 0, "魇影狼皇·修尔", 8001, role="神攻")
        contract.is_contract = True
        enemy = make_unit(97, 1, "敌人", 9000)
        engine = BattleEngine(
            [actor, contract],
            [enemy],
            soul0=SoulState(0, get_resonance_rule(220483)),
            soul1=SoulState(1, get_resonance_rule(220489)),
        )
        handler = get_handler_for_unit(actor.race_id, actor.name)

        handler.on_battle_enter(engine, actor)
        self.assertTrue(actor.has_status("战略闪避"))
        self.assertEqual(contract.flat_boost, 1200)
        self.assertEqual(engine.sides[0].dodge_spirit, 600)
        self.assertEqual((actor.focus, actor.focus_full_turns_left), ("集中·全体", 2))

        for _ in range(4):
            handler.on_after_cast(engine, actor, True, [])
        self.assertEqual(engine.sides[0].dodge_spirit, 3000)
        self.assertEqual(actor.skill_budgets["moon_shadow_super_resource_uses"], 3)
        self.assertEqual(actor.focus_full_turns_left, 2)

        engine._tick_statuses_on_full_turn_end(1)
        self.assertEqual(actor.focus_full_turns_left, 2)
        engine._tick_statuses_on_full_turn_end(0)
        self.assertEqual(actor.focus_full_turns_left, 2)
        engine._tick_statuses_on_full_turn_end(0)
        self.assertEqual(actor.focus_full_turns_left, 1)
        engine._tick_statuses_on_full_turn_end(0)
        self.assertIsNone(actor.focus)
        self.assertIsNone(actor.focus_full_turns_left)

    def test_super_focus_duration_starts_after_the_current_full_turn(self):
        actor = make_unit(100, 0, "寂夜御影·月影王", 6913, role="神速")
        enemy = make_unit(101, 1, "敌人", 9000)
        engine = make_engine(actor, enemy)
        handler = get_handler_for_unit(actor.race_id, actor.name)

        handler.on_after_cast(engine, actor, True, [])
        self.assertEqual(actor.focus_full_turns_left, 2)
        engine._tick_statuses_on_full_turn_end(0)
        self.assertEqual(actor.focus_full_turns_left, 2)
        engine._tick_statuses_on_full_turn_end(0)
        self.assertEqual(actor.focus_full_turns_left, 1)
        engine._tick_statuses_on_full_turn_end(0)
        self.assertIsNone(actor.focus)

    def test_no_contract_has_no_contract_bonus_or_entry_focus(self):
        actor = make_unit(98, 0, "寂夜御影·月影王", 6913, role="神速")
        enemy = make_unit(99, 1, "敌人", 9000)
        engine = make_engine(actor, enemy)

        get_handler_for_unit(actor.race_id, actor.name).on_battle_enter(engine, actor)

        self.assertTrue(actor.has_status("战略闪避"))
        self.assertIsNone(actor.focus)
        self.assertEqual(engine.sides[0].dodge_spirit, 0)


class TestMagician6527ConfiguredEffects(unittest.TestCase):
    def test_entry_boost_requires_three_enemies_in_one_row(self):
        actor = make_unit(101, 0, "惊魂幻戏·魔术师", 6527, y=1)
        enemy_row = [make_unit(102 + i, 1, f"敌人{i}", 9000 + i, x=i, y=1) for i in range(3)]
        engine = BattleEngine(
            [actor],
            enemy_row,
            soul0=SoulState(0, get_resonance_rule(220483)),
            soul1=SoulState(1, get_resonance_rule(220489)),
        )
        handler = get_handler_for_unit(actor.race_id, actor.name)

        handler.on_battle_enter(engine, actor)
        boosts = [s.value for s in actor.statuses if s.name == "伤害提升"]
        reductions = [s.value for s in actor.statuses if s.name == "受伤降低"]
        self.assertEqual(boosts, [0.25])
        self.assertEqual(reductions, [0.20])
        self.assertEqual(sum(s.name == "魔术变幻" for s in actor.statuses), 0)

        actor2 = make_unit(106, 0, "惊魂幻戏·魔术师", 6527, y=1)
        two_enemies = [make_unit(107 + i, 1, f"敌人{i}", 9010 + i, x=i, y=1) for i in range(2)]
        engine2 = BattleEngine(
            [actor2],
            two_enemies,
            soul0=SoulState(0, get_resonance_rule(220483)),
            soul1=SoulState(1, get_resonance_rule(220489)),
        )
        get_handler_for_unit(actor2.race_id, actor2.name).on_battle_enter(engine2, actor2)
        self.assertFalse(any(s.name in ("伤害提升", "受伤降低") for s in actor2.statuses))

    def test_competition_status_grants_seven_consumable_unique_counter_changes(self):
        actor = make_unit(111, 0, "惊魂幻戏·魔术师", 6527, attr="27", y=1)
        actor.vigour = 0
        actor.add_status(StatusInstance("竞技专精"))
        target = make_unit(112, 1, "神水目标", 9000, attr="22", x=0, y=1,
                           hp=20_000_000, hp_max=20_000_000)
        engine = make_engine(actor, target)
        handler = get_handler_for_unit(actor.race_id, actor.name)

        handler.on_battle_enter(engine, actor)
        self.assertEqual(sum(s.name == "魔术变幻" for s in actor.statuses), 7)
        engine._execute_cast(actor, fbs=False)

        self.assertEqual(sum(s.name == "魔术变幻" for s in actor.statuses), 6)
        self.assertEqual(actor.attr, "27")
        self.assertIn("属性克制×1.5", engine.log.steps[-1].hits[0].log)

    def test_received_attack_uses_unique_defensive_counter_change(self):
        actor = make_unit(113, 0, "惊魂幻戏·魔术师", 6527, attr="27", y=1,
                          hp=20_000_000, hp_max=20_000_000)
        actor.add_status(StatusInstance("魔术变幻"))
        attacker = make_unit(114, 1, "神水攻击者", 9000, attr="22", x=0, y=1)
        engine = make_engine(actor, attacker)

        engine._execute_cast(attacker, fbs=False)

        hit = engine.log.steps[-1].hits[0]
        self.assertIn("属性弱效×0.5", hit.log)
        self.assertFalse(hit.countered)
        self.assertFalse(actor.has_status("魔术变幻"))


class TestBuxiuDescent6586ConfiguredEffects(unittest.TestCase):
    def test_race_specific降_form_has_600_row_damage_without_changing_other_forms(self):
        actor = make_unit(121, 0, "无尽天命·我自不休", 6586)
        enemies = [make_unit(122 + i, 1, f"敌人{i}", 9100 + i, x=i, y=1) for i in range(3)]
        engine = BattleEngine(
            [actor], enemies,
            soul0=SoulState(0, get_resonance_rule(220483)),
            soul1=SoulState(1, get_resonance_rule(220489)),
        )
        handler = get_handler_for_unit(actor.race_id, actor.name)
        spec = handler.get_skill_spec(engine, actor, True)

        self.assertEqual(type(handler).__name__, "BuxiuDescentAutoHandler")
        self.assertEqual((spec.mult_pct, spec.total_share, spec.target_mode, spec.target_count),
                         (600, True, "row", 2))
        self.assertEqual(len(handler.select_targets(engine, actor, True, spec, engine.sides[1])), 2)
        self.assertEqual(get_bwiki_auto_handler(actor.name).super_spec.mult_pct, 400)

    def test_configured_super_support_targets_only_current_soul_owner_role(self):
        actor = make_unit(126, 0, "无尽天命·我自不休", 6586, hp_max=2_000_000)
        owner = make_unit(127, 0, "神通神盾", 9101, role="神盾")
        enemy = make_unit(128, 1, "敌人", 9102)
        engine = BattleEngine(
            [actor, owner], [enemy],
            soul0=SoulState(0, get_resonance_rule(220483), owner_uid=owner.uid),
            soul1=SoulState(1, get_resonance_rule(220489)),
        )
        handler = get_handler_for_unit(actor.race_id, actor.name)

        handler.on_battle_enter(engine, actor)
        handler.on_after_cast(engine, actor, True, [])

        self.assertEqual(owner.shield_att, actor.base_hp_max)
        self.assertFalse(any(s.name == "全伤提升" for s in owner.statuses))

        owner.role = "神攻"
        engine.souls[0].owner_uid = owner.uid
        handler.on_after_cast(engine, actor, True, [])
        self.assertEqual(sum(s.value for s in owner.statuses if s.name == "全伤提升"), 6600)

    def test_descent_forces_next_soul_owner_trigger_once_per_big_round(self):
        actor = make_unit(131, 0, "无尽天命·我自不休", 6586)
        actor.flags.add("龙尊权能")
        owner = make_unit(132, 0, "己阵通灵师", 9103, role="神平衡")
        enemy = make_unit(133, 1, "敌人", 9104, hp=20_000_000, hp_max=20_000_000)
        own_soul = SoulState(0, get_resonance_rule(220483), points=4,
                             sealed_enemy_turns=2, owner_uid=owner.uid)
        enemy_soul = SoulState(1, get_resonance_rule(220489), points=9)
        engine = BattleEngine([actor, owner], [enemy], soul0=own_soul, soul1=enemy_soul)
        handler = get_handler_for_unit(actor.race_id, actor.name)
        handler.on_battle_enter(engine, actor)

        handler.on_after_cast(engine, actor, True, [])
        handler.on_after_cast(engine, actor, True, [])
        self.assertEqual(actor.skill_budgets["buxiu_descent_pending"], 1)
        engine._execute_cast(owner, fbs=False)

        self.assertEqual(enemy_soul.points, 5)
        self.assertEqual(own_soul.force_trigger_pending, 0)
        self.assertFalse(own_soul.can_trigger())
        self.assertEqual(own_soul.sealed_enemy_turns, 2)
        self.assertFalse(owner.has_status("命运骤临"))

        engine._try_trigger_resonance_chain()
        self.assertEqual(own_soul.triggered, 0)
        self.assertEqual(own_soul.force_trigger_pending, 0)
        self.assertFalse(owner.has_status("命运骤临"))

    def test_descent_forces_once_when_own_soul_is_not_sealed(self):
        actor = make_unit(134, 0, "无尽天命·我自不休", 6586)
        actor.flags.add("龙尊权能")
        owner = make_unit(135, 0, "己阵通灵师", 9103, role="神平衡")
        enemy = make_unit(138, 1, "敌人", 9104, hp=20_000_000, hp_max=20_000_000)
        own_soul = SoulState(0, get_resonance_rule(220483), points=4, owner_uid=owner.uid)
        enemy_soul = SoulState(1, get_resonance_rule(220489), points=9)
        engine = BattleEngine([actor, owner], [enemy], soul0=own_soul, soul1=enemy_soul)
        handler = get_handler_for_unit(actor.race_id, actor.name)
        handler.on_battle_enter(engine, actor)

        handler.on_after_cast(engine, actor, True, [])
        handler.on_after_cast(engine, actor, True, [])
        engine._execute_cast(owner, fbs=False)

        self.assertEqual(own_soul.force_trigger_pending, 1)
        self.assertTrue(owner.has_status("命运骤临"))
        engine._try_trigger_resonance_chain()
        self.assertEqual(own_soul.triggered, 1)

    def test_qiyun_zongheng_death_revive_has_three_use_cap(self):
        actor = make_unit(136, 0, "无尽天命·我自不休", 6586, hp=0, hp_max=1_000_000)
        actor.flags.add("气运纵横")
        actor.crit_rate = 1.00
        enemy = make_unit(137, 1, "敌人", 9105)
        engine = make_engine(actor, enemy)
        handler = get_handler_for_unit(actor.race_id, actor.name)

        for _ in range(3):
            actor.hp = 0
            handler.on_owner_death(engine, actor)

        self.assertEqual(actor.skill_budgets["buxiu_descent_revives"], 3)
        self.assertEqual(actor.hp, 450_000)
        self.assertAlmostEqual(actor.crit_rate, 0.10)

        actor.hp = 0
        handler.on_owner_death(engine, actor)
        self.assertEqual(actor.hp, 0)


class TestBudong6641ConfiguredEffects(unittest.TestCase):
    def setUp(self):
        self.actor = make_unit(151, 0, "[灵初]命尽葬神·我自不动", 6641,
                               hp=3_000_000, hp_max=5_000_000)
        self.ally = make_unit(152, 0, "葬神不息持有者", 9100,
                              hp=1_000_000, hp_max=3_000_000)
        self.ally.add_status(StatusInstance("葬神不息"))
        self.enemy = make_unit(153, 1, "敌人", 9101,
                               hp=20_000_000, hp_max=20_000_000)
        self.engine = BattleEngine(
            [self.actor, self.ally], [self.enemy],
            soul0=SoulState(0, get_resonance_rule(220483), points=4),
            soul1=SoulState(1, get_resonance_rule(220489), points=8),
        )
        self.handler = get_handler_for_unit(self.actor.race_id, self.actor.name)

    def test_super_supply_has_three_use_cap_and_heals_at_next_big_round(self):
        for _ in range(4):
            self.handler.on_after_cast(self.engine, self.actor, True, [])

        supplies = [s for s in self.actor.statuses if s.name == "生命补给"]
        self.assertEqual(len(supplies), 3)
        self.assertEqual(self.actor.hp, 3_000_000)
        self.assertEqual(self.actor.skill_budgets["budong_super_supply_uses"], 3)

        self.actor.hp = 1_000_000
        self.engine._phase_big_round_start(1)
        self.assertEqual(self.actor.hp, 5_000_000)
        self.assertFalse(any(s.name == "生命补给" for s in self.actor.statuses))

    def test_passive_transfers_at_most_three_souls_once_per_big_round(self):
        self.handler.on_after_cast(self.engine, self.actor, False, [])
        self.handler.on_after_cast(self.engine, self.actor, False, [])

        self.assertEqual(self.engine.souls[0].points, 7)
        self.assertEqual(self.engine.souls[1].points, 5)
        self.assertEqual(
            sum(s.value for s in self.ally.statuses if s.name == "生命补给"),
            2_000_000,
        )

    def test_countered_attack_drops_enemy_soul_and_non_attack_does_not(self):
        countered = HitResult("我自不动", "目标", 200, kind=DamageKind.ATTACK,
                              countered=True, target_uid=self.enemy.uid)
        not_countered = HitResult("我自不动", "目标", 200, kind=DamageKind.ATTACK,
                                  target_uid=self.enemy.uid)
        self.handler.on_after_hit(self.engine, self.actor, self.enemy, countered, False)
        self.handler.on_after_hit(self.engine, self.actor, self.enemy, not_countered, False)
        self.assertEqual(self.engine.souls[1].points, 7)

    def test_kill_supply_is_limited_per_big_round_and_requires_own_status(self):
        self.actor.add_status(StatusInstance("命尽无常"))
        killed = HitResult("我自不动", "目标", 200, died=True,
                           target_uid=self.enemy.uid)
        self.handler.on_after_hit(self.engine, self.actor, self.enemy, killed, False)
        self.handler.on_after_hit(self.engine, self.actor, self.enemy, killed, False)
        self.assertEqual(
            sum(s.value for s in self.ally.statuses if s.name == "生命补给"),
            200_000,
        )

        self.engine.current_big_round = 2
        self.handler.on_after_hit(self.engine, self.actor, self.enemy, killed, False)
        self.assertEqual(
            sum(s.value for s in self.ally.statuses if s.name == "生命补给"),
            400_000,
        )

    def test_hero_entry_selects_front_two_speedsters_and_rear_two_attackers(self):
        subject = make_unit(154, 0, "[灵初]命尽葬神·我自不动", 6641)
        speeds = [
            make_unit(155 + i, 0, f"神速{i}", 9200 + i, x=i, y=0, role="神速")
            for i in range(3)
        ]
        attacks = [
            make_unit(158 + i, 0, f"神攻{i}", 9300 + i, x=i, y=1, role="神攻")
            for i in range(3)
        ]
        enemy = make_unit(161, 1, "敌人", 9400)
        engine = BattleEngine([subject, *speeds, *attacks], [enemy],
                              hero_skills={0: 306641})

        engine._phase_battle_enter()

        self.assertEqual([u.has_status("葬神不息") for u in speeds], [True, True, False])
        self.assertEqual([u.has_status("命尽无常") for u in attacks], [False, True, True])

    def test_unique_lowest_combo_reserve_gets_death_reserve(self):
        dead = make_unit(162, 0, "[灵初]命尽葬神·我自不动", 6641, hp=0)
        dead.add_status(StatusInstance("葬神不息"), allow_while_dead=True)
        first = make_unit(163, 0, "命尽无常1", 9401)
        first.add_status(StatusInstance("命尽无常"))
        second = make_unit(164, 0, "命尽无常2", 9402)
        second.add_status(StatusInstance("命尽无常"))
        first.combo_reserve = 1
        second.combo_reserve = 2
        enemy = make_unit(165, 1, "敌人", 9403)
        engine = make_engine(dead, enemy)
        engine.sides[0].units.extend([first, second])
        self.handler.on_owner_death(engine, dead)

        self.assertEqual((first.combo_reserve, second.combo_reserve), (2, 2))

    def test_tied_death_reserve_target_is_not_guessed(self):
        dead = make_unit(166, 0, "[灵初]命尽葬神·我自不动", 6641, hp=0)
        dead.add_status(StatusInstance("葬神不息"), allow_while_dead=True)
        recipients = [make_unit(167 + i, 0, f"命尽无常{i}", 9410 + i)
                      for i in range(2)]
        for recipient in recipients:
            recipient.add_status(StatusInstance("命尽无常"))
        enemy = make_unit(169, 1, "敌人", 9420)
        engine = make_engine(dead, enemy)
        engine.sides[0].units.extend(recipients)
        self.handler.on_owner_death(engine, dead)

        self.assertEqual([u.combo_reserve for u in recipients], [0, 0])
        self.assertFalse(any(k.startswith("budong_death_reserve_r")
                             for k in dead.skill_budgets))


if __name__ == "__main__":
    unittest.main()

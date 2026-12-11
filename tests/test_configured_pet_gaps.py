import unittest

from engine.damage import HitResult
from engine.models import Unit
from engine.runner import BattleEngine
from engine.soul import SoulState, get_resonance_rule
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


class TestBogaqiu7342ConfiguredAbsorb(unittest.TestCase):
    def test_super_absorbs_soul_independently_of_three_shield_uses(self):
        actor = make_unit(1, 0, "[灵初]渊尽诡述·薄伽丘", 7342, hp_max=10)
        enemy = make_unit(2, 1, "敌人", 9000)
        engine = make_engine(actor, enemy, enemy_soul=5)
        handler = get_handler_for_unit(actor.race_id, actor.name)

        self.assertEqual(handler.super_absorb_soul, 2)
        for _ in range(4):
            handler.on_after_cast(engine, actor, True, [])

        self.assertEqual(actor.shield_att, 15)
        self.assertEqual(actor.skill_budgets["bwiki_super_cnt"], 3)
        self.assertEqual(engine.souls[0].points, 5)
        self.assertEqual(engine.souls[1].points, 0)

    def test_super_absorb_transfers_only_available_enemy_soul(self):
        actor = make_unit(11, 0, "[灵初]渊尽诡述·薄伽丘", 7342)
        enemy = make_unit(12, 1, "敌人", 9000)
        engine = make_engine(actor, enemy, own_soul=3, enemy_soul=1)
        handler = get_handler_for_unit(actor.race_id, actor.name)

        handler.on_after_cast(engine, actor, True, [])

        self.assertEqual(engine.souls[0].points, 4)
        self.assertEqual(engine.souls[1].points, 0)


class TestKaya7217ConfiguredSoulMechanics(unittest.TestCase):
    def setUp(self):
        self.actor = make_unit(21, 0, "[灵初]森域灵汐·卡雅", 7217)
        self.enemy = make_unit(22, 1, "敌人", 9000)
        self.engine = make_engine(self.actor, self.enemy, own_soul=1, enemy_soul=10)
        self.handler = get_handler_for_unit(self.actor.race_id, self.actor.name)

    def test_super_absorbs_two_enemy_souls(self):
        self.handler.on_after_cast(self.engine, self.actor, True, [])

        self.assertEqual(self.engine.souls[0].points, 3)
        self.assertEqual(self.engine.souls[1].points, 8)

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


class TestYinzhi6722RoundResources(unittest.TestCase):
    def test_native_flat_reduction_and_first_three_round_resources(self):
        actor = make_unit(31, 0, "[灵初]乐律神音·音织", 6722, hp_max=4503)
        enemy = make_unit(32, 1, "敌人", 9000)
        engine = make_engine(actor, enemy)
        handler = get_handler_for_unit(actor.race_id, actor.name)

        engine._phase_battle_enter()
        self.assertEqual(actor.flat_reduce, 4500)
        self.assertEqual(actor.shield_att, 0)
        self.assertEqual(actor.block_point, 0)

        for big_round in (1, 2, 3):
            handler.on_big_round_start(engine, actor, big_round)

        self.assertEqual(actor.shield_att, 4050)
        self.assertEqual(actor.block_point, 1200)

        handler.on_big_round_start(engine, actor, 4)
        self.assertEqual(actor.shield_att, 4050)
        self.assertEqual(actor.block_point, 1200)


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


if __name__ == "__main__":
    unittest.main()

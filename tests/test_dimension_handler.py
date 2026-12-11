import unittest

from engine.damage import HitResult
from engine.hero_skills import DIMENSION_HERO_SKILL, on_big_round_start as hero_on_big_round_start
from engine.models import DamageKind, StatusInstance, Unit
from engine.runner import BattleEngine
from engine.soul import SoulState, get_resonance_rule
from engine.skills.bwiki_auto import get_bwiki_auto_handler


def make_unit(uid, race_id, name, team=0, attr="25", **kwargs):
    return Unit(
        uid=uid,
        race_id=race_id,
        name=name,
        team_id=team,
        x=uid % 3,
        y=0,
        attr=attr,
        hp=kwargs.pop("hp", 1_000_000),
        hp_max=kwargs.pop("hp_max", 1_000_000),
        base_hp_max=kwargs.pop("base_hp_max", 1_000_000),
        **kwargs,
    )


def hit(kind=DamageKind.ATTACK, *, hp_damage=0, immune=False, dodged=False):
    return HitResult(
        attacker="attacker",
        target="target",
        mult_pct=100.0,
        kind=kind,
        to_hp=hp_damage,
        immune=immune,
        dodged=dodged,
    )


class DimensionHandlerTests(unittest.TestCase):
    def test_hero_skill_grants_nonstacking_status_only_with_five_qualifying_units(self):
        body = make_unit(1, 7502, "[灵初]执御次元·龙尊", attr="25")
        allies = [
            make_unit(2, 8002, "ally2", attr="27"),
            make_unit(3, 8003, "ally3", attr="25"),
            make_unit(4, 8004, "ally4", attr="27"),
        ]
        contract = make_unit(5, 8005, "contract", attr="25", is_contract=True)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([body, *allies, contract], [enemy], hero_skills={0: DIMENSION_HERO_SKILL})
        engine.current_big_round = 1

        hero_on_big_round_start(engine, 0)
        self.assertFalse(body.has_status("执御次元"))

        fifth = make_unit(6, 8006, "ally6", attr="27")
        engine.sides[0].units.append(fifth)
        hero_on_big_round_start(engine, 0)
        self.assertEqual(body.status_stacks("执御次元"), 1)

        engine.current_big_round = 2
        hero_on_big_round_start(engine, 0)
        self.assertEqual(body.status_stacks("执御次元"), 1)
        body.statuses = [s for s in body.statuses if s.name != "执御次元"]
        engine.current_big_round = 4
        hero_on_big_round_start(engine, 0)
        self.assertFalse(body.has_status("执御次元"))

    def test_super_grants_three_immunity_charges_and_three_enemy_turn_focus(self):
        body = make_unit(1, 7502, "[灵初]执御次元·龙尊")
        engine = BattleEngine([body], [make_unit(9, 9000, "enemy", team=1)])
        handler = get_bwiki_auto_handler("执御次元·龙尊")

        for count in (1, 2, 3):
            handler.on_after_cast(engine, body, is_super=True, results=[])
            self.assertEqual(body.no_damage, count)
            self.assertEqual(body.focus_enemy_pr_left, 3)
        self.assertEqual(body.skill_budgets["bwiki_super_cnt"], 3)
        handler.on_after_cast(engine, body, is_super=True, results=[])
        self.assertEqual(body.no_damage, 3)

    def test_real_zero_hp_loss_attack_triggers_twice_per_big_round(self):
        body = make_unit(1, 7502, "[灵初]执御次元·龙尊")
        attacker = make_unit(9, 9000, "attacker", team=1)
        enemy_soul = SoulState(1, get_resonance_rule(220459), points=20)
        engine = BattleEngine([body], [attacker], soul1=enemy_soul)
        handler = get_bwiki_auto_handler("执御次元·龙尊")

        for _ in range(2):
            handler.on_being_hit(engine, body, attacker, hit(), is_super=False)
        self.assertEqual(enemy_soul.points, 12)
        handler.on_being_hit(engine, body, attacker, hit(), is_super=False)
        self.assertEqual(enemy_soul.points, 12)

        engine.current_big_round = 2
        handler.on_being_hit(engine, body, attacker, hit(), is_super=False)
        self.assertEqual(enemy_soul.points, 8)

    def test_no_soul_drain_for_immunity_miss_nonattack_or_assist(self):
        body = make_unit(1, 7502, "[灵初]执御次元·龙尊")
        attacker = make_unit(9, 9000, "attacker", team=1)
        envoy = make_unit(10, 9001, "envoy", team=1, is_envoy=True)
        enemy_soul = SoulState(1, get_resonance_rule(220459), points=20)
        engine = BattleEngine([body], [attacker], soul1=enemy_soul)
        handler = get_bwiki_auto_handler("执御次元·龙尊")

        handler.on_being_hit(engine, body, attacker, hit(immune=True), is_super=False)
        handler.on_being_hit(engine, body, attacker, hit(dodged=True), is_super=False)
        handler.on_being_hit(engine, body, attacker, hit(kind=DamageKind.FIXED), is_super=False)
        handler.on_being_hit(engine, body, envoy, hit(), is_super=False)
        engine._in_order_assist = True
        handler.on_being_hit(engine, body, attacker, hit(), is_super=False)

        self.assertEqual(enemy_soul.points, 20)
        self.assertFalse(body.skill_budgets)

    def test_third_cumulative_resonance_consumes_status_once(self):
        body = make_unit(1, 7502, "[灵初]执御次元·龙尊")
        owner = make_unit(2, 8002, "soul owner")
        own_soul = SoulState(0, get_resonance_rule(220459))
        engine = BattleEngine([body, owner], [make_unit(9, 9000, "enemy", team=1)], soul0=own_soul)
        handler = get_bwiki_auto_handler("执御次元·龙尊")
        body.add_status(StatusInstance("执御次元"))

        own_soul.triggered = 2
        handler.on_ally_resonance(engine, body, owner)
        self.assertEqual(body.no_damage, 0)
        self.assertTrue(body.has_status("执御次元"))

        own_soul.triggered = 3
        handler.on_ally_resonance(engine, body, owner)
        self.assertEqual(body.no_damage, 2)
        self.assertEqual(body.focus_enemy_pr_left, 2)
        self.assertFalse(body.has_status("执御次元"))

        handler.on_ally_resonance(engine, body, owner)
        self.assertEqual(body.no_damage, 2)


if __name__ == "__main__":
    unittest.main()

import random
import unittest

from engine.models import StatusInstance, Unit
from engine.runner import BattleEngine
from engine.skills.bwiki_auto import get_bwiki_auto_handler


def make_unit(uid, race_id, name, team=0, **kwargs):
    return Unit(
        uid=uid,
        race_id=race_id,
        name=name,
        team_id=team,
        x=uid % 3,
        y=0,
        hp=kwargs.pop("hp", 1_000_000),
        hp_max=kwargs.pop("hp_max", 1_000_000),
        base_hp_max=kwargs.pop("base_hp_max", 1_000_000),
        **kwargs,
    )


class FullmoonHandlerTests(unittest.TestCase):
    def test_entry_marks_only_living_eligible_allies_and_gives_two_charges(self):
        body = make_unit(
            1, 6789, "[灵初]因缘自渡·满月", base_crit_rate=1.40, crit_rate=1.40
        )
        summon = make_unit(2, 6561, "[灵初]圣绽希望·夏因", role="神平衡")
        superhero = make_unit(3, 7502, "[灵初]执御次元·龙尊", role="神盾")
        gold = make_unit(4, 6547, "[灵初]千金铸运·金玉", role="神攻")
        healer = make_unit(5, 6995, "[灵初]长生济世·药郎", role="神攻")
        green = make_unit(6, 7094, "[灵初]壮志承运·青云", role="神攻")
        unrelated = make_unit(7, 9001, "[灵初]无关精灵")
        dead_summon = make_unit(8, 6561, "[灵初]圣绽希望·夏因", hp=0)
        contract_gold = make_unit(
            9, 6547, "[灵初]千金铸运·金玉", is_contract=True
        )
        enemy = make_unit(10, 9000, "enemy", team=1)
        engine = BattleEngine(
            [body, summon, superhero, gold, healer, green, unrelated, dead_summon, contract_gold],
            [enemy],
        )
        handler = get_bwiki_auto_handler("因缘自渡·满月")

        handler.on_battle_enter(engine, body)

        self.assertEqual(body.skill_budgets["fullmoon_entry_crit_charges"], 2)
        self.assertEqual(body.entry_snapshot["fullmoon_marked_uids"], [2, 3, 4, 5, 6])
        for ally in (summon, superhero, gold, healer, green):
            self.assertTrue(ally.has_status("因缘果报"), ally.name)
        for ally in (unrelated, dead_summon, contract_gold):
            self.assertFalse(ally.has_status("因缘果报"), ally.name)
        stealth = next(s for s in body.statuses if s.name == "隐身")
        self.assertEqual((stealth.remaining_turns, stealth.timing_unit), (1, "big_round"))

    def test_entry_crit_threshold_is_inclusive_and_charges_are_limited_to_two_casts(self):
        body = make_unit(1, 6789, "[灵初]因缘自渡·满月", base_crit_rate=1.399)
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([body], [enemy])
        handler = get_bwiki_auto_handler("因缘自渡·满月")

        handler.on_battle_enter(engine, body)
        self.assertEqual(body.skill_budgets.get("fullmoon_entry_crit_charges", 0), 0)

        charged = make_unit(2, 6789, "[灵初]因缘自渡·满月", base_crit_rate=1.40)
        engine2 = BattleEngine([charged], [make_unit(10, 9000, "enemy", team=1)])
        handler.on_battle_enter(engine2, charged)
        self.assertEqual(charged.skill_budgets["fullmoon_entry_crit_charges"], 2)
        for remaining in (1, 0):
            handler.on_before_cast(engine2, charged, is_super=False, targets=[])
            self.assertEqual(charged.get_crit_charge(), 1.0)
            self.assertEqual(charged.skill_budgets["fullmoon_entry_crit_charges"], remaining)
            charged.statuses = [s for s in charged.statuses if s.timing_unit != "casts"]
        handler.on_before_cast(engine2, charged, is_super=False, targets=[])
        self.assertEqual(charged.get_crit_charge(), 0.0)

    def test_super_crit_upgrades_only_when_nonempty_marked_roster_is_dead(self):
        body = make_unit(1, 6789, "[灵初]因缘自渡·满月", base_crit_rate=0.1)
        alive = make_unit(2, 6561, "[灵初]圣绽希望·夏因")
        dead = make_unit(3, 6547, "[灵初]千金铸运·金玉", hp=0)
        engine = BattleEngine([body, alive, dead], [make_unit(9, 9000, "enemy", team=1)])
        handler = get_bwiki_auto_handler("因缘自渡·满月")
        body.entry_snapshot["fullmoon_marked_uids"] = [alive.uid, dead.uid]

        handler.on_before_cast(engine, body, is_super=True, targets=[])
        self.assertEqual(body.get_crit_charge(), 0.5)
        body.statuses = [s for s in body.statuses if s.timing_unit != "casts"]

        alive.hp = 0
        handler.on_before_cast(engine, body, is_super=True, targets=[])
        self.assertEqual(body.get_crit_charge(), 1.0)

    def test_marked_ally_true_death_grants_one_fate_charge(self):
        body = make_unit(1, 6789, "[灵初]因缘自渡·满月")
        marked = make_unit(2, 6561, "[灵初]圣绽希望·夏因")
        marked.add_status(
            StatusInstance("因缘果报", source_unit_id=body.uid, source_team_id=body.team_id)
        )
        marked.hp = 0
        enemy = make_unit(9, 9000, "enemy", team=1)
        engine = BattleEngine([body, marked], [enemy])
        handler = get_bwiki_auto_handler("因缘自渡·满月")

        engine._handle_true_deaths([marked])
        self.assertEqual(body.skill_budgets["fullmoon_fate_power"], 1)
        self.assertFalse(marked.has_status("因缘果报"))
        engine._handle_true_deaths([marked])
        self.assertEqual(body.skill_budgets["fullmoon_fate_power"], 1)

        engine.rng = random.Random(1)
        spec = handler.get_skill_spec(engine, body, is_super=True)
        self.assertEqual(spec.instant_kill_flat, 3_999_999.0)
        self.assertEqual(body.skill_budgets["fullmoon_fate_power"], 0)

    def test_failed_fate_roll_adds_one_extra_fifty_percent_charge(self):
        body = make_unit(1, 6789, "[灵初]因缘自渡·满月")
        engine = BattleEngine([body], [make_unit(9, 9000, "enemy", team=1)])
        handler = get_bwiki_auto_handler("因缘自渡·满月")
        body.skill_budgets["fullmoon_fate_power"] = 1
        engine.rng = random.Random(2)

        spec = handler.get_skill_spec(engine, body, is_super=True)
        handler.on_before_cast(engine, body, is_super=True, targets=[])

        self.assertEqual(spec.instant_kill_flat, 0.0)
        self.assertEqual(body.skill_budgets["fullmoon_fate_power"], 0)
        self.assertEqual(body.skill_budgets["fullmoon_fate_crit_pending"], 0)
        self.assertEqual(
            sum(s.value for s in body.statuses if s.name == "暴击蓄力"),
            1.0,
        )


if __name__ == "__main__":
    unittest.main()

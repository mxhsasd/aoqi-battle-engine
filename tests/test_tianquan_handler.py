import unittest

from engine.models import Unit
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


class TianquanHandlerTests(unittest.TestCase):
    def _battle(self):
        body = make_unit(1, 6711, "[灵初]御鼎龙尊·圣主", role="神盾")
        shield_contract = make_unit(
            2, 7502, "[灵初]执御次元·龙尊", role="神盾", is_contract=True
        )
        attack_contract = make_unit(
            3, 7482, "[灵初]极耀涤穹·龙尊", role="神攻", is_contract=True
        )
        enemy = make_unit(9, 9000, "enemy", team=1)
        return body, shield_contract, attack_contract, BattleEngine(
            [body, shield_contract, attack_contract], [enemy]
        )

    def test_contract_entry_effects_match_contract_roles(self):
        body, shield_contract, attack_contract, engine = self._battle()
        handler = get_bwiki_auto_handler("御鼎龙尊·圣主")

        handler.on_battle_enter(engine, body)

        self.assertEqual(body.flat_reduce, 2000)
        self.assertEqual(shield_contract.flat_reduce, 2000)
        self.assertEqual(attack_contract.flat_reduce, 0)
        self.assertEqual(body.full_boost, 2000)
        self.assertEqual(attack_contract.full_boost, 2000)
        self.assertEqual(shield_contract.full_boost, 0)

    def test_entry_effects_require_a_matching_owned_contract(self):
        body = make_unit(1, 6711, "[灵初]御鼎龙尊·圣主", role="神盾")
        unrelated = make_unit(
            2, 9001, "[灵初]无关契约", role="神攻", is_contract=True
        )
        engine = BattleEngine([body, unrelated], [make_unit(9, 9000, "enemy", team=1)])

        get_bwiki_auto_handler("御鼎龙尊·圣主").on_battle_enter(engine, body)

        self.assertEqual(body.flat_reduce, 0)
        self.assertEqual(body.full_boost, 0)
        self.assertEqual(unrelated.full_boost, 0)

    def test_supply_runs_on_first_three_big_round_starts(self):
        body, _, _, engine = self._battle()
        handler = get_bwiki_auto_handler("御鼎龙尊·圣主")
        handler.on_battle_enter(engine, body)

        for big_round in (1, 2, 3):
            body.hp = 500_000
            handler.on_big_round_start(engine, body, big_round)
            self.assertEqual(body.hp, 1_000_000)

        body.hp = 500_000
        handler.on_big_round_start(engine, body, 4)
        self.assertEqual(body.hp, 500_000)

    def test_tianquan_waits_two_enemy_turns_and_consumes_once(self):
        body, shield_contract, attack_contract, engine = self._battle()
        handler = get_bwiki_auto_handler("御鼎龙尊·圣主")

        handler.on_after_cast(engine, body, is_super=True, results=[])
        self.assertEqual(body.shield_att, 1_000_000)
        self.assertEqual(body.focus, "集中·全体")
        self.assertEqual(body.focus_enemy_pr_left, 2)
        self.assertEqual(body.skill_budgets["tianquan_ready"], 1)
        self.assertEqual(shield_contract.shield_att, 0)
        self.assertEqual(attack_contract.combo_ready, [])

        engine._tick_statuses_on_full_turn_end(1)
        self.assertEqual(shield_contract.shield_att, 0)
        self.assertEqual(attack_contract.combo_ready, [])
        engine._tick_statuses_on_full_turn_end(1)
        self.assertEqual(shield_contract.shield_att, 500_000)
        self.assertEqual(len(attack_contract.combo_ready), 1)

        handler.on_after_cast(engine, body, is_super=True, results=[])
        self.assertFalse(body.has_status("天权圣令"))
        engine._tick_statuses_on_full_turn_end(1)
        engine._tick_statuses_on_full_turn_end(1)
        self.assertEqual(shield_contract.shield_att, 500_000)
        self.assertEqual(len(attack_contract.combo_ready), 1)

    def test_tianquan_requires_remaining_spirit_shield(self):
        body, shield_contract, attack_contract, engine = self._battle()
        handler = get_bwiki_auto_handler("御鼎龙尊·圣主")
        handler.on_after_cast(engine, body, is_super=True, results=[])
        body.shield_att = 0

        engine._tick_statuses_on_full_turn_end(1)
        engine._tick_statuses_on_full_turn_end(1)

        self.assertEqual(shield_contract.shield_att, 0)
        self.assertEqual(attack_contract.combo_ready, [])


if __name__ == "__main__":
    unittest.main()

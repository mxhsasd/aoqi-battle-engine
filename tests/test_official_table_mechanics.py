import unittest

from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.core_pets import JiOriginHandler, JiZhiyuanHandler


def make_unit(uid, team, name, race_id, *, attr="27", hp=1_000_000, hp_max=1_000_000,
              base_hp_max=None, x=0, y=0, is_contract=False):
    unit = Unit(
        uid=uid,
        team_id=team,
        name=name,
        race_id=race_id,
        attr=attr,
        hp=hp,
        hp_max=hp_max,
        base_hp_max=hp_max if base_hp_max is None else base_hp_max,
        atk=100_000,
        x=x,
        y=y,
        crit_rate=0.5,
        is_contract=is_contract,
    )
    return unit


class OfficialTableMechanicTests(unittest.TestCase):
    def test_7396_entry_grants_three_round_conversion_status_without_changing_attrs(self):
        ji = make_unit(1, 0, "[灵初]至元御寰·极", 7396)
        teammate = make_unit(2, 0, "无极队友", 9002, attr="27")
        non_wuji = make_unit(3, 0, "神光队友", 9003, attr="25")
        enemy = make_unit(4, 1, "敌人", 9004)
        engine = BattleEngine([ji, teammate, non_wuji], [enemy])

        engine._phase_battle_enter()

        for unit in (ji, teammate):
            status = next(s for s in unit.statuses if s.name == "至元御寰")
            self.assertEqual((status.remaining_turns, status.timing_unit), (3, "big_round"))
            self.assertTrue(unit.has_status("元素活化"))
            self.assertEqual(unit.attr, "27")
        self.assertFalse(non_wuji.has_status("至元御寰"))
        self.assertFalse(non_wuji.has_status("元素活化"))

        engine.current_big_round = 1
        JiZhiyuanHandler().on_after_cast(engine, ji, False, [])
        self.assertEqual(ji.skill_budgets["wuji_lingli_layers"], 1)
        self.assertEqual(teammate.skill_budgets.get("wuji_lingli_layers", 0), 0)

    def test_7396_vigour_immunity_does_not_extend_to_teammates(self):
        def cast_at(defender, teammate):
            attacker = make_unit(60, 1, "弧光", 5992)
            attacker.vigour = 100
            attacker.hit_rate = 10
            defender.vigour = 110
            teammate.x = 1
            engine = BattleEngine([defender, teammate], [attacker])
            engine._phase_battle_enter()
            engine._execute_cast(attacker)
            return defender.vigour, attacker.vigour

        self.assertEqual(cast_at(
            make_unit(61, 0, "[灵初]至元御寰·极", 7396),
            make_unit(62, 0, "[灵初]无极队友", 9002),
        ), (110, 0))
        self.assertEqual(cast_at(
            make_unit(61, 0, "[灵初]无极队友", 9002),
            make_unit(62, 0, "[灵初]至元御寰·极", 7396),
        ), (10, 100))

    def test_7532_elemental_or_king_contract_supplies_seventy_five_percent_for_rounds_1_to_3(self):
        for contract_name in ("元素师·极", "王者·极"):
            with self.subTest(contract=contract_name):
                ji = make_unit(10, 0, "[灵初]万始归终·极", 7532, hp=200_000)
                contract = make_unit(11, 0, f"[灵初]{contract_name}", 7201,
                                     hp=100_000, hp_max=500_000, is_contract=True)
                unrelated_contract = make_unit(12, 0, "其他契约", 7202,
                                               hp=100_000, hp_max=500_000, is_contract=True)
                engine = BattleEngine([ji, contract, unrelated_contract],
                                      [make_unit(13, 1, "敌人", 9004)])
                engine._phase_battle_enter()
                for big_round in (1, 2, 3):
                    engine._phase_big_round_start(big_round)
                    for ally in (ji, contract):
                        supply = next(s for s in ally.statuses if s.name == "生命补给")
                        self.assertEqual(supply.value, 0.75)
                        self.assertEqual(supply.meta.get("mode"), "pct")
                    self.assertFalse(any(s.name == "生命补给" for s in unrelated_contract.statuses))
                    ji.hp = 200_000
                    contract.hp = 100_000
                    unrelated_contract.hp = 100_000
                    engine._tick_statuses_on_full_turn_end(0)

                engine._phase_big_round_start(4)
                self.assertEqual((ji.hp, contract.hp, unrelated_contract.hp),
                                 (950_000, 475_000, 100_000))
                self.assertFalse(any(s.name == "生命补给" for s in ji.statuses))
                self.assertFalse(any(s.name == "生命补给" for s in contract.statuses))

    def test_7532_unsupported_contract_does_not_receive_75_percent_supply(self):
        ji = make_unit(20, 0, "[灵初]万始归终·极", 7532, hp=200_000)
        contract = make_unit(21, 0, "[灵初]至元御寰·极", 7396,
                             hp=100_000, hp_max=500_000, is_contract=True)
        engine = BattleEngine([ji, contract], [make_unit(22, 1, "敌人", 9004)])
        engine._phase_battle_enter()

        JiOriginHandler().on_big_round_start(engine, ji, 1)

        self.assertEqual((ji.hp, contract.hp), (200_000, 100_000))

    def test_7396_does_not_apply_conversion_status_when_not_entering_with_7396(self):
        ally = make_unit(30, 0, "无极队友", 9002, attr="27")
        enemy = make_unit(31, 1, "敌人", 9004)
        BattleEngine([ally], [enemy])._phase_battle_enter()

        self.assertFalse(ally.has_status("至元御寰"))

if __name__ == "__main__":
    unittest.main()

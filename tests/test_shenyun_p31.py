"""P3 第 651 批：5436 尼莫妮 / 5767 伊桑。"""

from __future__ import annotations

import unittest

from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.registry import get_handler_for_unit
from engine.soul import ResonanceRule, SoulState


def make_unit(uid: int, race_id: int, name: str, *, team=0, x=0, y=0,
              hp=10000, role="神平衡", attr="神光") -> Unit:
    return Unit(
        uid=uid, race_id=race_id, name=name, team_id=team, x=x, y=y,
        hp=hp, hp_max=hp, base_hp_max=hp, atk=1000.0, patk=1000.0, matk=1000.0,
        pdef=0.0, mdef=0.0, attr=attr, role=role,
    )


def make_engine(*units: Unit) -> BattleEngine:
    rule = ResonanceRule(name="test", pbid=0, threshold=8)
    return BattleEngine(
        [u for u in units if u.team_id == 0],
        [u for u in units if u.team_id == 1],
        SoulState(team_id=0, rule=rule, points=0),
        SoulState(team_id=1, rule=rule, points=0),
    )


class ShenyunP31Tests(unittest.TestCase):
    def test_nemo_entry_and_big_round(self):
        unit = make_unit(1, 5436, "伟大航路·尼莫妮")
        engine = make_engine(unit)
        handler = get_handler_for_unit(5436, "伟大航路·尼莫妮")
        handler.on_battle_enter(engine, unit)
        handler.on_big_round_start(engine, unit, 1)
        self.assertIn("免疫控制", unit.flags)
        self.assertEqual(unit.skill_budgets["p31_nemo_spirit"], 0)
        handler.on_big_round_start(engine, unit, 2)
        self.assertEqual(unit.skill_budgets["p31_nemo_spirit"], 1)

    def test_nemo_resonance_four_eight(self):
        unit = make_unit(1, 5436, "伟大航路·尼莫妮")
        engine = make_engine(unit)
        handler = get_handler_for_unit(5436, "伟大航路·尼莫妮")
        engine._last_soul_spent = 8
        handler.on_resonance(engine, unit)
        self.assertEqual(unit.combo_ready, ["p31_nemo"])
        self.assertEqual(unit.no_damage, 1)
        self.assertTrue(unit.has_status("嘲讽"))

    def test_nemo_twelve_revives_row_front(self):
        unit = make_unit(1, 5436, "伟大航路·尼莫妮")
        front = make_unit(2, 2001, "前排", y=1)
        back = make_unit(3, 2002, "后排", x=1, y=1)
        front.hp = 0
        back.hp = 0
        engine = make_engine(unit, front, back)
        handler = get_handler_for_unit(5436, "伟大航路·尼莫妮")
        engine._last_soul_spent = 12
        handler.on_resonance(engine, unit)
        self.assertTrue(front.alive)
        self.assertFalse(back.alive)

    def test_isan_selects_highest_hp_max(self):
        unit = make_unit(1, 5767, "奇梦筑界·伊桑", role="神攻")
        low = make_unit(2, 2001, "低血上限", team=1, hp=500)
        high = make_unit(3, 2002, "高血上限", team=1, hp=20000)
        engine = make_engine(unit, low, high)
        handler = get_handler_for_unit(5767, "奇梦筑界·伊桑")
        spec = handler.get_skill_spec(engine, unit, False)
        targets = handler.select_targets(engine, unit, False, spec, engine.sides[1])
        self.assertEqual(targets, [high])

    def test_isan_full_hp_adds_damage(self):
        unit = make_unit(1, 5767, "奇梦筑界·伊桑", role="神攻")
        target = make_unit(2, 2001, "满血", team=1)
        engine = make_engine(unit, target)
        handler = get_handler_for_unit(5767, "奇梦筑界·伊桑")
        handler.on_before_cast(engine, unit, False, [target])
        self.assertTrue(unit.has_status("伤害提升"))

    def test_isan_resonance_buffs(self):
        unit = make_unit(1, 5767, "奇梦筑界·伊桑", role="神攻")
        engine = make_engine(unit)
        handler = get_handler_for_unit(5767, "奇梦筑界·伊桑")
        engine._last_soul_spent = 12
        handler.on_resonance(engine, unit)
        self.assertIn("攻击无视免疫", unit.flags)
        self.assertIn("无视保命", unit.flags)
        self.assertEqual(unit.dmg_amp, 3.0)


if __name__ == "__main__":
    unittest.main()

"""P3 第 653 批：5847 夏因 / 5887、5895 法纳斯。"""

from __future__ import annotations

import unittest

from engine.models import Unit
from engine.runner import BattleEngine
from engine.skills.registry import get_handler_for_unit
from engine.soul import ResonanceRule, SoulState


def make_unit(uid: int, race_id: int, name: str, *, team=0, x=0, y=0,
              hp=10000, role="神攻", attr="神光") -> Unit:
    return Unit(
        uid=uid, race_id=race_id, name=name, team_id=team, x=x, y=y,
        hp=hp, hp_max=hp, base_hp_max=hp, atk=1000.0, patk=1000.0, matk=1000.0,
        pdef=0.0, mdef=0.0, attr=attr, role=role,
    )


def make_engine(*units: Unit) -> BattleEngine:
    rule = ResonanceRule(name="test", pbid=0, threshold=9)
    return BattleEngine(
        [u for u in units if u.team_id == 0],
        [u for u in units if u.team_id == 1],
        SoulState(team_id=0, rule=rule, points=0),
        SoulState(team_id=1, rule=rule, points=4),
    )


class ShenyunP33Tests(unittest.TestCase):
    def test_xiyin_absorbs_soul_and_buffs_emissary(self):
        unit = make_unit(1, 5847, "神铸希望·夏因")
        emissary = make_unit(2, 2001, "神使", y=1)
        emissary.flags.add("神使")
        emissary.vigour = 30
        engine = make_engine(unit, emissary)
        unit.flags.add("龙尊权能")
        handler = get_handler_for_unit(5847, "神铸希望·夏因")
        handler.on_battle_enter(engine, unit)
        handler.on_after_cast(engine, unit, True, [])
        self.assertEqual(engine.souls[1].points, 2)
        self.assertEqual(emissary.vigour, emissary.vigour_max)
        self.assertEqual(emissary.combo_ready, ["p33_emissary"])
        self.assertIn("希望领域", unit.flags)

    def test_xiyin_three_wishes_revive(self):
        unit = make_unit(1, 5847, "神铸希望·夏因")
        engine = make_engine(unit)
        unit.flags.add("希望领域")
        handler = get_handler_for_unit(5847, "神铸希望·夏因")
        unit.skill_budgets["p33_wish"] = 2
        handler.on_resonance(engine, unit)
        self.assertEqual(unit.skill_budgets["p33_wish"], 0)
        self.assertTrue(any(r.name == "复生·Ⅲ" for r in unit.death_revives))

    def test_fanas_decay_consumes_use(self):
        unit = make_unit(1, 5887, "逝灭无生·法纳斯")
        target = make_unit(2, 2001, "敌", team=1)
        engine = make_engine(unit, target)
        handler = get_handler_for_unit(5887, "逝灭无生·法纳斯")
        handler.on_battle_enter(engine, unit)
        handler.on_before_cast(engine, unit, False, [target])
        self.assertTrue(target.has_status("疗愈衰减"))
        self.assertEqual(unit.skill_budgets["p33_fanas_decay_uses"], 1)

    def test_fanas_dodge_stacks(self):
        unit = make_unit(1, 5887, "逝灭无生·法纳斯", y=1)
        unit.vigour = 0
        front = make_unit(2, 2001, "前排", y=0)
        engine = make_engine(unit, front)
        handler = get_handler_for_unit(5887, "逝灭无生·法纳斯")
        handler.on_after_cast(engine, unit, False, [])
        self.assertEqual(unit.status_stacks("沉着闪避"), 2)
        self.assertEqual(front.status_stacks("沉着闪避"), 1)

    def test_fanas_resonance_combo(self):
        unit = make_unit(1, 5887, "逝灭无生·法纳斯", y=1)
        unit.vigour = 0
        ally = make_unit(2, 2001, "后排", y=0)
        ally.vigour = 100
        engine = make_engine(unit, ally)
        handler = get_handler_for_unit(5887, "逝灭无生·法纳斯")
        handler.on_resonance(engine, unit)
        self.assertEqual(ally.combo_ready, ["p33_fanas"])
        self.assertEqual(unit.hp, unit.hp_max)


if __name__ == "__main__":
    unittest.main()

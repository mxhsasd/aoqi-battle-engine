"""神运 P3 第 643 批：7740/7748。

其余 6913/7056/7264/7514/7546/6567 已有自动或专属 handler，不能重复覆盖。
"""

from __future__ import annotations

from typing import List

from ..models import Unit, normalize_attr
from .registry import SkillHandler, register_race
from .shenyun_p5 import _add_status, _allies, _enemies, _shield


def _attr_allies(engine, unit: Unit, attr: str) -> List[Unit]:
    return [u for u in _allies(engine, unit)
            if normalize_attr(u.attr) == normalize_attr(attr)]


@register_race(7740)
class ShenyunBingling7740Handler(SkillHandler):
    CNAME = "霜冕极魄·冰灵王"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("灵初被动")
        for contract in engine.sides[unit.team_id].hidden_contracts():
            _add_status(contract, "伤害提升·20%", value=0.2, turns=None,
                        source=unit, polarity="buff")
            _add_status(contract, "受伤降低·20%", value=0.2, turns=None,
                        source=unit, polarity="buff")
            _add_status(contract, "霜冕极魄", turns=None, source=unit, polarity="buff")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if int(unit.skill_budgets.get("p23_7740_guard", 0)) < 3:
            unit.skill_budgets["p23_7740_guard"] = int(
                unit.skill_budgets.get("p23_7740_guard", 0)) + 1
            _add_status(unit, "受伤降低·60%", value=0.6, turns=6,
                        source=unit, polarity="buff")
            _shield(unit, unit, 1.0)
        if int(unit.skill_budgets.get("p23_7740_reserve", 0)) < 3:
            contract = next((u for u in engine.sides[unit.team_id].units
                             if u.is_contract and u.has_status("霜冕极魄")), None)
            if contract is not None:
                unit.skill_budgets["p23_7740_reserve"] = int(
                    unit.skill_budgets.get("p23_7740_reserve", 0)) + 1
                engine.grant_combo_reserve(contract, 1)


@register_race(7748)
class ShenyunDishitian7748Handler(SkillHandler):
    CNAME = "凛矢天骥·帝释天"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("灵初被动")
        attrs = [u for u in _allies(engine, unit)
                 if normalize_attr(u.attr) in ("神水", "神无极")]
        if len(attrs) >= 5:
            for u in attrs:
                if u.has_status("变身") or "变身" in u.flags:
                    _add_status(u, "凌霄御骥", turns=None, source=unit, polarity="buff")
        for u in _attr_allies(engine, unit, "神水"):
            _add_status(u, "元素活化", turns=None, source=unit, polarity="buff")

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if unit.has_status("变身") or "变身" in unit.flags:
            return
        candidates = [u for u in _enemies(engine, unit) if u.y == unit.y]
        if not candidates:
            return
        template = max(candidates, key=lambda u: (u.x, u.uid))
        from ..transform import transform_to
        transform_to(unit, template.race_id, skill_ids=dict(template.skill_ids),
                     name=template.name, hp_max=template.hp_max, inherit_hp_ratio=True,
                     reason="凛矢天骥变身", engine=engine)
        unit.flags.add("变身")
        _add_status(unit, "变身", turns=None, source=unit, polarity="buff")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if unit.has_status("变身") or "变身" in unit.flags:
            return
        engine.grant_combo(unit, source_id=7748)
        engine.grant_combo_reserve(unit, 1)
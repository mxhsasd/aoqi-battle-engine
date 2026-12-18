"""神运 P3 第 648 批：6531 灵初弥梦离。"""

from __future__ import annotations

from typing import List

from ..models import EffectTier, StatusInstance, Unit
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p5 import _add_status


_MIMENGLI_6531_FORMS = (6531, 6533, 6534, 6535, 6536, 6537, 6545, 6907)
_MIMENGLI_6538_FORMS = (6538, 6539, 6540, 6541, 6542, 6546, 6908)


def _column_units(engine, base: Unit) -> List[Unit]:
    return [
        u for side in engine.sides.values()
        for u in side.units
        if u.alive and u.x == base.x
    ]


@register_race(*_MIMENGLI_6531_FORMS, *_MIMENGLI_6538_FORMS)
class ShenyunMimengli6531Handler(SkillHandler):
    """灵初弥梦离：灵力迷惑/受伤提升双分支，前三大回合灵盾，周期增伤。"""

    CNAME = "灵初弥梦离"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.dmg_red = min(0.90, unit.dmg_red + 0.30)
        unit.dmg_amp += 0.30
        unit.skill_budgets["p28_6531_rounds"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=400.0 if unit.race_id in _MIMENGLI_6538_FORMS else 200.0)
        return SkillSpec(mult_pct=200.0)

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if big_round <= 3:
            unit.shield_att += int(unit.base_hp_max * 0.30)

    def on_full_turn_end(self, engine, unit: Unit, ended_team_id: int) -> None:
        if ended_team_id != unit.team_id or not unit.alive:
            return
        count = int(unit.skill_budgets.get("p28_6531_rounds", 0)) + 1
        if count < 3:
            unit.skill_budgets["p28_6531_rounds"] = count
            return
        unit.skill_budgets["p28_6531_rounds"] = 0
        if unit.dmg_red < 0.60:
            unit.dmg_red = min(0.90, unit.dmg_red + 0.15)
        else:
            unit.dmg_amp += 0.30

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if not targets:
            return
        primary = targets[0]
        if unit.race_id in _MIMENGLI_6538_FORMS:
            # 目标纵列所有存活精灵合计 3 次气势之种/灵盾之种。
            for target in _column_units(engine, primary):
                for _ in range(3):
                    _add_status(target, "气势之种", turns=1, timing="hits",
                                source=unit, polarity="debuff")
                    _add_status(target, "灵盾之种", turns=1, timing="hits",
                                source=unit, polarity="debuff")
            return
        if primary.base_role() == "神攻":
            primary.add_status(StatusInstance(
                name="灵力迷惑", tier=EffectTier.LINGCHU, polarity="lingchu_neg",
                remaining_turns=1, timing_unit="own_full_turn",
            ), resist_cost=264.0)
        else:
            primary.add_status(StatusInstance(
                name="受伤提升", value=1.50, tier=EffectTier.LINGCHU,
                polarity="debuff", remaining_turns=2, timing_unit="hits",
                source_unit_id=unit.uid, source_team_id=unit.team_id,
                independent=True,
            ), resist_cost=176.0)
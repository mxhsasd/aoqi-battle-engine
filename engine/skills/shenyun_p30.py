"""神运 P3 第 650 批：6001 封魔禁邪·黛安娜。"""

from __future__ import annotations

from typing import List

from ..models import EffectTier, StatusInstance, Unit
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p2 import _next_enemy_actor
from .shenyun_p5 import _add_status, _allies, _enemies


@register_race(6001)
class ShenyunBlackGoldDiana6001Handler(SkillHandler):
    """封魔禁邪·黛安娜：连击/满气势、通灵分档、强力迷惑与超杀封印。"""

    CNAME = "封魔禁邪·黛安娜"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫初级负面", "免疫控制", "非直接伤害归零"})
        unit.skill_budgets["p30_6001_combo"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results: List) -> None:
        engine.add_soul(1 - unit.team_id, -2, f"{unit.name}绮耀摄魄降敌2魂")
        unit.vigour = unit.vigour_max
        if not unit.combo_ready:
            unit.combo_ready.append("p30_6001")
            unit.skill_budgets["p30_6001_combo"] = 1

    def on_resonance(self, engine, unit: Unit) -> None:
        spent = int(getattr(engine, "_last_soul_spent", 0) or 0)
        if spent >= 4:
            speed_allies = [
                u for u in _allies(engine, unit)
                if u.alive and "神速" in (u.role or "")
            ]
            for target in sorted(speed_allies, key=lambda u: (u.vigour, u.fight_power, u.uid))[:2]:
                target.vigour = min(target.vigour_max, target.vigour + 100)
        if spent >= 8:
            masters = [
                u for u in _enemies(engine, unit)
                if u.alive and "通灵师" in (u.role or "")
            ]
            for target in masters[:1]:
                target.add_status(StatusInstance(
                    name="强力迷惑", tier=EffectTier.HIGH,
                    polarity="high_neg", remaining_turns=1,
                    timing_unit="own_full_turn", independent=True,
                ))
        if spent >= 12:
            target = _next_enemy_actor(engine, unit.team_id)
            if target is not None:
                _add_status(target, "超杀封印", tier=EffectTier.HIGH,
                            turns=1, timing="casts", source=unit, polarity="debuff")
        unit.hp = unit.hp_max
        unit.flags.add("通灵形态")
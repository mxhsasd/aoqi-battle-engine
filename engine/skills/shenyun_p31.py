"""神运 P3 第 651 批：5436 尼莫妮 / 5767 伊桑。"""

from __future__ import annotations

from typing import List

from ..models import EffectTier, StatusInstance, Unit
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p5 import _add_status, _allies, _enemies


@register_race(5436)
class ShenyunNemo5436Handler(SkillHandler):
    """神运黑金尼莫妮：魂灵切换、神平衡回魂、通灵三档。"""

    CNAME = "伟大航路·尼莫妮"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫初级负面", "免疫控制", "非直接伤害归零"})
        unit.skill_budgets["p31_nemo_spirit"] = 0

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        unit.skill_budgets["p31_nemo_spirit"] = (big_round - 1) % 2

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        unit.pierce_rate = min(1.0, unit.pierce_rate + 0.20)

    def on_ally_after_cast(self, engine, unit: Unit, actor: Unit, is_super: bool,
                           results: List) -> None:
        if actor.team_id == unit.team_id and "神平衡" in (actor.role or ""):
            engine.add_soul(unit.team_id, 1, f"{unit.name}神平衡回魂")

    def on_resonance(self, engine, unit: Unit) -> None:
        spent = int(getattr(engine, "_last_soul_spent", 0) or 0)
        if spent >= 4 and not unit.combo_ready:
            unit.combo_ready.append("p31_nemo")
        if spent >= 8:
            unit.no_damage = max(unit.no_damage, 1)
            _add_status(unit, "嘲讽", turns=1, timing="hits", source=unit, polarity="buff")
        if spent >= 12:
            for y in sorted({u.y for u in engine.sides[unit.team_id].units}):
                row = sorted([u for u in engine.sides[unit.team_id].units if u.y == y],
                             key=lambda u: (u.x, u.uid))
                if row and not row[0].alive and row[0].summoned_entered:
                    row[0].apply_heal(
                        unit.base_hp_max * 0.66, is_revive=True,
                        revive_tier=EffectTier.LINGCHU, cleanses_no_heal=True,
                        revive_source="复生·Ⅱ",
                    )
        unit.hp = unit.hp_max
        unit.flags.add("通灵形态")


@register_race(5767)
class ShenyunIsan5767Handler(SkillHandler):
    """神运钻石伊桑：满血增伤、最高生命上限选敌、通灵三档。"""

    CNAME = "奇梦筑界·伊桑"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫初级负面", "免疫控制", "非直接伤害归零"})

    def select_targets(self, engine, unit: Unit, is_super: bool, spec: SkillSpec,
                       enemy_side) -> List[Unit]:
        alive = [u for u in enemy_side.alive_units() if u.alive]
        if not alive:
            return []
        return [max(alive, key=lambda u: (u.hp_max, u.fight_power, -u.uid))]

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if targets and targets[0].hp >= targets[0].hp_max:
            unit.add_status(StatusInstance(
                name="伤害提升", value=0.20, tier=EffectTier.LINGCHU,
                polarity="lingchu_pos", remaining_turns=1,
                timing_unit="casts", applied_before_cast=True,
            ))

    def on_resonance(self, engine, unit: Unit) -> None:
        spent = int(getattr(engine, "_last_soul_spent", 0) or 0)
        if spent >= 4 and not unit.combo_ready:
            unit.combo_ready.append("p31_isan")
        if spent >= 8 and not unit.skill_budgets.get("p31_isan_buff"):
            unit.skill_budgets["p31_isan_buff"] = 1
            unit.dmg_amp += 1.0
            unit.flags.add("攻击无视免疫")
        if spent >= 12 and unit.skill_budgets.get("p31_isan_buff", 0) < 2:
            unit.skill_budgets["p31_isan_buff"] = 2
            unit.dmg_amp += 2.0
            unit.flags.add("无视保命")
        unit.hp = unit.hp_max
        unit.flags.add("通灵形态")
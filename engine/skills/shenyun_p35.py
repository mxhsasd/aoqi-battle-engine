"""神运 P3 第 655 批：5645 龙神 / 6281 黄金龙尊。"""

from __future__ import annotations

from typing import List

from ..models import EffectTier, ReviveCharge, StatusInstance, Unit
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p5 import _add_status, _allies


@register_race(5645)
class ShenyunDragonGod5645Handler(SkillHandler):
    """神运龙神：龙神/圣剑双形态，复生与连携。"""

    CNAME = "神剑万钧·龙神"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫初级负面", "免疫控制", "非直接伤害归零"})
        unit.skill_budgets.setdefault("p35_revive_uses", 3)
        unit.skill_budgets.setdefault("p35_form", 0)
        unit.death_revives.append(ReviveCharge(
            name="死亡复生·Ⅲ", pct=1.0, effect_tier=EffectTier.LINGCHU,
            source_base_hp=float(unit.base_hp_max), cleanses_no_heal=True,
        ))

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if unit.skill_budgets.get("p35_form") == 1:
            return SkillSpec(mult_pct=0.0, support_only=True)
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results: List) -> None:
        if unit.skill_budgets.get("p35_form") == 0:
            unit.skill_budgets["p35_form"] = 1
            unit.vigour = min(unit.vigour_max, unit.vigour + 100.0)
            if not unit.combo_ready:
                unit.combo_ready.append("p35_dragon")
            allies = [a for a in _allies(engine, unit) if a.alive]
            for ally in sorted(allies, key=lambda a: (a.hp, a.y, a.x, a.uid))[:2]:
                if int(unit.skill_budgets.get("p35_revive_uses", 0)) > 0:
                    unit.skill_budgets["p35_revive_uses"] = int(
                        unit.skill_budgets["p35_revive_uses"]) - 1
                    ally.death_revives.append(ReviveCharge(
                        name="复生·Ⅲ", pct=1.0, effect_tier=EffectTier.LINGCHU,
                        source_base_hp=float(unit.base_hp_max),
                        cleanses_no_heal=True,
                    ))
        else:
            allies = [a for a in _allies(engine, unit) if a.alive]
            if allies:
                target = max(allies, key=lambda a: (a.vigour, a.y, -a.x, a.uid))
                target.vigour = min(target.vigour_max, target.vigour + 100.0)

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        uses = int(unit.skill_budgets.get("p35_hit_soul", 3) or 0)
        if uses > 0:
            unit.skill_budgets["p35_hit_soul"] = uses - 1
            engine.add_soul(1 - unit.team_id, -2, f"{unit.name}受击吸魂")


@register_race(6281)
class ShenyunGoldenDragon6281Handler(SkillHandler):
    """神运黄金龙尊：金锋煌鳞、圣盾、集中全体。"""

    CNAME = "圣仪黄金·龙尊"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫初级负面", "免疫控制", "非直接伤害归零",
                            "免疫无法行动", "免疫气势降低"})
        unit.add_status(StatusInstance(
            name="受伤降低", value=0.45, tier=EffectTier.LINGCHU,
            polarity="other", remaining_turns=None, source_unit_id=unit.uid,
            source_team_id=unit.team_id,
        ))
        unit.skill_budgets.setdefault("p35_shield", 0)
        unit.skill_budgets.setdefault("p35_aura", 0)
        if "龙尊权能" in unit.flags:
            self._apply_aura(engine, unit)

    def _apply_aura(self, engine, unit: Unit) -> None:
        for ally in _allies(engine, unit):
            ally.shield_att += unit.base_hp_max
            _add_status(ally, "防暴率提升", value=1.2, turns=2,
                        timing="hits", source=unit, polarity="buff")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if unit.skill_budgets.get("p35_shield"):
            return SkillSpec(mult_pct=0.0, support_only=True)
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results: List) -> None:
        if unit.skill_budgets.get("p35_shield"):
            allies = [a for a in _allies(engine, unit)
                      if a.alive and "神攻" in (a.role or "")]
            if allies:
                target = min(allies, key=lambda a: (a.vigour, a.y, a.x, a.uid))
                target.vigour = min(target.vigour_max, target.vigour + 100.0)
            return
        allies = [a for a in _allies(engine, unit)
                  if a.alive and "神攻" in (a.role or "")]
        if allies:
            target = min(allies, key=lambda a: (a.vigour, a.y, a.x, a.uid))
            if not target.combo_ready:
                target.combo_ready.append("p35_golden")
        _add_status(unit, "集中·全体", turns=1, timing="big_round",
                    source=unit, polarity="buff")

    def on_owner_death(self, engine, unit: Unit) -> None:
        if unit.skill_budgets.get("p35_shield"):
            return
        unit.skill_budgets["p35_shield"] = 1
        unit.apply_heal(unit.base_hp_max, is_revive=True,
                        revive_tier=EffectTier.LINGCHU,
                        cleanses_no_heal=True, revive_source="复生·Ⅲ")
        self._apply_aura(engine, unit)
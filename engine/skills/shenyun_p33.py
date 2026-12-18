"""神运 P3 第 653 批：5847 夏因 / 5887、5895 法纳斯。"""

from __future__ import annotations

from typing import List

from ..models import EffectTier, ReviveCharge, Unit
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p5 import _add_status, _allies, _enemies


XIAYIN_FORMS = (5847, 5848, 5849, 5850, 5852, 5853, 5858, 5859, 5860, 7060)
FANAS_FORMS = (5887, 5888, 5889, 5890, 5891, 5892, 5893, 5894,
               5895, 5896, 5897, 5898, 5899, 5900, 5901, 5902)


@register_race(5847)
class ShenyunXiyin5847Handler(SkillHandler):
    """神运希望夏因：吸魂、希望领域、祈愿复生。"""

    CNAME = "神铸希望·夏因"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫初级负面", "免疫控制", "非直接伤害归零"})
        unit.skill_budgets.setdefault("p33_wish", 0)
        if "龙尊权能" in unit.flags:
            unit.flags.add("希望领域")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def _holy_emissary(self, engine, unit: Unit):
        for ally in _allies(engine, unit):
            if "神使" in (ally.role or "") or "神使" in ally.flags:
                return ally
        return None

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results: List) -> None:
        enemy_team = 1 - unit.team_id
        engine.add_soul(enemy_team, -2, f"{unit.name}神辉映愿吸魂")
        if "龙尊权能" in unit.flags:
            emissary = self._holy_emissary(engine, unit)
            if emissary is not None:
                emissary.vigour = emissary.vigour_max
                if not emissary.combo_ready:
                    emissary.combo_ready.append("p33_emissary")

    def on_resonance(self, engine, unit: Unit) -> None:
        if "希望领域" in unit.flags:
            unit.skill_budgets["p33_wish"] = int(unit.skill_budgets.get("p33_wish", 0)) + 1
        while int(unit.skill_budgets.get("p33_wish", 0)) >= 3:
            unit.skill_budgets["p33_wish"] = int(unit.skill_budgets["p33_wish"]) - 3
            unit.death_revives.append(ReviveCharge(
                name="复生·Ⅲ", pct=1.0, effect_tier=EffectTier.LINGCHU,
                source_base_hp=float(unit.base_hp_max), cleanses_no_heal=True,
            ))
            emissary = self._holy_emissary(engine, unit)
            if emissary is not None:
                emissary.vigour = emissary.vigour_max
                if not emissary.combo_ready:
                    emissary.combo_ready.append("p33_wish")
        unit.hp = unit.hp_max


for _rid in XIAYIN_FORMS[1:]:
    register_race(_rid)(ShenyunXiyin5847Handler)


@register_race(5887)
class ShenyunFanas5887Handler(SkillHandler):
    """神运法纳斯：疗愈衰减、沉着闪避、通灵连携。"""

    CNAME = "逝灭无生·法纳斯"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫初级负面", "反弹伤害归零"})
        unit.skill_budgets.setdefault("p33_fanas_decay_uses",
                                      4 if unit.race_id in (5895, 5896, 5897, 5898,
                                                            5899, 5900, 5901, 5902) else 2)
        unit.skill_budgets.setdefault("p33_fanas_dodge", 0)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def _add_dodge(self, unit: Unit, count: int) -> None:
        for _ in range(count):
            _add_status(unit, "沉着闪避", turns=99, timing="hits",
                        source=unit, polarity="buff")
            unit.skill_budgets["p33_fanas_dodge"] = int(
                unit.skill_budgets.get("p33_fanas_dodge", 0)) + 1

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        uses = int(unit.skill_budgets.get("p33_fanas_decay_uses", 0) or 0)
        if uses > 0 and targets:
            unit.skill_budgets["p33_fanas_decay_uses"] = uses - 1
            _add_status(targets[0], "疗愈衰减", value=1.33, turns=99,
                        timing="heal", source=unit, polarity="debuff")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results: List) -> None:
        self._add_dodge(unit, 2)
        allies = sorted(_allies(engine, unit), key=lambda u: (u.y, u.x, u.uid))
        if allies:
            self._add_dodge(allies[0], 1)

    def on_resonance(self, engine, unit: Unit) -> None:
        pool = [ally for ally in _allies(engine, unit) if ally.alive]
        if pool:
            target = max(pool, key=lambda u: (u.vigour, u.y, -u.x, u.uid))
            if not target.combo_ready:
                target.combo_ready.append("p33_fanas")
        unit.hp = unit.hp_max
        unit.flags.add("通灵形态")


for _rid in FANAS_FORMS[1:]:
    register_race(_rid)(ShenyunFanas5887Handler)
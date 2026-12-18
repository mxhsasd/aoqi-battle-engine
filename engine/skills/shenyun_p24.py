"""神运 P3 第 644 批：昆吾 / 昆仑家族。

本批覆盖 5369/5377 与 5485/5493 四个本体及其全部战斗形态：
- 昆吾：最高战力单体、克制降魂、创始之力、连击、火元素技；
- 昆仑：额外伤害·Ⅰ、二段连击、聚魂、通灵连击、5493 的毁灭强化。
"""

from __future__ import annotations

from typing import List, Optional

from ..models import (
    EffectTier,
    StatusInstance,
    Unit,
    check_attr_relation,
    normalize_attr,
)
from ..transform import transform_to
from .registry import SkillHandler, SkillSpec, register_race


KUNWU_IDS = tuple(range(5369, 5385))
KUNLUN_IDS = tuple(range(5485, 5501)) + (6316, 6317, 6318, 6319)

KUNWU_NEXT = {
    5369: 5370, 5371: 5372, 5373: 5374, 5375: 5376,
    5377: 5378, 5379: 5380, 5381: 5382, 5383: 5384,
}
KUNLUN_NEXT = {
    5485: 5486, 5487: 5488, 5489: 5490, 5491: 5492,
    5493: 5494, 5495: 5496, 5497: 5498, 5499: 5500,
    6316: 6317, 6318: 6319,
}
KUNWU_UPGRADED = frozenset(
    {5370, 5372, 5374, 5376, 5378, 5380, 5382, 5384}
)
FIRE_ATTR = "23"  # 神火


def _add_status(
    target: Unit,
    name: str,
    *,
    value: float = 0.0,
    turns: int = 1,
    timing: str = "hits",
    polarity: str = "lingchu_neg",
    source: Optional[Unit] = None,
    meta: Optional[dict] = None,
) -> None:
    target.add_status(
        StatusInstance(
            name=name,
            value=float(value),
            tier=EffectTier.LINGCHU,
            polarity=polarity,
            remaining_turns=turns,
            timing_unit=timing,
            source_unit_id=source.uid if source is not None else None,
            source_team_id=source.team_id if source is not None else None,
            source_base_hp=source.base_hp_max if source is not None else 0.0,
            meta=meta or {},
        )
    )


def _grant_chuangshi(unit: Unit, stacks: int) -> None:
    """[创始之力] 每层 20% 伤害提升 + 20% 受伤降低，最多 3 层。"""
    stacks = max(1, min(3, int(stacks)))
    marker = next((s for s in unit.statuses if s.name == "创始之力"), None)
    if marker is not None:
        marker.stacks = stacks
        marker.value = 0.2 * stacks
    else:
        unit.add_status(
            StatusInstance(
                name="创始之力",
                value=0.2 * stacks,
                stacks=stacks,
                tier=EffectTier.LINGCHU,
                polarity="lingchu_pos",
                remaining_turns=None,
            )
        )
    for name in ("伤害提升", "受伤降低"):
        existing = next(
            (s for s in unit.statuses if s.name == name and s.meta.get("kunwu_chuangshi")),
            None,
        )
        if existing is not None:
            existing.stacks = stacks
        else:
            unit.add_status(
                StatusInstance(
                    name=name,
                    value=0.2,
                    stacks=stacks,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=None,
                    meta={"kunwu_chuangshi": True},
                )
            )


def _form_name(race_id: int) -> Optional[str]:
    try:
        from ..data_loader import lookup_client_race_record

        record = lookup_client_race_record(race_id)
        if record:
            return str(record.get("名称", "")).strip() or None
    except Exception:
        pass
    return None


def _transform_form(unit: Unit, engine, next_id: int, reason: str) -> None:
    current_normal = int(unit.skill_ids.get("normal", 100000 + unit.race_id))
    current_super = int(unit.skill_ids.get("super", 200000 + unit.race_id))
    transform_to(
        unit,
        next_id,
        skill_ids={
            "normal": current_normal + 1,
            "super": current_super + 1,
        },
        name=_form_name(next_id),
        engine=engine,
        reason=reason,
    )


class ShenyunKunwuHandler(SkillHandler):
    """5369 赤元昆吾 / 5377 初元昆吾及全部形态。"""

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.skill_budgets["kunwu_origin"] = unit.race_id

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if unit.race_id not in KUNWU_UPGRADED:
            return SkillSpec(mult_pct=100.0, target_mode="max_fp")
        enemy_side = engine.sides[1 - unit.team_id]
        target = enemy_side.max_fp_target()
        hits = int(target.skill_budgets.get("shenyun_kunwu_hits", 0)) if target else 0
        mult = 250.0 if hits >= 3 else 150.0
        return SkillSpec(mult_pct=mult, target_mode="max_fp")

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        unit.skill_budgets["kunwu_soul_drained"] = 0

    def on_after_hit(self, engine, unit: Unit, target: Unit, hit_res, is_super: bool) -> None:
        target.skill_budgets["shenyun_kunwu_hits"] = (
            int(target.skill_budgets.get("shenyun_kunwu_hits", 0)) + 1
        )
        if not target.alive:
            return
        if unit.skill_budgets.get("kunwu_soul_drained"):
            return
        if check_attr_relation(unit.attr, target.attr)[0]:
            unit.skill_budgets["kunwu_soul_drained"] = 1
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}克制降敌魂")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if (
            unit.alive
            and unit.race_id in KUNWU_UPGRADED
            and unit.full_turn_casts == 1
        ):
            engine.grant_combo(
                unit, source_id=unit.uid, generation="shenyun", mode="direct"
            )

    def on_resonance(self, engine, unit: Unit) -> None:
        origin = int(unit.skill_budgets.get("kunwu_origin", unit.race_id))
        if origin == 5369:
            if not unit.skill_budgets.get("kunwu_chuangshi_granted"):
                unit.skill_budgets["kunwu_chuangshi_granted"] = 1
                _grant_chuangshi(unit, 1)
        elif origin == 5377:
            stacks = int(unit.skill_budgets.get("kunwu_chuangshi_stacks", 0)) + 1
            stacks = min(3, stacks)
            unit.skill_budgets["kunwu_chuangshi_stacks"] = stacks
            _grant_chuangshi(unit, stacks)

        next_id = KUNWU_NEXT.get(unit.race_id)
        if next_id is not None:
            _transform_form(unit, engine, next_id, "神运昆吾通灵")

    def activate_element_skill(
        self, engine, unit: Unit, target: Optional[Unit] = None
    ) -> None:
        """显式施放 505369/505377：改一名精灵为神火，全阵神火获得元素活化。"""
        target = target or unit
        target.attr = FIRE_ATTR
        for ally in engine.sides[unit.team_id].alive_units():
            if normalize_attr(ally.attr) != "神火":
                continue
            if ally.has_status("元素活化"):
                continue
            ally.add_status(
                StatusInstance(
                    name="元素活化",
                    tier=EffectTier.LINGCHU,
                    polarity="other",
                    remaining_turns=None,
                    source_unit_id=unit.uid,
                    source_team_id=unit.team_id,
                )
            )


class ShenyunKunlunHandler(SkillHandler):
    """5485 创迹昆仑 / 5493 创界昆仑及全部形态。"""

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.skill_budgets["kunlun_origin"] = unit.race_id

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=100.0)

    def on_after_hit(self, engine, unit: Unit, target: Unit, hit_res, is_super: bool) -> None:
        if not target.alive:
            return
        value = 0.25 * max(float(unit.atk), float(unit.patk), float(unit.matk))
        destroy = bool(unit.skill_budgets.get("kunlun_destroy_turn"))
        _add_status(
            target,
            "毁灭伤害·Ⅱ" if destroy else "额外伤害·Ⅰ",
            value=value,
            turns=1,
            timing="hits",
            polarity="high_neg",
            source=unit,
        )

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if unit.alive and unit.full_turn_casts == 1:
            engine.enqueue_extra_hit(unit, count=2)

    def on_resonance(self, engine, unit: Unit) -> None:
        allies = len(engine.sides[unit.team_id].alive_units())
        enemies = len(engine.sides[1 - unit.team_id].alive_units())
        if allies < enemies and int(unit.skill_budgets.get("kunlun_res_combo", 0)) < 3:
            unit.skill_budgets["kunlun_res_combo"] = (
                int(unit.skill_budgets.get("kunlun_res_combo", 0)) + 1
            )
            engine.grant_combo(
                unit, source_id=unit.uid, generation="shenyun", mode="direct"
            )
            if int(unit.skill_budgets.get("kunlun_origin", unit.race_id)) == 5493:
                unit.skill_budgets["kunlun_destroy_turn"] = 1

        next_id = KUNLUN_NEXT.get(unit.race_id)
        if next_id is not None:
            _transform_form(unit, engine, next_id, "神运昆仑通灵")

    def on_ally_after_cast(self, engine, unit: Unit, actor: Unit, is_super: bool, results) -> None:
        # 805485/805493：己方每次完整出手按 x 点聚魂，x 上限 4。
        if not unit.alive:
            return
        x = min(4, max(1, int(actor.full_turn_casts)))
        engine.add_soul(unit.team_id, x, f"{unit.name}聚魂")

    def on_full_turn_end(self, engine, unit: Unit, ended_team_id: int) -> None:
        unit.skill_budgets.pop("kunlun_destroy_turn", None)


for _rid in KUNWU_IDS:
    register_race(_rid)(ShenyunKunwuHandler)
for _rid in KUNLUN_IDS:
    register_race(_rid)(ShenyunKunlunHandler)

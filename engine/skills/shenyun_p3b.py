"""神运 P2 第 623 批后半：5264/5455/6009/6264。

覆盖验收台账里 5264、5455、6009、6264 的缺失条款。这里只实现台账明确
写出的行为，复杂的竞技场/元素技入口由显式方法或测试调用。
"""

from __future__ import annotations

from typing import List, Optional

from ..models import EffectTier, ReviveCharge, StatusInstance, Unit, normalize_attr
from ..transform import transform_to
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p2 import _grant_revive, _used_units


LONGYAN_RACES = set(range(6567, 6575)) | {7148, 7149}
DISHITIAN_RACES = set(range(6658, 6666)) | {7152, 7153, 7513}


def _unit_by_uid(engine, team_id: int, uid: Optional[int]) -> Optional[Unit]:
    if uid is None:
        return None
    return next((u for u in engine.sides[team_id].units if u.uid == uid), None)


def _enemy_units(engine, team_id: int) -> List[Unit]:
    return [
        u for u in engine.sides[1 - team_id].alive_units()
        if u.summoned_entered and not u.is_envoy
    ]


def _add_status(
    unit: Unit,
    name: str,
    *,
    tier: EffectTier = EffectTier.HIGH,
    value: float = 0.0,
    polarity: str = "other",
    turns: Optional[int] = None,
    timing: str = "big_round",
    source: Optional[Unit] = None,
    independent: bool = True,
) -> bool:
    return unit.add_status(
        StatusInstance(
            name=name,
            value=value,
            tier=tier,
            polarity=polarity,
            source_unit_id=source.uid if source else None,
            source_team_id=source.team_id if source else None,
            remaining_turns=turns,
            timing_unit=timing,
            independent=independent,
        )
    )


def _drain_soul(engine, team_id: int, amount: int, reason: str) -> None:
    engine.add_soul(team_id, -amount, reason)


@register_race(5264)
class ShenyunYisa5264Handler(SkillHandler):
    """造灵王者·以撒。"""

    CNAME = "造灵王者·以撒"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫气势降低")
        unit.flags.add("非直接伤害归零")
        if len([
            ally for ally in _used_units(engine.sides[unit.team_id])
            if normalize_attr(ally.attr) in {"神灵", "神无极"}
        ]) >= 4:
            unit.flags.add("机械神纪")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        count = int(unit.skill_budgets.get("shenyun_5264_revive_count", 0))
        if count >= 3:
            return
        side = engine.sides[unit.team_id]
        dead = [
            ally for ally in side.units
            if ally.hp <= 0 and ally.summoned_entered and not ally.is_envoy
        ]
        if not dead:
            return
        target = max(dead, key=lambda ally: (ally.base_hp_max, -ally.uid))
        _grant_revive(
            engine, unit, target,
            name="复生·Ⅳ", pct=1.0, effect_tier=4,
        )
        target.immunity = max(target.immunity, 1)
        for ally in side.alive_units():
            if ally.vigour < ally.vigour_max:
                ally.vigour = min(ally.vigour_max, ally.vigour + 50)
        unit.skill_budgets["shenyun_5264_revive_count"] = count + 1

    def on_immune_triggered(self, engine, unit: Unit, target: Unit) -> None:
        if unit.team_id != target.team_id or not unit.alive:
            return
        if "机械神纪" not in unit.flags:
            return
        count = int(unit.skill_budgets.get("shenyun_5264_immune_soul", 0))
        if count >= 5:
            return
        unit.skill_budgets["shenyun_5264_immune_soul"] = count + 1
        engine.add_soul(unit.team_id, 1, f"{unit.name}免疫回魂")

    def activate_element_skill(
        self, engine, unit: Unit, target: Optional[Unit] = None, *, attr: str = "26"
    ) -> None:
        """显式施放 505264 元素技：改属性并让全阵神灵获得[元素活化]。"""
        target = target or unit
        target.attr = attr
        for ally in engine.sides[unit.team_id].alive_units():
            if normalize_attr(ally.attr) == "神灵" and not ally.has_status("元素活化"):
                _add_status(
                    ally, "元素活化", tier=EffectTier.LINGCHU,
                    polarity="other", source=unit, independent=True,
                )


@register_race(5455)
class ShenyunAn5455Handler(SkillHandler):
    """殛魔幻主·安。"""

    CNAME = "殛魔幻主·安"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({
            "免疫无法行动",
            "免疫气势降低",
            "无法获得气势",
            "no_reverse_counter_penalty",
        })
        candidates = [
            enemy for enemy in _enemy_units(engine, unit.team_id)
            if enemy.base_role() in {"神速", "神攻"}
        ]
        if candidates:
            target = min(candidates, key=lambda enemy: (enemy.x, enemy.y, enemy.slot_order))
            if not _add_status(
                target, "强力枷锁", tier=EffectTier.HIGH,
                polarity="high_neg", turns=1, timing="big_round", source=unit,
            ):
                _drain_soul(engine, 1 - unit.team_id, 2, f"{unit.name}枷锁免疫降魂")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0, target_mode="front")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        if not unit.skill_budgets.get("5455_extra_used"):
            unit.skill_budgets["5455_extra_used"] = 1
            engine.enqueue_extra_hit(unit, count=2)
            _grant_revive(
                engine, unit, unit,
                name="死亡复生·Ⅲ", pct=1.0, effect_tier=3,
            )


@register_race(6009)
class ShenyunXixi6009Handler(SkillHandler):
    """甜心派对·茜茜。"""

    CNAME = "甜心派对·茜茜"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        partner = next(
            (ally for ally in engine.sides[unit.team_id].units
             if ally.race_id in LONGYAN_RACES),
            None,
        )
        if partner is None:
            return
        for target in (unit, partner):
            target.vigour = min(target.vigour_max, target.vigour + 100)
            _grant_revive(
                engine, unit, target,
                name="死亡复生·Ⅲ", pct=1.0, effect_tier=3,
            )

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0, target_mode="front")

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if not is_super or not targets:
            return
        target = targets[0]
        uses = int(unit.skill_budgets.get("shenyun_6009_stun_uses", 0))
        if uses < 3:
            if not _add_status(
                target, "眩晕", tier=EffectTier.HIGH, polarity="ctrl",
                turns=1, timing="big_round", source=unit,
            ):
                _drain_soul(engine, 1 - unit.team_id, 2, f"{unit.name}眩晕免疫降魂")
            unit.skill_budgets["shenyun_6009_stun_uses"] = uses + 1
        if int(unit.skill_budgets.get("_cast_vigour_used", 0)) >= 200:
            if not _add_status(
                target, "强力枷锁", tier=EffectTier.HIGH, polarity="high_neg",
                turns=1, timing="big_round", source=unit,
            ):
                _drain_soul(engine, 1 - unit.team_id, 2, f"{unit.name}枷锁免疫降魂")

        if any(enemy.is_action_locked() for enemy in targets):
            _add_status(
                target, "受伤提升", value=0.20, tier=EffectTier.LINGCHU,
                polarity="lingchu_neg", turns=1, timing="hits", source=unit,
                independent=True,
            )
            if not hasattr(target, "_shenyun_6009_dodge_orig"):
                target._shenyun_6009_dodge_orig = target.dodge_rate
                target._shenyun_6009_block_orig = target.block_rate
                target._shenyun_6009_debuff_attacks = 2
                target.dodge_rate = max(0.0, target.dodge_rate - 1.20)
                target.block_rate = max(0.0, target.block_rate - 1.20)
            if "shenyun_6009_old_hit" not in unit.skill_budgets:
                unit.skill_budgets["shenyun_6009_old_hit"] = unit.hit_rate
                unit.skill_budgets["shenyun_6009_old_pierce"] = unit.pierce_rate
                unit.hit_rate += 1.50
                unit.pierce_rate += 1.50

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        for enemy in _enemy_units(engine, unit.team_id):
            remaining = getattr(enemy, "_shenyun_6009_debuff_attacks", 0)
            if remaining:
                remaining -= 1
                if remaining <= 0:
                    enemy.dodge_rate = getattr(enemy, "_shenyun_6009_dodge_orig", enemy.dodge_rate)
                    enemy.block_rate = getattr(enemy, "_shenyun_6009_block_orig", enemy.block_rate)
                    for attr in (
                        "_shenyun_6009_dodge_orig",
                        "_shenyun_6009_block_orig",
                        "_shenyun_6009_debuff_attacks",
                    ):
                        if hasattr(enemy, attr):
                            delattr(enemy, attr)
                else:
                    enemy._shenyun_6009_debuff_attacks = remaining
        if "shenyun_6009_old_hit" in unit.skill_budgets:
            unit.hit_rate = unit.skill_budgets.pop("shenyun_6009_old_hit")
            unit.pierce_rate = unit.skill_budgets.pop("shenyun_6009_old_pierce")


@register_race(6264)
class ShenyunVictoria6264Handler(SkillHandler):
    """凛霜舞锋·维多利亚。"""

    CNAME = "凛霜舞锋·维多利亚"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        _grant_revive(
            engine, unit, unit,
            name="死亡复生·Ⅲ", pct=1.0, effect_tier=3,
        )
        partner = next(
            (ally for ally in engine.sides[unit.team_id].units
             if ally.race_id in DISHITIAN_RACES),
            None,
        )
        if partner is not None:
            engine.grant_combo_reserve(unit, 1)
            engine.grant_combo_reserve(partner, 1)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0, target_mode="front")

    def select_targets(self, engine, unit: Unit, is_super: bool, spec: SkillSpec, enemy_side):
        primary = enemy_side.default_primary_target(unit)
        if primary is None:
            return []
        if not is_super:
            return [primary]
        behind = [
            enemy for enemy in enemy_side.alive_units()
            if enemy.y == primary.y and enemy.x > primary.x
        ]
        return [min(behind, key=lambda enemy: (enemy.x, enemy.uid))] if behind else [primary]

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if is_super and targets:
            unit.skill_budgets["shenyun_6264_target_uid"] = targets[0].uid

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        if unit.skill_budgets.get("6264_transform_used"):
            return
        unit.skill_budgets["6264_transform_used"] = 1
        target = _unit_by_uid(
            engine, 1 - unit.team_id,
            unit.skill_budgets.get("shenyun_6264_target_uid"),
        )
        if target is None or not target.alive:
            return
        if not ({"免疫气势降低", "immune_vigour_down"} & target.flags):
            taken = min(target.vigour, 150)
            target.vigour -= taken
            unit.vigour = min(unit.vigour_max, unit.vigour + taken)

        row = sorted(
            (
                enemy for enemy in engine.sides[1 - unit.team_id].alive_units()
                if enemy.y == target.y
            ),
            key=lambda enemy: (enemy.x, enemy.uid),
            reverse=True,
        )
        if not row:
            return
        form = row[0]
        unit.skill_budgets["shenyun_6264_transform_until"] = int(engine.current_big_round) + 1
        unit._sd6264_orig = (unit.race_id, unit.name, dict(unit.skill_ids))
        transform_to(
            unit,
            form.race_id,
            name=form.name,
            skill_ids=dict(form.skill_ids),
            reason="维多利亚变身",
            engine=engine,
        )

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        orig = getattr(unit, "_sd6264_orig", None)
        until = int(unit.skill_budgets.get("shenyun_6264_transform_until", 0))
        if orig is not None and big_round > until:
            race_id, name, skill_ids = orig
            transform_to(
                unit, race_id, name=name, skill_ids=skill_ids,
                reason="维多利亚变身结束", engine=engine,
            )
            delattr(unit, "_sd6264_orig")
            unit.skill_budgets.pop("shenyun_6264_transform_until", None)


__all__ = [
    "ShenyunYisa5264Handler",
    "ShenyunAn5455Handler",
    "ShenyunXixi6009Handler",
    "ShenyunVictoria6264Handler",
]

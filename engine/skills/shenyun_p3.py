"""神运 P2 第 622 批续：5612/5397/5792/5960。

这里落地的不是通用 BWiki 解析，而是验收台账里明确指出的专属分支：
5612 女仆支援、5397 莲华与全阵共享复生、5792 绘梦、5960 竞技猎手。
"""

from __future__ import annotations

from typing import List, Optional

from ..damage import strike
from ..models import (
    DamageKind,
    EffectTier,
    ReviveCharge,
    StatusInstance,
    Unit,
    normalize_attr,
)
from .registry import SkillHandler, SkillSpec, register_race


NOAH_RACE = 5669       # 神运王者诺亚
ISAN_RACE = 5767       # 神运伊桑


def _add_extra_damage_ii(source: Unit, target: Unit) -> None:
    if target is None or not target.alive:
        return
    target.add_status(
        StatusInstance(
            name="额外伤害·Ⅱ",
            value=0.50,
            tier=EffectTier.LINGCHU,
            polarity="lingchu_neg",
            source_unit_id=source.uid,
            source_team_id=source.team_id,
            remaining_turns=1,
            timing_unit="own_full_turn",
            independent=True,
            meta={"pct": 0.50, "source_uid": source.uid},
        )
    )


def _remove_status(unit: Unit, name: str) -> None:
    for index, status in enumerate(unit.statuses):
        if status.name == name:
            unit.statuses.pop(index)
            return


def _find_target(engine, result) -> Optional[Unit]:
    target = next(
        (
            unit
            for unit in engine.sides[result.target_team].units
            if unit.uid == result.target_uid
        ),
        None,
    )
    return target if target is not None and target.alive else None


def _fire_or_void(unit: Unit) -> bool:
    return normalize_attr(unit.attr) in {"神火", "神无极"}


@register_race(5612)
class ShenyunLuoshiqi5612Handler(SkillHandler):
    """[神运]夜羽冥离·洛世琦。"""

    CNAME = "夜羽冥离·洛世琦"

    def _partner(self, engine, unit: Unit) -> Optional[Unit]:
        return next(
            (
                ally
                for ally in engine.sides[unit.team_id].alive_units()
                if ally.race_id == NOAH_RACE
            ),
            None,
        )

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update(
            {
                "免疫初级负面",
                "反弹伤害归零",
                "攻击满气势不增气势",
            }
        )
        partner = self._partner(engine, unit)
        if partner is None:
            return
        for target in (unit, partner):
            if not target.has_status("女仆支援·洛世琦"):
                target.add_status(
                    StatusInstance(
                        name="女仆支援·洛世琦",
                        tier=EffectTier.HIGH,
                        polarity="other",
                        source_unit_id=unit.uid,
                        source_team_id=unit.team_id,
                    )
                )

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=100.0, target_mode="row", target_count=2)
        return SkillSpec(mult_pct=100.0, target_mode="front")

    def select_targets(self, engine, unit: Unit, is_super: bool, spec: SkillSpec, enemy_side):
        if not is_super:
            return super().select_targets(engine, unit, is_super, spec, enemy_side)
        primary = enemy_side.default_primary_target(unit)
        if primary is None:
            return []
        row = sorted(
            (
                target
                for target in enemy_side.alive_units()
                if target.y == primary.y and not target.has_status("隐身")
            ),
            key=lambda target: (target.x, target.uid),
        )
        return row[:2] if row else [primary]

    def on_ally_after_cast(self, engine, unit: Unit, actor: Unit, is_super: bool, results) -> None:
        """925612:5：诺亚出手后，洛世琦获得嘲讽与免疫各 1 次攻击。"""
        if actor.race_id != NOAH_RACE:
            return
        if not unit.has_status("女仆支援·洛世琦") or not actor.has_status("女仆支援·洛世琦"):
            return
        unit.taunt = True
        unit.immunity = max(unit.immunity, 1)
        unit.skill_budgets["shenyun_5612_taunt_hits"] = 1

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super:
            # 205612:2：出手后吸收敌阵 2 点通灵之魂。
            engine.add_soul(1 - unit.team_id, -2, f"{unit.name}超杀吸魂")

        partner = self._partner(engine, unit)
        if partner is None or not partner.has_status("女仆支援·洛世琦"):
            return
        key = f"shenyun_5612_noah_{int(engine.current_big_round)}"
        if unit.skill_budgets.get(key):
            return
        unit.skill_budgets[key] = 1
        partner.immunity = max(partner.immunity, 1)
        engine.grant_combo(partner, source_id=unit.uid, mode="conditional")

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if not unit.taunt:
            return
        left = int(unit.skill_budgets.get("shenyun_5612_taunt_hits", 0))
        if left <= 0:
            unit.taunt = False
            return
        left -= 1
        unit.skill_budgets["shenyun_5612_taunt_hits"] = left
        if left <= 0:
            unit.taunt = False


@register_race(5397)
class ShenyunMoyan5397Handler(SkillHandler):
    """[神运]烈焰莲凰·末炎。"""

    CNAME = "烈焰莲凰·末炎"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update(
            {
                "免疫初级负面",
                "反弹伤害归零",
                "攻击满气势不增气势",
            }
        )
        side = engine.sides[unit.team_id]
        # 925397:5：神火/神无极全阵共享 1 次[死亡复生·Ⅱ]。
        side.shared_revive_attrs = {"神火", "神无极"}
        if getattr(side, "shared_revive_charge", None) is None:
            side.shared_revive_charge = ReviveCharge(
                name="死亡复生·Ⅱ",
                pct=0.66,
                effect_tier=2,
                source_base_hp=unit.base_hp_max,
                tier=EffectTier.HIGH,
                is_death_revive=True,
            )
        # 205397:3：契约精灵死亡时给一次[复生·Ⅱ]。
        for ally in side.all_roster():
            if not ally.is_contract:
                continue
            if any(charge.name == "复生·Ⅱ" for charge in ally.death_revives):
                continue
            ally.death_revives.append(
                ReviveCharge(
                    name="复生·Ⅱ",
                    pct=0.66,
                    effect_tier=2,
                    source_base_hp=unit.base_hp_max,
                    tier=EffectTier.HIGH,
                    is_death_revive=True,
                )
            )

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0, target_mode="front")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        for result in results:
            if getattr(result, "dodged", False):
                continue
            target = _find_target(engine, result)
            if target is not None:
                _add_extra_damage_ii(unit, target)
                break
        # 205397:2：自身获得 90% 受伤减少，持续 1 次攻击。
        unit.add_status(
            StatusInstance(
                name="受伤降低",
                value=0.90,
                tier=EffectTier.LINGCHU,
                polarity="other",
                source_unit_id=unit.uid,
                source_team_id=unit.team_id,
                remaining_turns=1,
                timing_unit="hits",
                independent=True,
                meta={"shenyun_5397_lotus": True},
            )
        )

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        for index, status in enumerate(unit.statuses):
            if status.name == "受伤降低" and status.meta.get("shenyun_5397_lotus"):
                unit.statuses.pop(index)
                break


@register_race(5792)
class ShenyunMeier5792Handler(SkillHandler):
    """[神运]绘梦成境·梅尔。"""

    CNAME = "绘梦成境·梅尔"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update(
            {
                "免疫初级负面",
                "反弹伤害归零",
                "攻击满气势不增气势",
            }
        )
        unit.immunity = max(unit.immunity, 1)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=300.0 if is_super else 200.0, target_mode="front")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        # 205792:2：超杀后获得 3 点通灵之魂。
        engine.add_soul(unit.team_id, 3, f"{unit.name}超杀加魂")
        # 205792:3：己阵有神运伊桑时，令其获得 1 次免疫（仅一次）。
        partner = next(
            (
                ally
                for ally in engine.sides[unit.team_id].alive_units()
                if ally.race_id == ISAN_RACE
            ),
            None,
        )
        if partner is not None and not unit.skill_budgets.get("shenyun_5792_isan_immune"):
            unit.skill_budgets["shenyun_5792_isan_immune"] = 1
            partner.immunity = max(partner.immunity, 1)

    def on_after_hit(self, engine, unit: Unit, target: Unit, hit_res, is_super: bool) -> None:
        if not getattr(hit_res, "dodged", False) and target is not None:
            _add_extra_damage_ii(unit, target)

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if attacker is not None and not getattr(hit_res, "dodged", False):
            _add_extra_damage_ii(unit, attacker)

    def on_ally_after_cast(self, engine, unit: Unit, actor: Unit, is_super: bool, results) -> None:
        """305792:2/3：三神攻时，神攻击杀目标降敌 2 魂，全阵上限 6 次。"""
        if engine.hero_skills.get(unit.team_id) != 305792:
            return
        side = engine.sides[unit.team_id]
        used = [
            ally for ally in side.all_roster()
            if ally.summoned_entered and not ally.is_envoy and not ally.is_phantom
        ]
        if sum(1 for ally in used if ally.base_role() == "神攻") < 3:
            return
        if actor.base_role() != "神攻":
            return
        kills = [
            result for result in results
            if getattr(result, "died", False)
            and getattr(result, "target_team", None) != unit.team_id
        ]
        if not kills:
            return
        used = int(unit.skill_budgets.get("shenyun_5792_hero_drains", 0))
        take = min(6 - used, len(kills))
        if take <= 0:
            return
        unit.skill_budgets["shenyun_5792_hero_drains"] = used + take
        engine.add_soul(1 - unit.team_id, -2 * take, f"{unit.name}英雄技降魂")


@register_race(5960)
class ShenyunHunter5960Handler(SkillHandler):
    """[神运]暮林猎影·猎人。"""

    CNAME = "暮林猎影·猎人"

    def _has_specialization(self, unit: Unit) -> bool:
        return "竞技专精" in unit.flags or unit.has_status("竞技专精")

    def _stealth_enemies(self, engine, unit: Unit) -> List[Unit]:
        return [
            enemy
            for enemy in engine.sides[1 - unit.team_id].alive_units()
            if enemy.has_status("隐身")
        ]

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update(
            {
                "免疫初级负面",
                "反弹伤害归零",
                "攻击满气势不增气势",
                "竞技专精",
            }
        )
        unit.add_status(
            StatusInstance(
                name="隐身",
                tier=EffectTier.HIGH,
                polarity="other",
                remaining_turns=1,
                timing_unit="big_round",
                independent=True,
            )
        )
        enemy = next(
            (
                target
                for target in engine.sides[1 - unit.team_id].alive_units()
                if target.x == unit.x and target.y == unit.y
            ),
            None,
        )
        if enemy is not None:
            applied = enemy.add_status(
                StatusInstance(
                    name="眩晕",
                    tier=EffectTier.HIGH,
                    polarity="ctrl",
                    source_unit_id=unit.uid,
                    source_team_id=unit.team_id,
                    remaining_turns=1,
                    timing_unit="big_round",
                    independent=True,
                )
            )
            if not applied:
                engine.add_soul(1 - unit.team_id, -2, f"{unit.name}眩晕免疫降魂")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super and self._has_specialization(unit) and self._stealth_enemies(engine, unit):
            return SkillSpec(mult_pct=300.0, target_mode="all", target_count=99)
        return SkillSpec(mult_pct=200.0 if is_super else 100.0, target_mode="front")

    def select_targets(self, engine, unit: Unit, is_super: bool, spec: SkillSpec, enemy_side):
        if is_super and self._has_specialization(unit):
            stealth = self._stealth_enemies(engine, unit)
            if stealth:
                return sorted(stealth, key=lambda target: (target.y, target.x, target.uid))
        return super().select_targets(engine, unit, is_super, spec, enemy_side)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        for target in targets:
            if not target.is_action_locked():
                continue
            target.dodge_rate = max(0.0, target.dodge_rate - 1.20)
            target.block_rate = max(0.0, target.block_rate - 1.20)
            target.add_status(
                StatusInstance(
                    name="狩猎锁定",
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_neg",
                    source_unit_id=unit.uid,
                    source_team_id=unit.team_id,
                    remaining_turns=2,
                    timing_unit="hits",
                    independent=True,
                )
            )

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        # 105960:2 / 205960:3：每次出手后获得[连击]。
        engine.enqueue_extra_hit(unit, count=1)


__all__ = [
    "ShenyunLuoshiqi5612Handler",
    "ShenyunMoyan5397Handler",
    "ShenyunMeier5792Handler",
    "ShenyunHunter5960Handler",
]

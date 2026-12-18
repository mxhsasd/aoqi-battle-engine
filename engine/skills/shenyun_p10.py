"""神运 P3 第 630 批：5882/5886/5931/5986/6013/6198/6312/6330。"""

from __future__ import annotations

from typing import List, Optional

from ..models import EffectTier, ReviveCharge, StatusInstance, Unit, normalize_attr
from .registry import SkillHandler, SkillSpec, get_handler_for_unit, register_race
from .shenyun_p1 import _is_female
from .shenyun_p2 import _grant_revive
from .shenyun_p5 import _add_status, _allies, _death_revive, _enemies
from .shenyun_p9 import _add_death_revive


def _max_atk(unit: Unit) -> float:
    return max(float(unit.patk), float(unit.matk), float(unit.atk))


def _attr_is(unit: Unit, *attrs: str) -> bool:
    return normalize_attr(unit.attr) in set(attrs)


def _other_allies(engine, unit: Unit) -> List[Unit]:
    return [a for a in _allies(engine, unit) if a.uid != unit.uid]


def _front_in_row(engine, unit: Unit, *, attr: Optional[str] = None) -> Optional[Unit]:
    candidates = [
        a for a in _other_allies(engine, unit)
        if a.y == unit.y and (attr is None or _attr_is(a, attr))
    ]
    return min(candidates, key=lambda a: (a.x, a.uid), default=None)


def _enemy_front_in_row(engine, unit: Unit, *, attr: Optional[str] = None) -> Optional[Unit]:
    candidates = [
        e for e in _enemies(engine, unit)
        if e.y == unit.y and (attr is None or _attr_is(e, attr))
    ]
    return min(candidates, key=lambda e: (e.x, e.uid), default=None)


def _element_activate(engine, unit: Unit, attr: str, flag: str) -> None:
    """元素技：改自身属性，并给全阵同属性精灵挂[元素活化]。"""
    unit.attr = attr
    for ally in _allies(engine, unit):
        if normalize_attr(ally.attr) != attr:
            continue
        if not ally.has_status("元素活化"):
            ally.add_status(StatusInstance(
                name="元素活化", tier=EffectTier.LINGCHU, polarity="other",
                source_unit_id=unit.uid, source_team_id=unit.team_id,
                remaining_turns=None, independent=True,
            ))
        ally.flags.add(flag)


@register_race(5882)
class ShenyunHuanyue5882Handler(SkillHandler):
    """幻月花庭·诺雅。"""

    CNAME = "幻月花庭·诺雅"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫气势降低")
        unit.flags.add("非直接伤害归零")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        count = int(unit.skill_budgets.get("shenyun_5882_combo", 0))
        if count >= 3:
            return
        target = _front_in_row(engine, unit, attr="神幻")
        if target is None:
            target = _front_in_row(engine, unit, attr="神无极")
        if target is None:
            return
        engine.grant_combo(target, source_id=unit.race_id, generation="legacy",
                           mode="conditional")
        _add_status(target, "连携", turns=1, timing="casts", source=unit, polarity="buff")
        unit.skill_budgets["shenyun_5882_combo"] = count + 1

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if not unit.alive:
            return
        mark_count = int(unit.skill_budgets.get("shenyun_5882_marks", 0))
        if mark_count >= 3:
            return
        _add_status(attacker, "幻月印记", turns=1, timing="big_round",
                    source=unit, polarity="high_neg")
        attacker.block_rate = max(0.0, attacker.block_rate - 1.20)
        attacker.anti_crit_rate = max(0.0, attacker.anti_crit_rate - 1.20)
        unit.skill_budgets["shenyun_5882_marks"] = mark_count + 1
        row = [a for a in _allies(engine, unit) if a.y == unit.y]
        if row:
            lowest = min(row, key=lambda a: (a.vigour, a.uid))
            lowest.vigour = lowest.vigour_max

    def on_after_hit(self, engine, unit: Unit, target: Unit, hit_res, is_super: bool) -> None:
        if not target.has_status("幻月印记"):
            return
        target.statuses = [s for s in target.statuses if s.name != "幻月印记"]
        marked = next(
            (a for a in _allies(engine, unit)
             if "神幻诺雅" in a.name or ("诺雅" in a.name and _attr_is(a, "神幻"))),
            None,
        )
        if marked is not None:
            _grant_revive(engine, unit, marked, name="复生·Ⅲ", pct=1.0, effect_tier=3)
            marked.vigour = min(marked.vigour_max, marked.vigour + 100)

    def activate_element_skill(self, engine, unit: Unit, target: Optional[Unit] = None) -> None:
        _element_activate(engine, unit, "神幻", "shenyun_5882_element_soul")


@register_race(5886)
class ShenyunKala5886Handler(SkillHandler):
    """万圣绮夜·卡拉。"""

    CNAME = "万圣绮夜·卡拉"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫气势降低")
        if sum(1 for a in _allies(engine, unit) if _attr_is(a, "神幻", "神无极")) >= 3:
            target = _enemy_front_in_row(engine, unit, attr="神幻")
            if target is None:
                target = _enemy_front_in_row(engine, unit, attr="神无极")
            if target is not None:
                target.vigour = max(0, target.vigour - 35)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        count = int(unit.skill_budgets.get("shenyun_5886_trigger", 0))
        if count >= 3:
            return
        _add_death_revive(unit, "死亡复生·Ⅲ", 1.0, 3)
        _add_status(unit, "迷幻舞会", turns=99, timing="big_round",
                    source=unit, polarity="buff")
        unit.skill_budgets["shenyun_5886_trigger"] = count + 1

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        status = next((s for s in unit.statuses if s.name == "迷幻舞会"), None)
        if status is None:
            return
        alive = [a for a in _allies(engine, unit) if _attr_is(a, "神幻")]
        if alive:
            engine.add_soul(1 - unit.team_id, -len(alive), f"{unit.name}迷幻舞会")
        unit.statuses = [s for s in unit.statuses if s is not status]

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if getattr(hit_res, "countered", False):
            return
        count = int(unit.skill_budgets.get("shenyun_5886_soul", 0))
        if count >= 3:
            return
        unit.skill_budgets["shenyun_5886_soul"] = count + 1
        engine.add_soul(1 - unit.team_id, -1, f"{unit.name}受击降魂")

    def activate_element_skill(self, engine, unit: Unit, target: Optional[Unit] = None) -> None:
        _element_activate(engine, unit, "神幻", "shenyun_5886_element_soul")


@register_race(5931)
class ShenyunLonghuang5931Handler(SkillHandler):
    """圣元龙皇·诺亚。"""

    CNAME = "圣元龙皇·诺亚"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫气势降低")
        unit.flags.add("非直接伤害归零")
        _add_death_revive(unit, "死亡复生·Ⅲ", 1.0, 3)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=100.0, segments=3, target_mode="row",
                             target_count=2)
        return SkillSpec(mult_pct=100.0, segments=2)

    def select_targets(self, engine, unit: Unit, is_super: bool, spec: SkillSpec, enemy_side):
        if not is_super:
            return super().select_targets(engine, unit, is_super, spec, enemy_side)
        primary = enemy_side.default_primary_target(unit)
        if primary is None:
            return []
        row = sorted(
            (u for u in enemy_side.alive_units() if u.y == primary.y),
            key=lambda u: (u.x, u.uid),
        )
        return row[:2]

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        if any(getattr(r, "died", False) for r in results):
            engine.add_soul(1 - unit.team_id, -3, f"{unit.name}击杀降魂")

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if int(unit.skill_budgets.get("shenyun_5931_stealth", 0)):
            return
        unit.skill_budgets["shenyun_5931_stealth"] = 1
        _add_status(unit, "隐身", turns=1, timing="big_round", source=unit, polarity="buff")

    def activate_element_skill(self, engine, unit: Unit, target: Optional[Unit] = None) -> None:
        _element_activate(engine, unit, "神光", "shenyun_5931_element_soul")


@register_race(5986)
class ShenyunLucyfa5986Handler(SkillHandler):
    """血咒堕天·路西法。"""

    CNAME = "血咒堕天·路西法"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("攻击无视免疫")
        _add_death_revive(unit, "死亡复生·Ⅲ", 1.0, 3)
        if sum(1 for a in _allies(engine, unit) if _attr_is(a, "神火", "神无极")) >= 3:
            target = _enemy_front_in_row(engine, unit, attr="神火")
            if target is None:
                target = _enemy_front_in_row(engine, unit, attr="神无极")
            if target is not None and not _add_status(
                    target, "眩晕", turns=1, timing="big_round",
                    source=unit, polarity="ctrl"):
                engine.add_soul(1 - unit.team_id, -2, f"{unit.name}眩晕免疫补偿")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if not is_super or not targets:
            return
        target = targets[0]
        target.block_rate = max(0.0, target.block_rate - 0.80)
        target.dodge_rate = max(0.0, target.dodge_rate - 0.80)
        _add_status(target, "格挡闪避降低", value=0.80, turns=2, timing="hits",
                    source=unit, polarity="high_neg")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super or not results:
            return
        count = int(unit.skill_budgets.get("shenyun_5986_stun", 0))
        if count >= 3:
            return
        target = getattr(results[0], "target", None)
        if target is None:
            return
        if not _add_status(target, "眩晕", turns=1, timing="big_round",
                           source=unit, polarity="ctrl"):
            engine.add_soul(1 - unit.team_id, -2, f"{unit.name}眩晕免疫补偿")
        unit.skill_budgets["shenyun_5986_stun"] = count + 1

    def activate_element_skill(self, engine, unit: Unit, target: Optional[Unit] = None) -> None:
        _element_activate(engine, unit, "神火", "shenyun_5986_element_soul")


@register_race(6013)
class ShenyunLongzun6013Handler(SkillHandler):
    """辉照璨金·龙尊。"""

    CNAME = "辉照璨金·龙尊"

    def _contracts(self, engine, unit: Unit) -> List[Unit]:
        return [a for a in engine.sides[unit.team_id].units
                if a.is_contract and a.uid != unit.uid]

    def _summon_contract(self, engine, unit: Unit) -> Optional[Unit]:
        contracts = self._contracts(engine, unit)
        if not contracts:
            return None
        contract = next((a for a in contracts if not a.summoned_entered), contracts[0])
        contract.summoned_entered = True
        get_handler_for_unit(contract.race_id, contract.name).on_battle_enter(engine, contract)
        return contract

    def on_battle_enter(self, engine, unit: Unit) -> None:
        contract = self._summon_contract(engine, unit)
        if contract is None:
            return
        unit.flags.add("携带契约")
        engine.grant_combo(unit, source_id=unit.race_id, generation="legacy", mode="direct")
        _add_status(unit, "连携", turns=1, timing="casts", source=unit, polarity="buff")
        _add_status(unit, "免伤", turns=1, timing="hits", source=unit, polarity="buff")
        unit.no_damage = max(unit.no_damage, 1)
        _add_status(contract, "免伤", turns=1, timing="hits", source=unit, polarity="buff")
        contract.no_damage = max(contract.no_damage, 1)
        if "龙尊权能" in contract.flags:
            unit.flags.add("最速之矛")
            unit.flags.add("攻击无视免疫")
            unit.hit_rate += 1.20
            unit.pierce_rate += 1.20

    def on_owner_death(self, engine, unit: Unit) -> None:
        contract = self._summon_contract(engine, unit)
        if contract is not None:
            contract.no_damage = max(contract.no_damage, 1)
            _add_status(contract, "免伤", turns=1, timing="hits", source=unit, polarity="buff")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super or not results:
            return
        target = getattr(results[0], "target", None)
        if target is None:
            return
        for enemy in _enemies(engine, unit):
            if enemy.y == target.y:
                _add_status(enemy, "额外伤害·Ⅱ", value=0.50 * _max_atk(unit),
                            turns=1, timing="own_full_turn", source=unit, polarity="high_neg")
        engine.add_soul(1 - unit.team_id, -2, f"{unit.name}龙尊降魂")


@register_race(6198)
class ShenyunNuoya6198Handler(SkillHandler):
    """双生并耀·诺雅。"""

    CNAME = "双生并耀·诺雅"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫气势降低")
        unit.flags.add("非直接伤害归零")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        count = int(unit.skill_budgets.get("shenyun_6198_immunity", 0))
        if count >= 3:
            return
        others = sorted(_other_allies(engine, unit),
                        key=lambda a: (a.vigour, a.uid), reverse=True)[:2]
        for target in [unit] + others:
            target.immunity = max(target.immunity, 1)
            _add_status(target, "免疫", turns=1, timing="hits",
                        source=unit, polarity="buff")
        unit.skill_budgets["shenyun_6198_immunity"] = count + 1

    def on_owner_death(self, engine, unit: Unit) -> None:
        count = int(unit.skill_budgets.get("shenyun_6198_death", 0))
        if count >= 2:
            return
        unit.skill_budgets["shenyun_6198_death"] = count + 1
        target = next(
            (a for a in engine.sides[unit.team_id].units
             if a.uid != unit.uid
             and ("神幻龙皇诺雅" in a.name or ("诺雅" in a.name and _attr_is(a, "神幻")))),
            None,
        )
        if target is not None:
            _grant_revive(engine, unit, target, name="复生·Ⅲ", pct=1.0, effect_tier=3)
            engine.grant_combo(target, source_id=unit.race_id, generation="legacy",
                               mode="conditional")
            _add_status(target, "连携", turns=1, timing="casts",
                        source=unit, polarity="buff")


@register_race(6312)
class ShenyunDishitian6312Handler(SkillHandler):
    """星极龙皇·帝释天。"""

    CNAME = "星极龙皇·帝释天"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        same_pos = [
            e for e in _enemies(engine, unit)
            if e.x == unit.x and e.y == unit.y and "通灵师" not in (e.role or "")
        ]
        if same_pos:
            same_pos[0].vigour = max(0, same_pos[0].vigour - 100)
        else:
            _add_status(unit, "超星智慧", turns=99, timing="big_round",
                        source=unit, polarity="buff")

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if unit.vigour >= unit.vigour_max:
            engine.add_soul(unit.team_id, 2, f"{unit.name}满气势回魂")
        else:
            unit.vigour = unit.vigour_max

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if not is_super:
            return
        unit.hit_rate += 1.20
        unit.pierce_rate += 1.20
        unit.crit_rate += 1.20
        _add_status(unit, "命中破击暴击提升", turns=2, timing="big_round",
                    source=unit, polarity="buff")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        unit.transformed_from = unit.race_id
        unit.flags.add("神运超神龙")
        unit.name = "神运超神龙"
        unit.vigour = min(unit.vigour_max, unit.vigour + 100)
        engine.enqueue_extra_hit(unit, count=1)
        _add_status(unit, "连击", turns=1, timing="casts", source=unit, polarity="buff")


@register_race(6330)
class ShenyunAiling6330Handler(SkillHandler):
    """并灵誓约·爱灵。"""

    CNAME = "并灵誓约·爱灵"

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if not targets:
            return
        target = targets[0]
        if target.hp >= target.hp_max:
            unit.dmg_amp += 0.20
            unit.pierce_rate += 1.20
            unit.flags.add("shenyun_6330_full_hp_boost")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if "shenyun_6330_full_hp_boost" not in unit.flags:
            return
        unit.flags.discard("shenyun_6330_full_hp_boost")
        unit.dmg_amp = max(0.0, unit.dmg_amp - 0.20)
        unit.pierce_rate = max(0.0, unit.pierce_rate - 1.20)

    def on_resonance(self, engine, unit: Unit) -> None:
        unit.hp = unit.hp_max
        for status in list(unit.statuses):
            if status.name in ("眩晕", "无法行动", "强力枷锁", "灵力枷锁",
                               "暗影枷锁", "魔气枷锁", "无法回血", "疗愈衰减"):
                unit.statuses.remove(status)
        unit.flags.add("通灵形态")


__all__ = [
    "ShenyunHuanyue5882Handler",
    "ShenyunKala5886Handler",
    "ShenyunLonghuang5931Handler",
    "ShenyunLucyfa5986Handler",
    "ShenyunLongzun6013Handler",
    "ShenyunNuoya6198Handler",
    "ShenyunDishitian6312Handler",
    "ShenyunAiling6330Handler",
]

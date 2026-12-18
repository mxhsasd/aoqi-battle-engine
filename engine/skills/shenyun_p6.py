"""神运 P3 第 626 批：5914/5923/5930/5966/5967/5974/6049/6225。"""

from __future__ import annotations

from typing import List

from ..models import EffectTier, Unit, normalize_attr
from .registry import SkillHandler, register_race
from .shenyun_p2 import _grant_revive
from .shenyun_p5 import _add_status, _allies, _death_revive, _enemies, _first_per_row, _shield


def _max_atk(unit: Unit) -> float:
    return max(float(unit.patk), float(unit.matk))


def _adjacent_targets(enemy_side, target: Unit) -> List[Unit]:
    same_row = [u for u in enemy_side.alive_units() if u.y == target.y and u.uid != target.uid]
    same_row.sort(key=lambda u: (abs(u.x - target.x), u.x))
    if len(same_row) >= 2:
        return same_row[:2]
    others = [u for u in enemy_side.alive_units() if u.uid != target.uid and u not in same_row]
    others.sort(key=lambda u: (abs(u.y - target.y), abs(u.x - target.x)))
    return (same_row + others)[:2]


def _last_enemies(engine, unit: Unit, count: int) -> List[Unit]:
    return sorted(_enemies(engine, unit), key=lambda u: u.y, reverse=True)[:count]


@register_race(5914)
class ShenyunYueying5914Handler(SkillHandler):
    CNAME = "影寂极夜·月影王"

    def _add_stack(self, unit: Unit) -> None:
        stacks = min(4, int(unit.skill_budgets.get("shenyun_5914_stacks", 0)) + 1)
        unit.skill_budgets["shenyun_5914_stacks"] = stacks
        dodge = {1: 0.60, 2: 1.20, 3: 2.40, 4: 3.00}.get(stacks, 0.0)
        unit.dodge_rate = max(unit.dodge_rate, dodge)

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫初级负面")
        unit.flags.add("反弹伤害归零")
        contracts = [a for a in _allies(engine, unit) if a.is_contract]
        for ally in contracts:
            ally.dmg_amp += 0.10
            ally.dmg_red = max(ally.dmg_red, 0.10)
        if contracts:
            unit.flags.add("契约召唤")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        self._add_stack(unit)
        for ally in _allies(engine, unit):
            if ally.is_contract:
                self._add_stack(ally)


@register_race(5923)
class ShenyunElizabeth5923Handler(SkillHandler):
    CNAME = "拾光流年·伊丽莎白"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫初级负面")
        unit.flags.add("反弹伤害归零")
        unit.flags.add("免疫气势降低")
        unit.flags.add("非直接伤害归零")
        for ally in _allies(engine, unit):
            if "修尔" in ally.name:
                _add_status(unit, "极限闪避", turns=99, timing="big_round",
                            source=unit, polarity="buff")
                unit.dodge_rate = max(unit.dodge_rate, 2.50)
                _death_revive(ally, 1.0, 3)
                break

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if not targets:
            return
        count = int(unit.skill_budgets.get("shenyun_5923_decay", 0))
        if count < 3:
            _add_status(targets[0], "疗愈衰减·Ⅳ", value=1.33 * unit.hp_max,
                        tier=EffectTier.LINGCHU, polarity="lingchu_neg",
                        turns=1, timing="hits", source=unit)
            unit.skill_budgets["shenyun_5923_decay"] = count + 1


@register_race(5930)
class ShenyunScorpio5930Handler(SkillHandler):
    CNAME = "天蝎座·丝可碧"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        if getattr(engine, "is_hunt", True):
            unit.flags.add("狩猎专精")
            _death_revive(unit, 1.0, 3)
            _death_revive(unit, 1.0, 3)
            _add_status(unit, "蚀骨还魂", turns=99, timing="big_round",
                        source=unit, polarity="buff")

    def on_ally_being_hit(self, engine, unit: Unit, attacker: Unit, target: Unit,
                          hit_res, is_super: bool) -> None:
        if getattr(hit_res, "dodged", False) or getattr(hit_res, "immune", False):
            unit.vigour = min(unit.vigour_max, unit.vigour + 50)
        if (abs(target.x - unit.x) + abs(target.y - unit.y) == 1
                and unit.has_status("蚀骨还魂")
                and unit.vigour >= 150
                and int(unit.skill_budgets.get("shenyun_5930_revive", 0)) < 2
                and not target.alive):
            unit.vigour -= 150
            unit.skill_budgets["shenyun_5930_revive"] = int(
                unit.skill_budgets.get("shenyun_5930_revive", 0)
            ) + 1
            _grant_revive(engine, unit, target, name="复生·Ⅲ", pct=1.0, effect_tier=3)


@register_race(5966)
class ShenyunQinglong5966Handler(SkillHandler):
    CNAME = "玄冥影逆·青龙"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        roles = [a.role for a in _allies(engine, unit)]
        if sum(1 for r in roles if r in {"attack", "balance"}) >= 3:
            unit.flags.add("冲云裂境")
        unit.dmg_amp += 0.60
        unit.dmg_red = max(unit.dmg_red, 0.60)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        engine.add_soul(unit.team_id, 2, f"{unit.name}通灵之魂")
        for target in _last_enemies(engine, unit, 2):
            _add_status(target, "额外伤害·Ⅱ", value=0.50 * _max_atk(unit),
                        turns=1, timing="hits", source=unit, polarity="high_neg")

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        count = int(unit.skill_budgets.get("shenyun_5966_extra", 0))
        if count < 3:
            targets = _last_enemies(engine, unit, 1)
            if targets:
                _add_status(targets[0], "额外伤害·Ⅱ", value=0.50 * _max_atk(unit),
                            turns=1, timing="hits", source=unit, polarity="high_neg")
                unit.skill_budgets["shenyun_5966_extra"] = count + 1

    def on_ally_being_hit(self, engine, unit: Unit, attacker: Unit, target: Unit,
                          hit_res, is_super: bool) -> None:
        if "冲云裂境" not in unit.flags:
            return
        if target.x == 0 and not unit.skill_budgets.get("shenyun_5966_stun"):
            unit.skill_budgets["shenyun_5966_stun"] = 1
            _add_status(attacker, "眩晕", turns=1, timing="big_round",
                        source=unit, polarity="high_neg")


@register_race(5967)
class ShenyunSagittarius5967Handler(SkillHandler):
    CNAME = "射手座·塞吉塔"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        _death_revive(unit, 1.0, 3)
        if getattr(engine, "is_hunt", True):
            unit.flags.add("狩猎专精")
            unit.flags.add("穿云箭雨")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if "狩猎专精" in unit.flags:
            count = int(unit.skill_budgets.get("shenyun_5967_stun", 0))
            if count < 3:
                targets = _enemies(engine, unit)
                if targets:
                    _add_status(targets[0], "眩晕", turns=1, timing="big_round",
                                source=unit, polarity="high_neg")
                    unit.skill_budgets["shenyun_5967_stun"] = count + 1
                    unit.vigour = unit.vigour_max
        if "穿云箭雨" in unit.flags:
            for _ in range(2):
                targets = _enemies(engine, unit)
                if not targets:
                    break
                target = min(targets, key=lambda u: u.hp)
                _add_status(target, "毁灭伤害·Ⅱ", value=0.50 * _max_atk(unit),
                            turns=1, timing="hits", source=unit, polarity="high_neg")


@register_race(5974)
class ShenyunPandora5974Handler(SkillHandler):
    CNAME = "梦蝶初绽·潘多拉"

    def select_targets(self, engine, unit: Unit, is_super: bool, spec, enemy_side):
        targets = super().select_targets(engine, unit, is_super, spec, enemy_side)
        if not targets:
            return targets
        primary = targets[0]
        return [primary] + _adjacent_targets(enemy_side, primary)

    def on_battle_enter(self, engine, unit: Unit) -> None:
        front = next((a for a in _allies(engine, unit)
                      if a.x == unit.x and a.y < unit.y and normalize_attr(a.attr) == "神盾"), None)
        if front is not None:
            unit.dmg_amp += 0.20
            unit.hit_rate = max(unit.hit_rate, 0.80)
        for ally in _allies(engine, unit):
            if "阿瑞斯" in ally.name:
                ally.dmg_red = max(ally.dmg_red, 0.60)
                _add_status(ally, "集中·横向", turns=2, timing="big_round",
                            source=unit, polarity="buff")
                _add_status(unit, "抢占先机", turns=2, timing="big_round",
                            source=unit, polarity="buff")
                break

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if unit.has_status("抢占先机") and not unit.skill_budgets.get("shenyun_5974_opening"):
            unit.skill_budgets["shenyun_5974_opening"] = 1
            if hasattr(engine, "grant_combo"):
                engine.grant_combo(unit, "shenyun_5974_opening", generation="lingchu",
                                   mode="conditional")


@register_race(6049)
class ShenyunGabriel6049Handler(SkillHandler):
    CNAME = "神谕圣女·伽百璃"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.dmg_red = max(unit.dmg_red, 0.60)
        unit.flags.add("非直接伤害归零")
        unit.hp_max *= 2.0
        unit.base_hp_max *= 2.0
        unit.hp *= 2.0
        attrs = {normalize_attr(a.attr) for a in _allies(engine, unit)}
        if len(attrs) <= 2:
            for first in _first_per_row(engine, unit.team_id):
                _add_status(first, "神谕祝福", turns=2, timing="big_round",
                            source=unit, polarity="buff")
                first.anti_crit_rate = max(first.anti_crit_rate, 1.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        count = int(unit.skill_budgets.get("shenyun_6049_bless", 0))
        if count >= 2:
            return
        allies = sorted(_allies(engine, unit), key=lambda u: u.hp)[:2]
        for ally in allies:
            _grant_revive(engine, unit, ally, name="复生·Ⅲ", pct=1.0, effect_tier=3)
        blessed = [a for a in _allies(engine, unit) if a.has_status("神谕祝福")]
        if blessed:
            share = unit.hp_max / len(blessed)
            for ally in blessed:
                ally.shield_bb += share
        unit.skill_budgets["shenyun_6049_bless"] = count + 1

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        engine.add_soul(1 - unit.team_id, -1, f"{unit.name}神谕降魂")


@register_race(6225)
class ShenyunXuanwu6225Handler(SkillHandler):
    CNAME = "玄天铁甲·玄武"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.dmg_red = max(unit.dmg_red, 0.60)
        shields = [a for a in _allies(engine, unit) if normalize_attr(a.attr) == "神盾"]
        if len(shields) >= 2:
            for ally in shields:
                ally.block_rate = max(ally.block_rate, 0.60)
                ally.dmg_red = max(ally.dmg_red, 0.20)
            for ally in _allies(engine, unit):
                if normalize_attr(ally.attr) != "神盾":
                    ally.block_rate = max(ally.block_rate, 1.20)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not unit.skill_budgets.get("shenyun_6225_revives"):
            unit.skill_budgets["shenyun_6225_revives"] = 1
            for _ in range(3):
                _death_revive(unit, 1.0, 3)
        if results and results[0].target is not None:
            _add_status(results[0].target, "毁灭伤害·Ⅲ", value=0.75 * _max_atk(unit),
                        turns=1, timing="hits", source=unit, polarity="high_neg")

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        name = "毁灭伤害·Ⅲ" if getattr(hit_res, "blocked", False) else "额外伤害·Ⅲ"
        _add_status(attacker, name, value=0.75 * _max_atk(unit),
                    turns=1, timing="hits", source=unit, polarity="high_neg")


__all__ = [
    "ShenyunYueying5914Handler",
    "ShenyunElizabeth5923Handler",
    "ShenyunScorpio5930Handler",
    "ShenyunQinglong5966Handler",
    "ShenyunSagittarius5967Handler",
    "ShenyunPandora5974Handler",
    "ShenyunGabriel6049Handler",
    "ShenyunXuanwu6225Handler",
]

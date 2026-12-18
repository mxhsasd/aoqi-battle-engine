"""神运 P3 第 638 批：5990/6209/6340/5780。"""

from __future__ import annotations

from typing import List, Optional

from ..damage import DamageKind, strike
from ..models import EffectTier, StatusInstance, Unit
from .core_pets import _grant_lingdun
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p5 import _add_status, _allies, _death_revive, _enemies
from .shenyun_p10 import ShenyunAiling6330Handler


def _shield(unit: Unit, pct: float) -> float:
    value = _grant_lingdun(unit, pct)
    unit.skill_budgets["p18_shield_gained"] = float(
        unit.skill_budgets.get("p18_shield_gained", 0.0)) + value
    return value


def _first_per_row(units: List[Unit]) -> List[Unit]:
    rows = {}
    for unit in units:
        rows.setdefault(unit.y, []).append(unit)
    return [min(row, key=lambda u: (u.x, u.uid)) for row in rows.values() if row]


@register_race(5990)
class ShenyunNefelita5990Handler(SkillHandler):
    """虚构之神·奈非利塔。"""

    CNAME = "虚构之神·奈非利塔"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫初级负面", "免疫控制", "非直接伤害归零",
                           "免疫气势降低", "focus_ends_on_shield_zero"})
        unit.hp_max *= 2.0
        unit.hp = min(unit.hp_max, unit.hp * 2.0)
        unit.dmg_red = min(0.80, unit.dmg_red + 0.60)
        dragons = [u for u in _allies(engine, unit)
                   if "龙尊" in u.name or "龙皇" in u.name]
        for ally in sorted(dragons, key=lambda u: (-u.fight_power, u.uid))[:2]:
            ally.flags.add("龙尊权能")
        if "龙尊权能" in unit.flags:
            for ally in _first_per_row(_allies(engine, unit)):
                _add_status(ally, "虚构神力", turns=None, timing="big_round",
                            source=unit, polarity="buff")
        unit.skill_budgets["p18_shield_gained"] = 0.0
        unit.skill_budgets["p18_xin"] = 0
        unit.skill_budgets["p18_nefelita_super"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super or "龙尊权能" not in unit.flags:
            return
        if int(unit.skill_budgets.get("p18_nefelita_super", 0)) >= 3:
            return
        unit.skill_budgets["p18_nefelita_super"] = int(
            unit.skill_budgets.get("p18_nefelita_super", 0)) + 1
        _shield(unit, 1.0)
        engine.set_focus(unit, "集中·全体")
        unit.skill_budgets["p18_xin"] = int(unit.skill_budgets.get("p18_xin", 0)) + 2

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if unit.alive:
            _shield(unit, 0.25)

    def on_ally_being_hit(self, engine, unit: Unit, attacker: Unit,
                          target: Unit, hit_res, is_super: bool) -> None:
        if not target.alive or not target.has_status("虚构神力"):
            return
        damage = max(0.0, float(getattr(hit_res, "to_hp", 0.0) or 0.0))
        if damage:
            _shield(target, damage / max(1.0, target.base_hp_max))

    def on_after_hit(self, engine, unit: Unit, target: Unit, hit_res, is_super: bool) -> None:
        # 虚构神力：攻击后按本次伤害的 50% 获得灵盾。
        if unit.has_status("虚构神力") and unit.alive:
            damage = max(0.0, float(getattr(hit_res, "to_hp", 0.0) or 0.0))
            if damage:
                _shield(unit, damage / max(1.0, unit.base_hp_max) * 0.5)


@register_race(6209)
class ShenyunDante6209Handler(SkillHandler):
    """罪渊帝狱·但丁。"""

    CNAME = "罪渊帝狱·但丁"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"非直接伤害归零"})
        unit.hp_max *= 2.0
        unit.hp = min(unit.hp_max, unit.hp * 2.0)
        unit.dmg_red = min(0.60, unit.dmg_red + 0.25)
        unit.skill_budgets["dante_tianzai"] = 0
        unit.skill_budgets["dante_reduction"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_resonance(self, engine, unit: Unit) -> None:
        spent = int(getattr(engine, "_last_soul_spent", 0) or 0)
        if spent >= 4:
            for ally in _first_per_row(_allies(engine, unit)):
                _add_status(ally, "受伤降低", value=0.60, turns=1,
                            timing="hits", source=unit, polarity="buff")
        if spent >= 8:
            unit.skill_budgets["dante_tianzai"] = 3
        if spent >= 12:
            for ally in sorted((u for u in _allies(engine, unit) if u.alive),
                               key=lambda u: (u.hp / max(1.0, u.hp_max), u.uid))[:3]:
                ally.shield_att += 600000.0

    def on_ally_being_hit(self, engine, unit: Unit, attacker: Unit,
                          target: Unit, hit_res, is_super: bool) -> None:
        if not target.alive or target.base_role() != "神盾":
            return
        left = int(unit.skill_budgets.get("dante_tianzai", 0))
        if left <= 0 or not attacker.alive:
            return
        unit.skill_budgets["dante_tianzai"] = left - 1
        strike(unit, attacker, 50.0, kind=DamageKind.DESTROY, rng=engine.rng)


@register_race(6340)
class ShenyunAiling6340Handler(ShenyunAiling6330Handler):
    """炽焰誓约·爱灵（神火/神灵两形态）。"""

    CNAME = "炽焰誓约·爱灵"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫初级负面", "反弹伤害归零"})


@register_race(5780)
class ShenyunWujin5780Handler(SkillHandler):
    """焚业·无烬龙尊。"""

    CNAME = "焚业·无烬龙尊"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫初级负面", "免疫控制", "非直接伤害归零",
                           "攻击满气势不增气势"})
        dragons = [u for u in _allies(engine, unit)
                   if "龙尊" in u.name or "龙皇" in u.name]
        for ally in sorted(dragons, key=lambda u: (-u.fight_power, u.uid))[:2]:
            ally.flags.add("龙尊权能")
        _death_revive(unit, 1.0, 4)
        unit.skill_budgets["wujin5780_immortal"] = 1
        unit.skill_budgets["wujin5780_triggers"] = 0
        unit.skill_budgets["wujin5780_first_hit"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if (unit.alive and "龙尊权能" in unit.flags
                and not unit.skill_budgets.get("wujin5780_first_hit")):
            unit.skill_budgets["wujin5780_first_hit"] = 1
            _add_status(unit, "隐身", turns=1, timing="big_round",
                        source=unit, polarity="buff")
            unit.matk += 150000.0

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super or "龙尊权能" not in unit.flags:
            return
        if int(unit.skill_budgets.get("wujin5780_triggers", 0)) >= 3:
            return
        unit.skill_budgets["wujin5780_triggers"] = int(
            unit.skill_budgets.get("wujin5780_triggers", 0)) + 1
        enemies = sorted(_enemies(engine, unit),
                         key=lambda u: (u.fight_power, u.y, u.x, u.uid))
        for i, target in enumerate(enemies):
            if not target.alive:
                continue
            grade = max(1, 4 - i)  # 目标顺序越后，毁灭等级越低
            pct = {4: 100.0, 3: 75.0, 2: 50.0, 1: 25.0}[grade]
            hr = strike(unit, target, pct, kind=DamageKind.DESTROY, rng=engine.rng)
            if hr.died:
                engine._handle_true_deaths([target])

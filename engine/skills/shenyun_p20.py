"""神运 P3 第 640 批：6532/6645/6203/6197。"""

from __future__ import annotations

from typing import List

from ..damage import DamageKind, strike
from ..models import Unit
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p5 import _add_status, _allies, _death_revive, _enemies


def _lowest_hp(units: List[Unit], count: int) -> List[Unit]:
    return sorted((u for u in units if u.alive),
                  key=lambda u: (u.hp / max(1.0, u.hp_max), u.uid))[:count]


def _shield(unit: Unit, value: float) -> None:
    unit.shield_att += max(0.0, float(value))


@register_race(6532)
class ShenyunMimengli6532Handler(SkillHandler):
    """灵初溯游洄梦·弥梦离。"""

    CNAME = "灵初溯游洄梦·弥梦离"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"灵初被动"})
        unit.dmg_red = min(0.90, unit.dmg_red + 0.30)
        unit.dmg_amp = getattr(unit, "dmg_amp", 0.0) + 0.30
        unit.skill_budgets["p20_6532_rounds"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=400.0 if is_super else 200.0)

    def on_big_round_start(self, engine, unit: Unit) -> None:
        if int(getattr(engine, "current_big_round", 0) or 0) <= 3:
            _shield(unit, unit.base_hp_max * 0.30)
        count = int(unit.skill_budgets.get("p20_6532_rounds", 0)) + 1
        unit.skill_budgets["p20_6532_rounds"] = count
        if count % 3 == 0:
            if unit.dmg_red < 0.90:
                unit.dmg_red = min(0.90, unit.dmg_red + 0.15)
            else:
                unit.dmg_amp = getattr(unit, "dmg_amp", 0.0) + 0.30

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        # 气势之种/灵盾之种：给目标纵列最多3个存活单位各挂1次。
        targets = [u for u in _enemies(engine, unit) if u.alive]
        for target in targets[:3]:
            _add_status(target, "气势之种", turns=1, timing="hits",
                        source=unit, polarity="debuff")
            _add_status(target, "灵盾之种", turns=1, timing="hits",
                        source=unit, polarity="debuff")


@register_race(6645)
class ShenyunCiyuan6645Handler(SkillHandler):
    """灵初御界次元·龙尊。"""

    CNAME = "灵初御界次元·龙尊"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"灵初被动", "龙尊觉醒", "免疫初级负面",
                           "免疫控制", "非直接伤害归零"})
        unit.skill_budgets["p20_6645_crit"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=300.0 if is_super else 150.0,
                         segments=3 if is_super else 2)

    def on_before_cast(self, engine, unit: Unit, is_super: bool,
                       targets: List[Unit]) -> None:
        if "龙尊权能" in unit.flags and not unit.skill_budgets.get("p20_6645_crit"):
            unit.skill_budgets["p20_6645_crit"] = 1
            unit.crit_mult = getattr(unit, "crit_mult", 1.5) + 0.40

    def on_after_hit(self, engine, unit: Unit, target: Unit, hit_res,
                     is_super: bool) -> None:
        if getattr(hit_res, "died", False):
            engine.souls[1 - unit.team_id].add(-1, "御界次元击杀")


@register_race(6203)
class ShenyunDiamondDante6203Handler(SkillHandler):
    """神运钻石但丁。"""

    CNAME = "神运钻石但丁"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"非直接伤害归零"})
        unit.hp_max *= 2.0
        unit.hp = min(unit.hp_max, unit.hp * 2.0)
        unit.dmg_red = min(0.60, unit.dmg_red + 0.25)
        unit.skill_budgets["p20_6203_tianzai"] = 0
        unit.skill_budgets["p20_6203_shields"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_resonance(self, engine, unit: Unit) -> None:
        spent = int(getattr(engine, "_last_soul_spent", 0) or 0)
        if spent >= 4:
            for ally in _first_row_front(_allies(engine, unit)):
                _add_status(ally, "受伤降低", value=0.60, turns=1,
                            timing="hits", source=unit, polarity="buff")
        if spent >= 8:
            unit.skill_budgets["p20_6203_tianzai"] = 3
        if spent >= 12:
            for ally in _lowest_hp(_allies(engine, unit), 3):
                _shield(ally, 600000.0)

    def on_ally_being_hit(self, engine, unit: Unit, attacker: Unit,
                          target: Unit, hit_res, is_super: bool) -> None:
        if not target.alive or target.base_role() != "神盾":
            return
        left = int(unit.skill_budgets.get("p20_6203_tianzai", 0))
        if left <= 0 or not attacker.alive:
            return
        unit.skill_budgets["p20_6203_tianzai"] = left - 1
        strike(unit, attacker, 50.0, kind=DamageKind.DESTROY, rng=engine.rng)


def _first_row_front(units: List[Unit]) -> List[Unit]:
    rows = {}
    for unit in units:
        if unit.alive:
            rows.setdefault(unit.y, []).append(unit)
    return [min(row, key=lambda u: (u.x, u.uid)) for row in rows.values()]


@register_race(6197)
class ShenyunNoya6197Handler(SkillHandler):
    """神运神光诺雅：龙息拂晓与免疫/连携储备。"""

    CNAME = "神运神光诺雅"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫初级负面", "反弹伤害归零",
                           "免疫气势降低", "非直接伤害归零"})
        unit.skill_budgets["p20_6197_immune"] = 0
        unit.skill_budgets["p20_6197_combo"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_big_round_start(self, engine, unit: Unit) -> None:
        if int(getattr(engine, "current_big_round", 0) or 0) > 2:
            return
        _add_status(unit, "免疫", turns=1, timing="hits",
                    source=unit, polarity="buff")
        own_alive = len([u for u in _allies(engine, unit) if u.alive])
        enemy_alive = len([u for u in _enemies(engine, unit) if u.alive])
        if own_alive <= enemy_alive:
            _add_status(unit, "连携储备", turns=None, timing="big_round",
                        source=unit, polarity="buff")
            unit.skill_budgets["p20_6197_combo"] = 1

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        unit.vigour = unit.vigour_max
        targets = [u for u in _enemies(engine, unit) if u.alive]
        if targets:
            target = engine.rng.choice(targets)
            strike(unit, target, 50.0, kind=DamageKind.DESTROY, rng=engine.rng)
        if unit.skill_budgets.get("p20_6197_combo"):
            unit.skill_budgets["p20_6197_combo"] = 0
            unit.combo_ready.append("p20_6197")

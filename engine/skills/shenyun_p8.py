"""神运 P3 第 628 批：5261/5297/5317/5431/5443/5461/5466/5555。"""

from __future__ import annotations

from typing import List

from ..models import EffectTier, Unit, normalize_attr
from .registry import SkillHandler, register_race
from .shenyun_p2 import _grant_revive
from .shenyun_p5 import _add_status, _allies, _death_revive, _enemies, _first_per_row, _shield
from .shenyun_p6 import _max_atk


def _behind(engine, unit: Unit) -> List[Unit]:
    return [a for a in _allies(engine, unit) if a.x == unit.x and a.y > unit.y]


@register_race(5261)
class ShenyunCapricorn5261Handler(SkillHandler):
    CNAME = "摩羯座·卡帕莉娅"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.dmg_red = max(unit.dmg_red, 0.50)
        if getattr(engine, "is_hunt", True):
            unit.flags.add("狩猎专精")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        _add_status(unit, "连击", turns=1, timing="casts", source=unit, polarity="buff")
        behind = _behind(engine, unit)
        if behind:
            target = behind[0]
            target.vigour = min(target.vigour_max, target.vigour + 100)
            if "狩猎专精" in unit.flags:
                _add_status(target, "连携", turns=1, timing="casts", source=unit, polarity="buff")

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        _add_status(attacker, "额外伤害·Ⅰ", value=0.25 * _max_atk(unit),
                    turns=1, timing="hits", source=unit, polarity="high_neg")
        if "狩猎专精" in unit.flags:
            _shield(unit, unit, 0.90)


@register_race(5297)
class ShenyunYinzhi5297Handler(SkillHandler):
    CNAME = "乐律之神·音织"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.dmg_red = max(unit.dmg_red, 0.45)
        _add_status(unit, "嘲讽", turns=99, timing="big_round", source=unit, polarity="buff")
        if len([a for a in _allies(engine, unit)
                if normalize_attr(a.attr) in ("神盾", "神平衡")]) >= 4:
            unit.flags.add("乐音律境")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        _add_status(unit, "免疫", turns=3, timing="hits", source=unit, polarity="buff")
        _add_status(unit, "共鸣乐章", turns=1, timing="hits", source=unit, polarity="buff")
        if sum(1 for a in _allies(engine, unit) if a.has_status("嘲讽")) >= 2:
            unit.flags.add("共鸣乐章·毁灭")

    def on_ally_being_hit(self, engine, unit: Unit, attacker: Unit, target: Unit,
                          hit_res, is_super: bool) -> None:
        if not target.has_status("嘲讽"):
            return
        if not unit.skill_budgets.get("shenyun_5297_round"):
            unit.skill_budgets["shenyun_5297_round"] = 1
            engine.add_soul(unit.team_id, 3, f"{unit.name}乐音律境")
            unit.matk *= 1.10
            unit.atk *= 1.10
        alive = len(_allies(engine, unit))
        damage = min(1.50 * _max_atk(unit), alive * 0.25 * _max_atk(unit))
        _add_status(attacker, "共鸣乐章", value=damage, turns=1, timing="hits",
                    source=unit, polarity="high_neg")


@register_race(5317)
class ShenyunYixiduo5317Handler(SkillHandler):
    CNAME = "玄黑之子·伊西多"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫初级负面")
        unit.flags.add("反弹伤害归零")
        for ally in _allies(engine, unit):
            if ally.is_contract:
                ally.dmg_amp += 0.10
                ally.dmg_red = max(ally.dmg_red, 0.10)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        count = int(unit.skill_budgets.get("shenyun_5317_super", 0)) + 1
        unit.skill_budgets["shenyun_5317_super"] = count
        if count == 1:
            unit.vigour = min(unit.vigour_max, unit.vigour + 100)
            _add_status(unit, "连击", turns=1, timing="casts", source=unit, polarity="buff")
            enemies = _enemies(engine, unit)
            if enemies:
                enemies[0].statuses = [s for s in enemies[0].statuses
                                       if s.name not in ("隐身", "隐匿")]
        elif count == 2:
            for ally in _allies(engine, unit):
                if ally.is_contract:
                    _add_status(ally, "连携", turns=1, timing="casts",
                                source=unit, polarity="buff")
                    break

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if attacker.role != "attack" and not unit.skill_budgets.get("shenyun_5317_immune"):
            unit.skill_budgets["shenyun_5317_immune"] = 1
            _add_status(unit, "免疫", turns=2, timing="hits", source=unit, polarity="buff")


@register_race(5431)
class ShenyunPinocchio5431Handler(SkillHandler):
    CNAME = "虚言偶影·匹诺曹"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫气势降低")
        unit.flags.add("非直接伤害归零")
        if getattr(engine, "is_arena", True):
            unit.flags.add("竞技专精")

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if "竞技专精" not in unit.flags:
            return
        count = int(unit.skill_budgets.get("shenyun_5431_nose", 0))
        if count >= 3:
            return
        for ally in _first_per_row(engine, unit.team_id):
            _add_status(ally, "谎言鼻尖", turns=1, timing="big_round",
                        source=unit, polarity="buff")
            ally.dmg_amp += 0.45
            ally.dmg_red = max(ally.dmg_red, 0.45)
        unit.skill_budgets["shenyun_5431_nose"] = count + 1

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        _add_status(unit, "连击", turns=1, timing="casts", source=unit, polarity="buff")
        _add_status(unit, "免疫", turns=1, timing="hits", source=unit, polarity="buff")

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if "竞技专精" in unit.flags:
            engine.add_soul(1 - unit.team_id, -2, f"{unit.name}免疫反击")


@register_race(5443)
class ShenyunLongyan5443Handler(SkillHandler):
    CNAME = "烬狮王者·龙炎"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫气势降低")
        unit.flags.add("非直接伤害归零")
        unit.hp_max *= 2.0
        unit.base_hp_max *= 2.0
        unit.hp *= 2.0
        if len([a for a in _allies(engine, unit)
                if normalize_attr(a.attr) in ("神火", "神无极")]) >= 4:
            unit.flags.add("神焰倾覆")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        _add_status(unit, "连击", turns=1, timing="casts", source=unit, polarity="buff")
        if results and results[0].target is not None:
            _add_status(results[0].target, "强力枷锁", turns=1, timing="big_round",
                        source=unit, polarity="high_neg")
        if "神焰倾覆" in unit.flags:
            count = int(unit.skill_budgets.get("shenyun_5443_trigger", 0))
            if count < 4:
                fire = [a for a in _allies(engine, unit)
                        if normalize_attr(a.attr) == "神火"]
                gain = 75 if len(fire) <= 2 else 50
                for ally in fire:
                    ally.vigour = min(ally.vigour_max, ally.vigour + gain)
                unit.skill_budgets["shenyun_5443_trigger"] = count + 1


@register_race(5461)
class ShenyunXiaYin5461Handler(SkillHandler):
    CNAME = "曦日希望·夏因"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.dmg_red = max(unit.dmg_red, 0.30)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        contracts = [a for a in engine.sides[unit.team_id].units if a.is_contract]
        dead = [a for a in contracts if not a.alive]
        if dead:
            _grant_revive(engine, unit, dead[0], name="复生·Ⅱ", pct=0.66, effect_tier=2)
            _add_status(dead[0], "连携", turns=1, timing="casts", source=unit, polarity="buff")
        elif contracts:
            _add_status(contracts[0], "连携", turns=1, timing="casts",
                        source=unit, polarity="buff")
            _death_revive(unit, 1.0, 3)

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if not is_super:
            unit.dmg_red = max(unit.dmg_red, 0.60)


@register_race(5466)
class ShenyunWangzhe5466Handler(SkillHandler):
    CNAME = "无罪冠冕·王者"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫无法行动")
        unit.flags.add("免疫气势降低")
        unit.flags.add("非直接伤害归零")
        unit.flags.add("凡骨仪式")

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if "凡骨仪式" not in unit.flags:
            return
        for ally in _ally_firsts(engine, unit):
            _add_status(ally, "凡骨化灵", turns=1, timing="big_round",
                        source=unit, polarity="buff")
            _shield(unit, ally, 0.90)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        for ally in _ally_firsts(engine, unit):
            _grant_revive(engine, unit, ally, name="复生·Ⅳ", pct=1.33, effect_tier=4)


@register_race(5555)
class ShenyunChaoneng5555Handler(SkillHandler):
    CNAME = "超凡傲宇·超能"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("逆克制不减伤")
        unit.flags.add("梦想无限·超能")
        if any("暗黑" in a.name for a in _allies(engine, unit)):
            for ally in _allies(engine, unit):
                if ally.uid != unit.uid and "梦" in ally.name:
                    _add_status(ally, "梦想传递", turns=99, timing="big_round",
                                source=unit, polarity="buff")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        _add_status(unit, "连击", turns=1, timing="casts", source=unit, polarity="buff")

    def on_after_hit(self, engine, unit: Unit, target: Unit, hit_res, is_super: bool) -> None:
        if not target.alive and not unit.skill_budgets.get("shenyun_5555_kill"):
            unit.skill_budgets["shenyun_5555_kill"] = 1
            _add_status(unit, "连携", turns=1, timing="casts", source=unit, polarity="buff")


def _ally_firsts(engine, unit: Unit) -> List[Unit]:
    return _first_per_row(engine, unit.team_id)


__all__ = [
    "ShenyunCapricorn5261Handler",
    "ShenyunYinzhi5297Handler",
    "ShenyunYixiduo5317Handler",
    "ShenyunPinocchio5431Handler",
    "ShenyunLongyan5443Handler",
    "ShenyunXiaYin5461Handler",
    "ShenyunWangzhe5466Handler",
    "ShenyunChaoneng5555Handler",
]

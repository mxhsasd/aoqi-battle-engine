"""神运 P3 第 633 批：5234/5549/5919/5933/5972/5987/6024/6217。"""

from __future__ import annotations

from typing import List

from ..models import EffectTier, Unit, check_attr_relation, normalize_attr
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p5 import _add_status, _allies, _death_revive, _enemies, _shield


def _dodge_stack(unit: Unit, count: int) -> None:
    unit.dodge_rate = max(unit.dodge_rate, 0.60)
    _add_status(unit, "沉着闪避", value=float(count), turns=99,
                timing="hits", source=unit, polarity="buff")


@register_race(5234)
class ShenyunCinderella5234Handler(SkillHandler):
    """梦幻星宴·灰姑娘。"""

    CNAME = "梦幻星宴·灰姑娘"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        _add_status(unit, "免伤", turns=1, timing="hits", source=unit, polarity="buff")
        unit.flags.add("免疫初级负面")
        unit.flags.add("反弹伤害归零")
        if not getattr(engine, "is_arena", True):
            return
        unit.flags.add("竞技专精")
        for enemy in _enemies(engine, unit):
            if enemy.y == unit.y:
                _add_status(enemy, "崩甲", value=4, turns=99,
                            timing="big_round", source=unit, polarity="other")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=100.0)

    def select_targets(self, engine, unit, is_super, spec, enemy_side):
        if is_super and unit.has_status("竞技专精"):
            armored = [e for e in enemy_side.alive_units() if e.has_status("崩甲")]
            if armored:
                return armored
        return super().select_targets(engine, unit, is_super, spec, enemy_side)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        for target in targets:
            _add_status(target, "崩甲", value=2, turns=99,
                        timing="big_round", source=unit, polarity="other")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super:
            _add_status(unit, "连击", turns=1, timing="casts", source=unit, polarity="buff")

    def on_after_hit(self, engine, unit: Unit, target: Unit, hit_res, is_super: bool) -> None:
        if target.has_status("崩甲"):
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}崩甲降魂")


@register_race(5549)
class ShenyunWangmeng5549Handler(SkillHandler):
    """辉映溯梦·王者。"""

    CNAME = "辉映溯梦·王者"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫无法行动")
        unit.flags.add("非直接伤害归零")
        _death_revive(unit, 1.0, 3)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        enemies = _enemies(engine, unit)
        for target in sorted(enemies, key=lambda e: (-e.x, -e.y, e.uid))[:2]:
            _add_status(target, "额外伤害·Ⅲ", value=0.75 * unit.atk,
                        turns=1, timing="hits", source=unit, polarity="high_neg")
        count = int(unit.skill_budgets.get("shenyun_5549_combo", 0))
        dreams = [a for a in _allies(engine, unit) if "梦之队" in (a.name or "")]
        if dreams and count < 3:
            ally = dreams[0]
            _add_status(ally, "连携", turns=1, timing="casts", source=unit, polarity="buff")
            unit.skill_budgets["shenyun_5549_combo"] = count + 1


@register_race(5919)
class ShenyunXiur5919Handler(SkillHandler):
    """魇影狼皇·修尔。"""

    CNAME = "魇影狼皇·修尔"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫初级负面")
        unit.flags.add("反弹伤害归零")
        _dodge_stack(unit, 4)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if getattr(hit_res, "dodged", False):
            count = int(unit.skill_budgets.get("shenyun_5919_hero", 0))
            if count < 4:
                allies = [a for a in _allies(engine, unit) if "神攻" in (a.role or "")]
                if allies:
                    ally = max(allies, key=lambda a: (a.x, a.y, a.uid))
                    ally.vigour = min(ally.vigour_max, ally.vigour + 75)
                    _dodge_stack(ally, 1)
                unit.skill_budgets["shenyun_5919_hero"] = count + 1
            return
        if not check_attr_relation(attacker.attr, unit.attr)[0]:
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}非克制降魂")


@register_race(5933)
class ShenyunXiur5933Handler(ShenyunXiur5919Handler):
    """冥灭魔神·修尔。"""

    CNAME = "冥灭魔神·修尔"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫初级负面")
        unit.flags.add("反弹伤害归零")
        _dodge_stack(unit, 2)
        for enemy in _enemies(engine, unit):
            if enemy.y == unit.y and enemy.vigour < enemy.vigour_max:
                enemy.vigour = max(0, enemy.vigour - 35)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if not is_super:
            return
        for enemy in _enemies(engine, unit):
            if enemy.y == (targets[0].y if targets else unit.y) and enemy.vigour < enemy.vigour_max:
                _add_status(enemy, "疗愈衰减·Ⅳ", value=1.33 * unit.hp_max,
                            turns=1, timing="heals", source=unit, polarity="high_neg")

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if not int(unit.skill_budgets.get("shenyun_5933_first", 0)):
            unit.skill_budgets["shenyun_5933_first"] = 1
            if not is_super:
                _dodge_stack(unit, 3)
        super().on_being_hit(engine, unit, attacker, hit_res, is_super)


@register_race(5972)
class ShenyunAres5972Handler(SkillHandler):
    """苍鹰掠空·阿瑞斯。"""

    CNAME = "苍鹰掠空·阿瑞斯"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫无法行动")
        unit.flags.add("免疫气势降低")
        unit.flags.add("非直接伤害归零")
        _death_revive(unit, 1.0, 3)
        _death_revive(unit, 1.0, 3)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        eligible = [
            a for a in _allies(engine, unit)
            if normalize_attr(a.attr) in ("神草", "神水", "神火", "神无极")
        ]
        for ally in eligible[:2]:
            _add_status(ally, "连携储备", turns=1, timing="casts",
                        source=unit, polarity="buff")
        if int(unit.skill_budgets.get("_cast_vigour_used", 0)) >= 200 and results:
            target = getattr(results[0], "target", None)
            if target is not None:
                if not _add_status(target, "强力枷锁", turns=1, timing="big_round",
                                   source=unit, polarity="high_neg"):
                    engine.add_soul(1 - unit.team_id, -2, f"{unit.name}枷锁免疫补偿")

    def on_ally_being_hit(self, engine, unit: Unit, ally: Unit, attacker: Unit,
                          hit_res, is_super: bool) -> None:
        count = int(unit.skill_budgets.get("shenyun_5972_hero", 0))
        if count >= 5:
            return
        for target in _allies(engine, unit):
            if normalize_attr(target.attr) in ("神草", "神水", "神火", "神无极"):
                target.vigour = min(target.vigour_max, target.vigour + 40)
        unit.skill_budgets["shenyun_5972_hero"] = count + 1


@register_race(5987)
class ShenyunLongyan5987Handler(SkillHandler):
    """焰屠龙皇·龙炎。"""

    CNAME = "焰屠龙皇·龙炎"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫气势降低")
        unit.flags.add("非直接伤害归零")
        _shield(unit, unit, 1.80)
        _add_status(unit, "炎狱状态", turns=2, timing="hits",
                    source=unit, polarity="buff")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=100.0, segments=2 if is_super else 1)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        for result in results[:2]:
            target = getattr(result, "target", None)
            if target is not None:
                _add_status(target, "毁灭伤害·Ⅲ", value=0.75 * unit.atk,
                            turns=1, timing="hits", source=unit, polarity="high_neg")
        if results:
            target = getattr(results[0], "target", None)
            if target is not None:
                row = [e for e in _enemies(engine, unit) if e.y == target.y]
                if row:
                    victim = min(row, key=lambda e: (e.x, e.uid))
                    if not _add_status(victim, "强力枷锁", turns=1, timing="big_round",
                                       source=unit, polarity="high_neg"):
                        engine.add_soul(1 - unit.team_id, -2, f"{unit.name}枷锁免疫补偿")

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if unit.has_status("炎狱状态"):
            _add_status(attacker, "毁灭伤害·Ⅲ", value=0.75 * unit.atk,
                        turns=1, timing="hits", source=unit, polarity="high_neg")


@register_race(6024)
class ShenyunWhiteTiger6024Handler(SkillHandler):
    """寒冽冰锋·白虎。"""

    CNAME = "寒冽冰锋·白虎"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        _dodge_stack(unit, 3)
        unit.flags.add("免疫初级负面")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        _add_status(unit, "连击", turns=1, timing="casts", source=unit, polarity="buff")
        count = int(unit.skill_budgets.get("shenyun_6024_stack", 0))
        if count < 3:
            _dodge_stack(unit, 1)
            unit.skill_budgets["shenyun_6024_stack"] = count + 1

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if not getattr(hit_res, "dodged", False):
            return
        count = int(unit.skill_budgets.get("shenyun_6024_growth", 0))
        if count < 3:
            unit.atk *= 1.20
            unit.patk *= 1.20
            unit.crit_rate = min(1.0, unit.crit_rate + 0.30)
            unit.pierce_rate = min(2.0, unit.pierce_rate + 0.30)
            unit.skill_budgets["shenyun_6024_growth"] = count + 1


@register_race(6217)
class ShenyunRui6217Handler(SkillHandler):
    """神狱禁灭·路因加德。"""

    CNAME = "神狱禁灭·路因加德"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        for flag in ("免疫无法行动", "免疫气势降低", "非直接伤害归零"):
            unit.flags.add(flag)
        unit.dmg_red = min(0.90, unit.dmg_red + 0.60)
        _add_status(unit, "集中·全体", turns=1, timing="hits",
                    source=unit, polarity="buff")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if big_round <= 3:
            _death_revive(unit, 1.0, 3)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super:
            _add_status(unit, "终湮反噬", turns=2, timing="hits",
                        source=unit, polarity="buff")

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if not unit.has_status("终湮反噬"):
            return
        engine.add_soul(1 - unit.team_id, -2, f"{unit.name}终湮反噬降魂")
        if unit.alive:
            _add_status(attacker, "毁灭伤害·Ⅳ", value=unit.atk,
                        turns=1, timing="hits", source=unit, polarity="high_neg")


__all__ = [
    "ShenyunCinderella5234Handler",
    "ShenyunWangmeng5549Handler",
    "ShenyunXiur5919Handler",
    "ShenyunXiur5933Handler",
    "ShenyunAres5972Handler",
    "ShenyunLongyan5987Handler",
    "ShenyunWhiteTiger6024Handler",
    "ShenyunRui6217Handler",
]

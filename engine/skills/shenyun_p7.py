"""神运 P3 第 627 批：5389/5395/5516/5524/5794/5873/6222/6260。"""

from __future__ import annotations

from typing import List

from ..models import EffectTier, Unit, check_attr_relation, normalize_attr
from .registry import SkillHandler, register_race
from .shenyun_p2 import _grant_revive
from .shenyun_p5 import _add_status, _allies, _death_revive, _enemies, _first_per_row, _shield
from .shenyun_p6 import _max_atk


def _is_element_team(engine, unit: Unit, attrs=("神草", "神无极"), need=3) -> bool:
    vals = [normalize_attr(a.attr) for a in _allies(engine, unit)]
    return sum(1 for value in vals if value in attrs) >= need


@register_race(5389)
class ShenyunSnowQueen5389Handler(SkillHandler):
    CNAME = "魔镜媚影·白雪皇后"

    def select_targets(self, engine, unit: Unit, is_super: bool, spec, enemy_side):
        targets = super().select_targets(engine, unit, is_super, spec, enemy_side)
        if not targets:
            return targets
        countered = [u for u in enemy_side.alive_units() if check_attr_relation(unit.attr, u.attr)[0]]
        return countered[:1] or targets[:1]

    def on_battle_enter(self, engine, unit: Unit) -> None:
        if getattr(engine, "is_arena", True):
            unit.flags.add("竞技专精")
            for enemy in _enemies(engine, unit):
                if normalize_attr(enemy.attr) == "神灵":
                    _add_status(enemy, "怨毒苹果", turns=1, timing="big_round",
                                source=unit, polarity="high_neg")
                    break

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        count = int(unit.skill_budgets.get("shenyun_5389_buff", 0))
        if count < 3:
            _add_status(unit, "连击", turns=1, timing="casts", source=unit, polarity="buff")
            _add_status(unit, "免疫", turns=1, timing="hits", source=unit, polarity="buff")
            unit.skill_budgets["shenyun_5389_buff"] = count + 1
        if results and results[0].target is not None:
            target = results[0].target
            if check_attr_relation(unit.attr, target.attr)[0]:
                engine.add_soul(1 - unit.team_id, -1, f"{unit.name}克制降魂")

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if attacker.has_status("怨毒苹果"):
            count = int(unit.skill_budgets.get("shenyun_5389_apple", 0))
            if count < 2:
                engine.add_soul(1 - unit.team_id, -4, f"{unit.name}怨毒苹果")
                unit.skill_budgets["shenyun_5389_apple"] = count + 1


@register_race(5395)
class ShenyunMixixi5395Handler(SkillHandler):
    CNAME = "光年信使·蜜西西"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫气势降低")
        unit.flags.add("非直接伤害归零")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not unit.skill_budgets.get("shenyun_5395_first"):
            unit.skill_budgets["shenyun_5395_first"] = 1
            unit.vigour = min(unit.vigour_max, unit.vigour + 100)
            _add_status(unit, "连击", turns=1, timing="casts", source=unit, polarity="buff")
            dead = [a for a in engine.sides[unit.team_id].units if not a.alive and a.summoned_entered]
            if dead:
                _grant_revive(engine, unit, dead[0], name="复生·Ⅳ", pct=1.0, effect_tier=4)
            else:
                alive = _allies(engine, unit)
                if alive:
                    target = min(alive, key=lambda u: u.hp_max)
                    _death_revive(target, 0.66, 2)
        if _is_element_team(engine, unit, ("神火", "神水", "神草", "神无极"), 4):
            counts = {}
            for ally in _allies(engine, unit):
                attr = normalize_attr(ally.attr)
                counts[attr] = counts.get(attr, 0) + 1
            if counts:
                attr = max(counts, key=counts.get)
                candidates = sorted(
                    [a for a in _allies(engine, unit) if normalize_attr(a.attr) == attr],
                    key=lambda u: u.hp_max, reverse=True,
                )[:2]
                for ally in candidates:
                    _add_status(ally, "信使绝令", turns=99, timing="big_round",
                                source=unit, polarity="buff")


@register_race(5516)
class ShenyunNuwa5516Handler(SkillHandler):
    CNAME = "仙荒地皇·女娲"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("逆克制不减伤")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        _add_status(unit, "二段连击", turns=1, timing="casts", source=unit, polarity="buff")
        if _is_element_team(engine, unit):
            engine.add_soul(1 - unit.team_id, -3, f"{unit.name}引生慈境降魂")
            for enemy in _enemies(engine, unit):
                if enemy.has_status("隐身") or enemy.has_status("隐匿"):
                    enemy.statuses = [s for s in enemy.statuses if s.name not in ("隐身", "隐匿")]
                    break
            count = int(unit.skill_budgets.get("shenyun_5516_combo", 0))
            if count >= 1 and count < 3:
                _death_revive(unit, 1.0, 3)
            unit.skill_budgets["shenyun_5516_combo"] = count + 1

    def on_after_hit(self, engine, unit: Unit, target: Unit, hit_res, is_super: bool) -> None:
        if not target.alive:
            count = int(unit.skill_budgets.get("shenyun_5516_kill", 0))
            if count < 3:
                unit.vigour = unit.vigour_max
                engine.add_soul(unit.team_id, 2, f"{unit.name}击杀回魂")
                unit.skill_budgets["shenyun_5516_kill"] = count + 1


@register_race(5524)
class ShenyunJiujiu5524Handler(SkillHandler):
    CNAME = "阵法相生·九九"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        _add_status(unit, "免伤", turns=99, timing="hits", source=unit, polarity="buff")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        _add_status(unit, "二段连击", turns=1, timing="casts", source=unit, polarity="buff")
        _add_status(unit, "免伤", turns=1, timing="hits", source=unit, polarity="buff")
        if _is_element_team(engine, unit):
            _add_status(unit, "连击", turns=1, timing="casts", source=unit, polarity="buff")
        if results and results[0].target is not None:
            target = results[0].target
            if check_attr_relation(unit.attr, target.attr)[0]:
                engine.add_soul(1 - unit.team_id, -1, f"{unit.name}克制降魂")


@register_race(5794)
class ShenyunAishi5794Handler(SkillHandler):
    CNAME = "冥羽终灭·艾希"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("艾希斩杀")

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if targets:
            _add_status(targets[0], "疗愈衰减·Ⅳ", value=1.33 * unit.hp_max,
                        tier=EffectTier.LINGCHU, polarity="lingchu_neg",
                        turns=1, timing="hits", source=unit)
            if normalize_attr(targets[0].attr) in ("神盾", "神平衡"):
                unit.dmg_amp += 0.30
                unit.crit_rate = max(unit.crit_rate, 0.30)
                unit.break_rate = max(getattr(unit, "break_rate", 0.0), 0.60)

    def on_after_hit(self, engine, unit: Unit, target: Unit, hit_res, is_super: bool) -> None:
        if target.alive:
            return
        count = int(unit.skill_budgets.get("shenyun_5794_kill", 0)) + 1
        unit.skill_budgets["shenyun_5794_kill"] = count
        if count == 1:
            if hasattr(engine, "grant_combo"):
                engine.grant_combo(unit, "shenyun_5794_first", generation="lingchu",
                                   mode="conditional")
        elif count == 2 and not unit.skill_budgets.get("shenyun_5794_reserve"):
            unit.skill_budgets["shenyun_5794_reserve"] = 1
            for ally in _allies(engine, unit):
                if ally.role == "attack" and ally.uid != unit.uid:
                    _add_status(ally, "连携储备", turns=1, timing="casts",
                                source=unit, polarity="buff")
                    break


@register_race(5873)
class ShenyunLibra5873Handler(SkillHandler):
    CNAME = "天秤座·丽布娜"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        if getattr(engine, "is_hunt", True):
            unit.flags.add("狩猎专精")
            _add_status(unit, "天秤平衡", turns=99, timing="big_round",
                        source=unit, polarity="buff")

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if unit.hp >= unit.hp_max:
            unit.dmg_amp += 0.60
        else:
            unit.dmg_red = max(unit.dmg_red, 0.60)
        if "狩猎专精" in unit.flags:
            count = int(unit.skill_budgets.get("shenyun_5873_revive", 0))
            if count < 3:
                _death_revive(unit, 1.0, 3)
                neighbours = [a for a in _allies(engine, unit) if a.uid != unit.uid]
                if neighbours:
                    _death_revive(neighbours[0], 1.0, 3)
                unit.skill_budgets["shenyun_5873_revive"] = count + 1

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not unit.has_status("天秤平衡"):
            return
        own = engine.souls.get(unit.team_id)
        enemy = engine.souls.get(1 - unit.team_id)
        if own is not None and enemy is not None and own.points <= enemy.points:
            engine.add_soul(1 - unit.team_id, -4, f"{unit.name}天秤平衡")


@register_race(6222)
class ShenyunGuangyao6222Handler(SkillHandler):
    CNAME = "御金耀世·光耀圣龙"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("非直接伤害归零")
        unit.hp_max *= 2.0
        unit.base_hp_max *= 2.0
        unit.hp *= 2.0
        unit.skill_budgets["shenyun_6222_power"] = 0

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if big_round > 3:
            return
        full_shields = [a for a in _allies(engine, unit)
                        if normalize_attr(a.attr) == "神盾" and a.hp >= a.hp_max]
        stacks = min(3, len(full_shields) // 2)
        if stacks:
            unit.matk *= (1.0 + 0.20 * stacks)
            unit.atk *= (1.0 + 0.20 * stacks)
            unit.skill_budgets["shenyun_6222_power"] = 1

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        count = int(unit.skill_budgets.get("shenyun_6222_cast", 0))
        if count < 3:
            _add_status(unit, "光耀之力", value=3, turns=99, timing="big_round",
                        source=unit, polarity="buff")
            unit.skill_budgets["shenyun_6222_cast"] = count + 1
        unit.vigour = unit.vigour_max

    def on_ally_being_hit(self, engine, unit: Unit, attacker: Unit, target: Unit,
                          hit_res, is_super: bool) -> None:
        if normalize_attr(target.attr) != "神盾" or target.hp >= target.hp_max:
            return
        if not unit.has_status("光耀之力"):
            return
        for status in list(unit.statuses):
            if status.name == "光耀之力":
                if status.stacks > 1:
                    status.stacks -= 1
                else:
                    unit.statuses.remove(status)
                break
        _grant_revive(engine, unit, target, name="复生·Ⅰ", pct=0.33, effect_tier=1)
        _add_status(unit, "毁灭爆裂", turns=1, timing="casts",
                    source=unit, polarity="buff")


@register_race(6260)
class ShenyunEmperor6260Handler(SkillHandler):
    CNAME = "寒星骁骥·帝释天"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("圣王力量")
        unit.flags.add("不灭隐身")
        _death_revive(unit, 1.33, 4)
        unit.anti_crit_rate = max(unit.anti_crit_rate, 0.70)
        unit.block_rate = max(unit.block_rate, 0.70)
        unit.dmg_red = max(unit.dmg_red, 0.60)
        if _is_element_team(engine, unit, ("神水", "神无极"), 3):
            unit.flags.add("彗矢天狩")

    def on_ally_after_cast(self, engine, unit: Unit, actor: Unit, is_super: bool, results) -> None:
        if "彗矢天狩" not in unit.flags:
            return
        count = int(unit.skill_budgets.get("shenyun_6260_trigger", 0))
        if count >= 4:
            return
        for ally in _allies(engine, unit):
            if normalize_attr(ally.attr) in ("神水", "神无极"):
                ally.vigour = min(ally.vigour_max, ally.vigour + 50)
        unit.skill_budgets["shenyun_6260_trigger"] = count + 1


__all__ = [
    "ShenyunSnowQueen5389Handler",
    "ShenyunMixixi5395Handler",
    "ShenyunNuwa5516Handler",
    "ShenyunJiujiu5524Handler",
    "ShenyunAishi5794Handler",
    "ShenyunLibra5873Handler",
    "ShenyunGuangyao6222Handler",
    "ShenyunEmperor6260Handler",
]

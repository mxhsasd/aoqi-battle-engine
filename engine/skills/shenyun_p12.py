"""神运 P3 第 632 批：5313/5385/5502/5512/5541/5839/5871/6366。"""

from __future__ import annotations

from typing import List

from ..models import EffectTier, Unit, check_attr_relation, normalize_attr
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p5 import _add_status, _allies, _death_revive, _enemies, _first_per_row, _shield


def _prefer_countered(handler, engine, unit, is_super, spec, enemy_side):
    targets = super(handler.__class__, handler).select_targets(
        engine, unit, is_super, spec, enemy_side
    )
    if not targets:
        return targets
    countered = [
        u for u in enemy_side.alive_units()
        if check_attr_relation(unit.attr, u.attr)[0]
    ]
    return countered[:1] or targets[:1]


@register_race(5313)
class ShenyunYisa5313Handler(SkillHandler):
    """造物纪元·以撒。"""

    CNAME = "造物纪元·以撒"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        _add_status(unit, "免疫", turns=1, timing="hits", source=unit, polarity="buff")
        unit.flags.add("造物晋升")
        unit.skill_budgets["shenyun_5313_clone_buffs"] = 3

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        left = int(unit.skill_budgets.get("shenyun_5313_clone_buffs", 0))
        if not is_super or left <= 0:
            return
        for _ in range(min(3, left)):
            if unit.hp < unit.hp_max * 0.5 and not unit.death_revives:
                _death_revive(unit, 1.0, 3)
            elif not unit.has_status("免疫"):
                _add_status(unit, "免疫", turns=1, timing="hits", source=unit, polarity="buff")
            elif unit.vigour < unit.vigour_max:
                unit.vigour = min(unit.vigour_max, unit.vigour + 100)
            else:
                unit.dmg_amp = min(3.0, unit.dmg_amp + 0.20)
                unit.dmg_red = min(0.90, unit.dmg_red + 0.20)
        unit.skill_budgets["shenyun_5313_clone_buffs"] = 0


@register_race(5385)
class ShenyunGretel5385Handler(SkillHandler):
    """糖果屋·格莱特。"""

    CNAME = "糖果屋·格莱特"

    def select_targets(self, engine, unit, is_super, spec, enemy_side):
        return _prefer_countered(self, engine, unit, is_super, spec, enemy_side)

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫气势降低")
        unit.flags.add("非直接伤害归零")
        if getattr(engine, "is_arena", True):
            unit.flags.add("竞技专精")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=100.0)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if not is_super or not unit.has_status("竞技专精"):
            return
        for ally in _first_per_row(engine, unit.team_id):
            if normalize_attr(ally.attr) == "神火":
                _add_status(ally, "超级姜饼", turns=1, timing="big_round",
                            source=unit, polarity="buff")
                _death_revive(ally, 1.0, 3)
                ally.vigour = min(ally.vigour_max, ally.vigour + 100)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super:
            _add_status(unit, "连击", turns=1, timing="casts", source=unit, polarity="buff")
            _shield(unit, unit, 0.90)

    def on_after_hit(self, engine, unit: Unit, target: Unit, hit_res, is_super: bool) -> None:
        if check_attr_relation(unit.attr, target.attr)[0]:
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}克制降魂")
            if unit.has_status("竞技专精"):
                engine.add_soul(1 - unit.team_id, -1, f"{unit.name}竞技吸魂")


@register_race(5502)
class ShenyunThumb5502Handler(SkillHandler):
    """花间精灵·拇指姑娘。"""

    CNAME = "花间精灵·拇指姑娘"

    def select_targets(self, engine, unit, is_super, spec, enemy_side):
        return _prefer_countered(self, engine, unit, is_super, spec, enemy_side)

    def on_battle_enter(self, engine, unit: Unit) -> None:
        if not getattr(engine, "is_arena", True):
            return
        unit.flags.add("竞技专精")
        _add_status(unit, "花海觅爱", turns=99, timing="big_round",
                    source=unit, polarity="buff")
        males = [a for a in _allies(engine, unit) if getattr(a, "gender", None) == "男"]
        if males:
            prince = max(males, key=lambda a: (a.fight_power, a.uid))
            _add_status(prince, "花海王子", turns=99, timing="big_round",
                        source=unit, polarity="buff")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super:
            engine.add_soul(1 - unit.team_id, -4, f"{unit.name}春日序曲降魂")

    def on_after_hit(self, engine, unit: Unit, target: Unit, hit_res, is_super: bool) -> None:
        if check_attr_relation(unit.attr, target.attr)[0]:
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}克制降魂")

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if not unit.has_status("花海觅爱"):
            return
        if int(unit.skill_budgets.get("shenyun_5502_bloom", 0)):
            return
        unit.skill_budgets["shenyun_5502_bloom"] = 1
        engine.add_soul(1 - unit.team_id, -2, f"{unit.name}花海觅爱吸魂")
        _add_status(unit, "连击", turns=1, timing="casts", source=unit, polarity="buff")
        unit.vigour = min(unit.vigour_max, unit.vigour + 100)


@register_race(5512)
class ShenyunKaya5512Handler(SkillHandler):
    """森籁圣灵·卡雅。"""

    CNAME = "森籁圣灵·卡雅"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫气势降低")
        unit.flags.add("非直接伤害归零")
        if sum(
            1 for a in _allies(engine, unit)
            if normalize_attr(a.attr) in ("神草", "神无极")
        ) >= 3:
            for ally in sorted(_allies(engine, unit), key=lambda a: (-a.power, a.uid))[:2]:
                _add_status(ally, "圣灵之种", turns=1, timing="hits",
                            source=unit, polarity="buff")
                ally.no_damage = max(ally.no_damage, 1)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super:
            _add_status(unit, "连击", turns=1, timing="casts", source=unit, polarity="buff")
            engine.add_soul(1 - unit.team_id, -2, f"{unit.name}麓野芳境吸魂")
        if not int(unit.skill_budgets.get("shenyun_5512_first", 0)):
            unit.skill_budgets["shenyun_5512_first"] = 1
            unit.vigour = unit.vigour_max
            _add_status(unit, "连携", turns=1, timing="casts", source=unit, polarity="buff")

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        count = int(unit.skill_budgets.get("shenyun_5512_soul", 0))
        if count < 3:
            engine.add_soul(1 - unit.team_id, -2, f"{unit.name}受伤降魂")
            unit.skill_budgets["shenyun_5512_soul"] = count + 1


@register_race(5541)
class ShenyunDora5541Handler(SkillHandler):
    """卓识极睿·哆啦。"""

    CNAME = "卓识极睿·哆啦"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        for flag in ("免疫控制技", "免疫无法行动", "免疫气势降低", "非直接伤害归零"):
            unit.flags.add(flag)
        _add_status(unit, "梦想无限·哆啦", turns=99, timing="big_round",
                    source=unit, polarity="buff")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        unit.dmg_red = min(0.90, unit.dmg_red + 0.60)
        _add_status(unit, "嘲讽", turns=3, timing="hits", source=unit, polarity="buff")
        if not int(unit.skill_budgets.get("shenyun_5541_guard", 0)):
            unit.skill_budgets["shenyun_5541_guard"] = 1
            _add_status(unit, "神睿守护", turns=99, timing="big_round",
                        source=unit, polarity="buff")

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if unit.has_status("神睿守护"):
            engine.add_soul(1 - unit.team_id, -2, f"{unit.name}神睿守护降魂")
            unit.statuses = [s for s in unit.statuses if s.name != "神睿守护"]


@register_race(5839)
class ShenyunTimeKing5839Handler(SkillHandler):
    """时驭王者·时空。"""

    CNAME = "时驭王者·时空"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("攻击无视免疫")
        unit.flags.add("时间轮转")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if big_round == 1:
            count = min(4, sum(1 for a in _allies(engine, unit) if "神攻" in (a.role or "")))
            engine.add_soul(unit.team_id, count, f"{unit.name}时间轮转回魂")
        if big_round in (2, 3):
            attackers = [a for a in _allies(engine, unit) if "神攻" in (a.role or "")]
            for ally in sorted(attackers, key=lambda a: (a.hp / max(1.0, a.hp_max), a.uid))[:2]:
                if not ally.death_revives:
                    _death_revive(ally, 1.0, 3)
            for ally in sorted(
                [a for a in attackers if a.alive],
                key=lambda a: (a.vigour, a.uid),
            )[:2]:
                ally.vigour = ally.vigour_max
                _add_status(ally, "免疫", turns=1, timing="hits",
                            source=unit, polarity="buff")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super:
            unit.vigour = unit.vigour_max


@register_race(5871)
class ShenyunFanti5871Handler(SkillHandler):
    """天机龙皇·梵天。"""

    CNAME = "天机龙皇·梵天"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("逆命天誓")
        unit.vigour = unit.vigour_max

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if unit.vigour >= unit.vigour_max:
            engine.add_soul(unit.team_id, 2, f"{unit.name}满气势回魂")
        else:
            unit.vigour = unit.vigour_max

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super or not results:
            return
        target = getattr(results[0], "target", None)
        if target is None:
            return
        if _add_status(target, "眩晕", turns=1, timing="big_round",
                       source=unit, polarity="ctrl"):
            return
        engine.add_soul(1 - unit.team_id, -2, f"{unit.name}眩晕免疫补偿")
        if not int(unit.skill_budgets.get("shenyun_5871_revive", 0)):
            unit.skill_budgets["shenyun_5871_revive"] = 1
            _death_revive(unit, 1.0, 3)
            _add_status(unit, "连携", turns=1, timing="casts", source=unit, polarity="buff")


@register_race(6366)
class ShenyunSiling6366Handler(SkillHandler):
    """杀神铸魂·死令。"""

    CNAME = "杀神铸魂·死令"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        _death_revive(unit, 0.33, 1)
        _death_revive(unit, 0.33, 1)
        stronger = [e for e in _enemies(engine, unit) if e.fight_power > unit.fight_power]
        unit.dmg_amp += min(0.60, 0.10 * len(stronger))
        if any(
            "龙尊权能" in e.flags and e.y == unit.y
            for e in _enemies(engine, unit)
        ):
            unit.flags.add("弑神傲骨")
            unit.crit_rate = min(1.0, unit.crit_rate + 0.40)
            unit.crit_dmg += 0.40
            unit.pierce_rate = min(2.0, unit.pierce_rate + 0.60)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def on_after_hit(self, engine, unit: Unit, target: Unit, hit_res, is_super: bool) -> None:
        if not is_super or not getattr(hit_res, "crit", False):
            return
        row = [e for e in _enemies(engine, unit) if e.y == target.y]
        if not row:
            return
        victim = max(row, key=lambda e: (e.hp_max, e.uid))
        for _ in range(2):
            _add_status(victim, "毁灭伤害·Ⅳ", value=unit.atk,
                        turns=1, timing="hits", source=unit, polarity="high_neg")


__all__ = [
    "ShenyunYisa5313Handler",
    "ShenyunGretel5385Handler",
    "ShenyunThumb5502Handler",
    "ShenyunKaya5512Handler",
    "ShenyunDora5541Handler",
    "ShenyunTimeKing5839Handler",
    "ShenyunFanti5871Handler",
    "ShenyunSiling6366Handler",
]

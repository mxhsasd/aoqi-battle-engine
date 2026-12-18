"""神运 P3 第 639 批：5238/5904/5432/5676。"""

from __future__ import annotations

import copy
from typing import List

from ..damage import strike
from ..models import Unit
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p5 import _add_status, _allies, _death_revive, _enemies


def _dragon_authority(unit: Unit, allies: List[Unit]) -> None:
    dragons = [u for u in allies if "龙尊" in u.name or "龙皇" in u.name]
    for ally in sorted(dragons, key=lambda u: (-u.fight_power, u.uid))[:2]:
        ally.flags.add("龙尊权能")


def _first_per_row(units: List[Unit]) -> List[Unit]:
    rows = {}
    for unit in units:
        rows.setdefault(unit.y, []).append(unit)
    return [min(row, key=lambda u: (u.x, u.uid)) for row in rows.values() if row]


def _spawn_clone(engine, unit: Unit, owner: Unit) -> None:
    side = engine.sides[unit.team_id]
    occupied = {(u.x, u.y) for u in side.units if u.alive}
    empty = [(x, y) for y in range(0, 4) for x in range(0, 6)
             if (x, y) not in occupied]
    if not empty:
        return
    next_uid = max((u.uid for u in side.units), default=100) + 1
    clone = copy.copy(unit)
    clone.uid = next_uid
    clone.x, clone.y = empty[0]
    clone.statuses = []
    clone.skill_budgets = {"clone_owner_uid": owner.uid}
    clone.combo_ready = []
    clone.shield_att = 0.0
    clone.flags = set(unit.flags) | {"王龙分身"}
    clone.skill_ids = dict(unit.skill_ids)
    clone.from_replay = False
    side.units.append(clone)


@register_race(5238)
class ShenyunLongzun5238Handler(SkillHandler):
    """神运王者龙尊：三王鼎立、回气免伤与王龙分身。"""

    CNAME = "神运王者龙尊"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫初级负面", "免疫控制", "非直接伤害归零",
                           "逆克制不减伤"})
        allies = _allies(engine, unit)
        _dragon_authority(unit, allies)
        # 多只王者龙时只有极限战力最高的一只释放分身。
        same = [u for u in allies if u.race_id == 5238]
        if same and unit.uid == max(same, key=lambda u: (u.fight_power, -u.uid)).uid:
            for _ in range(2):
                _spawn_clone(engine, unit, unit)
        if "龙尊权能" in unit.flags:
            hidden = sorted((u for u in allies if "王者龙" in u.name),
                            key=lambda u: (u.x, u.y, u.uid))
            if hidden:
                _add_status(hidden[0], "隐身", turns=1, timing="big_round",
                            source=unit, polarity="buff")
        unit.skill_budgets["longzun5238_sanwang"] = 0
        unit.skill_budgets["longzun5238_huiqi"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0,
                         target_mode="row" if is_super else "single")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if int(unit.skill_budgets.get("longzun5238_huiqi", 0)) < 3:
            unit.skill_budgets["longzun5238_huiqi"] = int(
                unit.skill_budgets.get("longzun5238_huiqi", 0)) + 1
            _add_status(unit, "回气免伤", turns=1, timing="hits",
                        source=unit, polarity="buff")
        if not is_super or "龙尊权能" not in unit.flags:
            return
        if int(unit.skill_budgets.get("longzun5238_sanwang", 0)) >= 1:
            return
        unit.skill_budgets["longzun5238_sanwang"] = 1
        dead = sorted((u for u in _allies(engine, unit)
                       if not u.alive and "龙尊" in u.name),
                      key=lambda u: (u.x, u.y, u.uid))
        if dead:
            _death_revive(dead[0], 1.0, 3)


@register_race(5904)
class ShenyunZhengli5904Handler(SkillHandler):
    """神运神暗正理：轮回止境/轮回跃境。"""

    CNAME = "神运神暗正理"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫初级负面", "反弹伤害归零"})
        _death_revive(unit, 0.66, 2)
        _death_revive(unit, 0.66, 2)
        for ally in _allies(engine, unit):
            _add_status(ally, "轮回跃境", turns=None, timing="big_round",
                        source=unit, polarity="buff")
        unit.skill_budgets["zhengli5904_soul_bonus"] = 1

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_owner_death(self, engine, unit: Unit) -> None:
        # [轮回止境]：首次死亡给通灵师的两点魂改为 0。
        soul = engine.souls[unit.team_id]
        if unit.skill_budgets.get("zhengli5904_soul_bonus", 0):
            soul.points = max(0, soul.points - 2)
            unit.skill_budgets["zhengli5904_soul_bonus"] = 0


@register_race(5432)
class ShenyunNemo5432Handler(SkillHandler):
    """神运钻石尼莫妮：魂灵苏生与通灵额外效果。"""

    CNAME = "神运钻石尼莫妮"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫初级负面", "非直接伤害归零"})
        unit.skill_budgets["nemo5432_souls"] = 0
        unit.skill_budgets["nemo5432_combo"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_resonance(self, engine, unit: Unit) -> None:
        spent = int(getattr(engine, "_last_soul_spent", 0) or 0)
        if spent >= 4:
            unit.combo_ready.append("nemo5432")
            unit.skill_budgets["nemo5432_combo"] = 1
        if spent >= 8:
            _add_status(unit, "免伤", turns=1, timing="hits",
                        source=unit, polarity="buff")
            _add_status(unit, "嘲讽", turns=1, timing="hits",
                        source=unit, polarity="buff")
        if spent >= 12:
            for ally in _first_per_row([u for u in _allies(engine, unit) if not u.alive]):
                _death_revive(ally, 0.66, 2)

    def on_ally_after_cast(self, engine, unit: Unit, actor: Unit,
                           is_super: bool, results) -> None:
        if actor.base_role() == "神平衡" and actor.alive:
            n = int(unit.skill_budgets.get("nemo5432_souls", 0))
            if n < 12:
                engine.add_soul(unit.team_id, 1, "尼莫妮魂灵")
                unit.skill_budgets["nemo5432_souls"] = n + 1

    def on_ally_being_hit(self, engine, unit: Unit, attacker: Unit,
                          target: Unit, hit_res, is_super: bool) -> None:
        if target.alive and target.base_role() == "神平衡":
            n = int(unit.skill_budgets.get("nemo5432_souls", 0))
            if n < 12:
                engine.add_soul(unit.team_id, 1, "尼莫妮魂灵")
                unit.skill_budgets["nemo5432_souls"] = n + 1


@register_race(5676)
class ShenyunBoccaccio5676Handler(SkillHandler):
    """神运薄伽丘：噬神屏障/噬神领域与吞噬万物。"""

    CNAME = "神运薄伽丘"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫初级负面", "免疫控制", "非直接伤害归零"})
        _dragon_authority(unit, _allies(engine, unit))
        unit.shield_att += max(1.0, unit.matk + unit.hp_max)
        unit.skill_budgets["boccaccio5676_layers"] = 0
        unit.skill_budgets["boccaccio5676_devour"] = 0
        if "龙尊权能" in unit.flags:
            _add_status(unit, "噬神领域", turns=None, timing="big_round",
                        source=unit, polarity="buff")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0,
                         target_mode="row" if is_super else "single")

    def _devour(self, engine, unit: Unit, target: Unit) -> None:
        if not target.alive:
            return
        unit.skill_budgets["boccaccio5676_devour"] = int(
            unit.skill_budgets.get("boccaccio5676_devour", 0)) + 1
        target.hp = 0.0
        if target in engine.sides[target.team_id].units:
            pass
        layers = int(unit.skill_budgets.get("boccaccio5676_layers", 0))
        if layers < 4:
            unit.skill_budgets["boccaccio5676_layers"] = layers + 1
            if layers + 1 == 1:
                unit.dmg_red = min(0.90, unit.dmg_red + 0.60)
            elif layers + 1 == 2:
                unit.dmg_amp = getattr(unit, "dmg_amp", 0.0) + 0.60
                unit.crit_rate = getattr(unit, "crit_rate", 0.0) + 1.20

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        for hr in results or []:
            if getattr(hr, "died", False):
                self._devour(engine, unit, hr.target)
        if not is_super or "龙尊权能" not in unit.flags:
            return
        for i in range(2):
            allies = sorted((u for u in _allies(engine, unit) if u.alive),
                            key=lambda u: (u.hp / max(1.0, u.hp_max), u.uid))
            if allies:
                allies[0].shield_att += max(1.0, unit.matk + unit.hp_max)
        dead = sorted((u for u in _allies(engine, unit) if not u.alive),
                      key=lambda u: (-u.fight_power, u.uid))
        if dead:
            _death_revive(dead[0], 1.0, 3)

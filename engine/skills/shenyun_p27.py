"""神运 P3 第 647 批：5262 不朽天命·我自不休 / 6576 无尽天命·我自不休。"""

from __future__ import annotations

from typing import List

from ..models import EffectTier, Unit, normalize_attr
from .core_pets import BuxiuHandler
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p16 import _counter_attr
from .shenyun_p17 import ShenyunBuxiu5285Handler
from .shenyun_p5 import _add_status, _allies, _death_revive, _enemies


def _enemy_soul_owner(engine, unit: Unit):
    soul = engine.souls.get(1 - unit.team_id)
    if soul is None or soul.owner_uid is None:
        return None
    return next((u for u in engine.sides[1 - unit.team_id].units
                 if u.uid == soul.owner_uid), None)


def _apply_void(engine, unit: Unit, big_round: int) -> None:
    if big_round > 2:
        return
    owner = _enemy_soul_owner(engine, unit)
    if owner is None or not owner.alive:
        return
    _add_status(owner, "命运渺远", turns=None, timing="big_round",
                source=unit, polarity="debuff")
    engine.log.events.append(f"{unit.name}命运维度·空封锁{owner.name}")


@register_race(5262, 5263, 5284)
class ShenyunBuxiu5262Handler(ShenyunBuxiu5285Handler):
    """不朽天命·我自不休（命运维度·空 + 不灭之命）。"""

    CNAME = "不朽天命·我自不休"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        super().on_battle_enter(engine, unit)
        unit.flags.discard("命运维度·诛")
        unit.flags.add("命运维度·空")
        unit.flags.add("不灭之命")
        unit.skill_budgets["buxiu5262_layers"] = 3
        unit.skill_budgets["buxiu5262_revive_uses"] = 0
        for _ in range(3):
            _death_revive(unit, 1.0, 3)
        unit.dmg_amp += 0.60
        unit.dmg_red = min(0.90, unit.dmg_red + 0.60)
        if _enemy_soul_owner(engine, unit) is None:
            unit.flags.add("buxiu5262_no_soul")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=100.0, target_mode="row", target_count=2)
        return SkillSpec(mult_pct=100.0)

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if "命运维度·空" in unit.flags:
            _apply_void(engine, unit, big_round)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        unit.skill_budgets["buxiu5262_orig_attr"] = unit.attr
        if is_super and "龙尊权能" in unit.flags and targets:
            unit.attr = _counter_attr(targets[0].attr)
        if not is_super:
            for target in targets:
                _add_status(target, "格挡率降低", value=0.60, turns=2,
                            timing="hits", source=unit, polarity="debuff")
                _add_status(target, "防暴率降低", value=0.60, turns=2,
                            timing="hits", source=unit, polarity="debuff")
                _add_status(target, "闪避率降低", value=0.60, turns=2,
                            timing="hits", source=unit, polarity="debuff")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        unit.attr = str(unit.skill_budgets.get("buxiu5262_orig_attr", unit.attr))
        if is_super:
            engine.grant_combo(unit, source_id=unit.uid, mode="conditional")
            if int(unit.skill_budgets.get("buxiu5262_layers", 0)) > 0:
                unit.vigour = min(unit.vigour_max, int(unit.vigour) + 100)

    def on_owner_death(self, engine, unit: Unit) -> None:
        layers = int(unit.skill_budgets.get("buxiu5262_layers", 0))
        if layers > 0:
            unit.skill_budgets["buxiu5262_layers"] = layers - 1
            engine.log.events.append(f"{unit.name}消耗不灭之命")
        if "buxiu5262_no_soul" in unit.flags:
            for ally in engine.sides[unit.team_id].units:
                if ally.uid == unit.uid or ally.alive:
                    continue
                _death_revive(ally, 0.33, 1)
                engine.log.events.append(f"{unit.name}不灭之命令{ally.name}复生")
                break


@register_race(6576, 6577, 6578, 6579, 6580, 6584, 6587, 6588, 6589,
               6592, 6593, 6594, 6599, 6600, 6601, 6602, 6670, 6671,
               6672, 6673, 6677, 6678, 6679, 6680, 7166, 7167, 7168,
               7169, 7611, 7612, 7613, 7614)
class ShenyunBuxiu6576Handler(BuxiuHandler):
    """无尽天命·我自不休（灵初/龙尊觉醒/命运领域·空）。"""

    CNAME = "无尽天命·我自不休"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        super().on_battle_enter(engine, unit)
        unit.flags.add("龙尊觉醒")
        if "龙尊权能" in unit.flags:
            unit.flags.discard("命运领域·劫")
            unit.flags.add("命运领域·空")
        unit.skill_budgets["buxiu6576_void_round"] = 0

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if "命运领域·空" not in unit.flags:
            return
        if int(unit.skill_budgets.get("buxiu6576_void_round", 0)) >= 2:
            return
        unit.skill_budgets["buxiu6576_void_round"] = int(
            unit.skill_budgets.get("buxiu6576_void_round", 0)) + 1
        _apply_void(engine, unit, big_round)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        unit.skill_budgets["buxiu6576_orig_attr"] = unit.attr
        if is_super and "龙尊权能" in unit.flags and targets:
            unit.attr = _counter_attr(targets[0].attr)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        unit.attr = str(unit.skill_budgets.get("buxiu6576_orig_attr", unit.attr))
        if not is_super:
            return
        soul = engine.souls.get(unit.team_id)
        if soul is None or soul.owner_uid is None:
            return
        owner = next((u for u in _allies(engine, unit) if u.uid == soul.owner_uid), None)
        if owner is None or not owner.alive:
            return
        role = owner.base_role()
        if role in ("神平衡", "神盾"):
            owner.shield_att += unit.base_hp_max
        elif role in ("神攻", "神速"):
            _add_status(owner, "全伤提升", value=6600.0, turns=1,
                        timing="big_round", source=unit, polarity="buff")
        engine.log.events.append(f"{unit.name}超杀联动通灵师{owner.name}")

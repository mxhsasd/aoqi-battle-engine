"""神运 P3 第 636 批：5390/5419/5753/6295。"""

from __future__ import annotations

from typing import List, Optional

from ..models import (
    COUNTER_MAP,
    EffectTier,
    StatusInstance,
    Unit,
    check_attr_relation,
    normalize_attr,
)
from .core_pets import YinmiePoShengLongHandler
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p2 import _grant_revive
from .shenyun_p5 import _add_status, _allies, _death_revive, _enemies


def _counter_attr(target_attr: str) -> str:
    target = normalize_attr(target_attr)
    for attr, beaten in COUNTER_MAP.items():
        if target in beaten:
            return attr
    return target


def _max_atk(unit: Unit) -> float:
    return max(float(unit.atk), float(unit.matk))


def _result_target(engine, unit: Unit, result):
    target = getattr(result, "target", None)
    if isinstance(target, Unit):
        return target
    uid = getattr(result, "target_uid", None)
    team_id = getattr(result, "target_team", None)
    if uid is None:
        return None
    if team_id is None:
        team_id = 1 - unit.team_id
    return next((u for u in engine.sides[team_id].units if u.uid == uid), None)


def _taunt(unit: Unit, hits: int) -> None:
    unit.taunt = True
    unit.skill_budgets["shenyun_taunt_hits"] = max(
        int(unit.skill_budgets.get("shenyun_taunt_hits", 0)), hits
    )
    _add_status(unit, "嘲讽", turns=hits, timing="hits", source=unit, polarity="buff")


def _taunt_after_hit(unit: Unit, base_red: float) -> None:
    if not unit.taunt:
        unit.dmg_red = max(0.0, base_red)
        return
    left = int(unit.skill_budgets.get("shenyun_taunt_hits", 0)) - 1
    unit.skill_budgets["shenyun_taunt_hits"] = max(0, left)
    if left <= 0:
        unit.taunt = False
        unit.dmg_red = max(0.0, base_red)


@register_race(5390)
class ShenyunBuxiu5390Handler(SkillHandler):
    """不朽天命·我自不休。"""

    CNAME = "不朽天命·我自不休"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({
            "免疫初级负面", "免疫控制", "反弹伤害归零", "非直接伤害归零",
            "攻击满气势不增气势",
        })
        dragons = [u for u in _allies(engine, unit)
                   if "龙尊" in u.name or "龙皇" in u.name]
        for ally in sorted(dragons, key=lambda u: (-u.fight_power, u.uid))[:2]:
            ally.flags.add("龙尊权能")
        soul0 = engine.souls.get(0)
        soul1 = engine.souls.get(1)
        if ("龙尊权能" in unit.flags and soul0 is not None and soul1 is not None
                and soul0.owner_uid is not None and soul1.owner_uid is not None):
            unit.flags.add("命运领域·降")
        unit.skill_budgets["buxiu5390_descent_round"] = -1
        unit.skill_budgets["buxiu5390_pending"] = 0
        unit.skill_budgets["buxiu5390_orig_attr"] = unit.attr

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        unit.skill_budgets["buxiu5390_orig_attr"] = unit.attr
        if is_super and "龙尊权能" in unit.flags and targets:
            unit.attr = _counter_attr(targets[0].attr)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        unit.attr = str(unit.skill_budgets.get("buxiu5390_orig_attr", unit.attr))
        if not is_super or "龙尊权能" not in unit.flags:
            return
        if "命运领域·降" not in unit.flags:
            return
        cur = int(getattr(engine, "current_big_round", 0) or 0)
        if int(unit.skill_budgets.get("buxiu5390_descent_round", -1)) == cur:
            return
        unit.skill_budgets["buxiu5390_descent_round"] = cur
        unit.skill_budgets["buxiu5390_pending"] = 1
        unit.skill_budgets["buxiu5390_skip_uid"] = unit.uid

    def on_team_cast_completed(self, engine, unit: Unit, actor: Unit, is_super: bool) -> None:
        if not unit.skill_budgets.get("buxiu5390_pending", 0):
            return
        if unit.skill_budgets.pop("buxiu5390_skip_uid", None) == actor.uid:
            return
        own_soul = engine.souls.get(unit.team_id)
        enemy_soul = engine.souls.get(1 - unit.team_id)
        if own_soul is None or enemy_soul is None or not actor.alive:
            return
        if own_soul.owner_uid != actor.uid or own_soul.owner_uid is None:
            return
        unit.skill_budgets["buxiu5390_pending"] = 0
        if own_soul.triggered <= enemy_soul.triggered and own_soul.points > 0:
            engine.add_soul(1 - unit.team_id, -own_soul.points,
                            f"{unit.name}命运维度·降降低敌魂")
        remaining = (own_soul.rule.times is None
                     or own_soul.triggered < own_soul.rule.times)
        if remaining:
            own_soul.sealed_enemy_turns = 0
            own_soul.force_trigger_pending += 1
            actor.add_status(StatusInstance("命运骤临", tier=EffectTier.HIGH,
                                            polarity="lingchu_pos"))


@register_race(5419)
class ShenyunMimengli5419Handler(SkillHandler):
    """神拾忆梦·弥梦离。"""

    CNAME = "神拾忆梦·弥梦离"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.dmg_red = max(unit.dmg_red, 0.30)
        _taunt(unit, 1)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_big_round_before_vigour_restore(self, engine, unit: Unit, big_round: int) -> None:
        # 925419: 每个大回合开始时，同横排其他精灵+50；须先于灵初保底100结算。
        for ally in _allies(engine, unit):
            if ally.uid != unit.uid and ally.y == unit.y:
                before = int(ally.vigour)
                after = int(min(int(ally.vigour_max), before + 50))
                ally.vigour = after
                engine.record_vigour_event(
                    ally, "200057", before, after, source_uid=unit.uid
                )

    def _behind(self, engine, unit: Unit) -> Optional[Unit]:
        row = [u for u in _allies(engine, unit) if u.uid != unit.uid and u.y == unit.y]
        behind = [u for u in row if u.x > unit.x]
        return min(behind or row, key=lambda u: (u.x, u.uid), default=None)

    def _memory_support(self, engine, unit: Unit) -> None:
        _grant_revive(engine, unit, unit, name="复生·Ⅳ", pct=1.33,
                      effect_tier=4)
        _taunt(unit, 2)
        unit.dmg_red = max(unit.dmg_red, 0.60)
        engine.add_soul(1 - unit.team_id, -2, f"{unit.name}记忆涌现降魂")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        engine.add_soul(1 - unit.team_id, -2, f"{unit.name}超杀降魂")
        _taunt(unit, 2)
        unit.dmg_red = max(unit.dmg_red, 0.60)
        target = self._behind(engine, unit)
        if target is not None:
            _add_status(target, "记忆涌现·正", turns=3, timing="casts",
                        source=unit, polarity="buff")

    def on_ally_after_cast(self, engine, unit: Unit, actor: Unit, is_super: bool, results) -> None:
        status = next((s for s in actor.statuses if s.name == "记忆涌现·正"), None)
        if status is None:
            return
        if status.remaining_turns is not None and status.remaining_turns > 1:
            status.remaining_turns -= 1
        else:
            actor.statuses = [s for s in actor.statuses if s.name != "记忆涌现·正"]
        self._memory_support(engine, unit)

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        _taunt_after_hit(unit, 0.30)


@register_race(5753)
class ShenyunYami5753Handler(SkillHandler):
    """奥秘·小亚咪。"""

    CNAME = "奥秘·小亚咪"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.skill_budgets["yami_stacks"] = 0
        unit.skill_budgets["yami_seen_attrs"] = set()

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def select_targets(self, engine, unit: Unit, is_super: bool, spec, enemy_side):
        countered = [u for u in enemy_side.alive_units()
                     if check_attr_relation(unit.attr, u.attr)[0]]
        if countered:
            return [min(countered, key=lambda u: (u.y, u.x, u.uid))]
        return super().select_targets(engine, unit, is_super, spec, enemy_side)

    def _gain_stack(self, engine, unit: Unit) -> None:
        stacks = int(unit.skill_budgets.get("yami_stacks", 0))
        if stacks >= 4:
            return
        stacks += 1
        unit.skill_budgets["yami_stacks"] = stacks
        engine.add_soul(1 - unit.team_id, -2, f"{unit.name}幻彩奥秘吸魂")
        if stacks == 2:
            _add_status(unit, "奥秘好奇", turns=1, timing="big_round",
                        source=unit, polarity="buff")
        elif stacks == 4:
            _add_status(unit, "连携", turns=1, timing="casts",
                        source=unit, polarity="buff")
            engine.grant_combo(unit, source_id=unit.uid, generation="legacy",
                               mode="direct")

    def on_full_turn_end(self, engine, unit: Unit, ended_team_id: int) -> None:
        if ended_team_id == unit.team_id:
            return
        seen = set(unit.skill_budgets.get("yami_seen_attrs", set()))
        for enemy in engine.sides[1 - unit.team_id].units:
            attr = normalize_attr(enemy.attr)
            if not attr or attr in seen:
                continue
            if int(getattr(enemy, "full_turn_casts", 0) or 0) > 0 or not enemy.alive:
                seen.add(attr)
                self._gain_stack(engine, unit)
        unit.skill_budgets["yami_seen_attrs"] = seen

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if unit.has_status("奥秘好奇"):
            enemies = _enemies(engine, unit)
            if enemies and not any(check_attr_relation(unit.attr, u.attr)[0] for u in enemies):
                lowest = min(enemies, key=lambda u: (u.fight_power, u.uid))
                unit.attr = _counter_attr(lowest.attr)
            unit.statuses = [s for s in unit.statuses if s.name != "奥秘好奇"]
        if is_super and int(unit.skill_budgets.get("yami_stacks", 0)) >= 4 and targets:
            _add_status(targets[0], "疗愈衰减·Ⅳ", value=1.33 * unit.hp_max,
                        tier=EffectTier.LINGCHU, polarity="lingchu_neg",
                        turns=1, timing="hits", source=unit)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        _add_status(unit, "连击", turns=1, timing="casts",
                    source=unit, polarity="buff")
        engine.enqueue_extra_hit(unit, 1)
        if any((target := _result_target(engine, unit, r)) is not None
               and check_attr_relation(unit.attr, target.attr)[0]
               for r in (results or [])):
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}克制降魂")
        if is_super:
            unit.vigour = min(unit.vigour_max, int(unit.vigour) + 50)


@register_race(6295, 6296, 6297, 6299, 6301, 6305, 7590, 7592, 7594)
class ShenyunLuyingarde6295Handler(YinmiePoShengLongHandler):
    """永沦终湮·路因加德；同时保留旧 6295/6296 堙灭形态的兼容逻辑。"""

    CNAME = "永沦终湮·路因加德"

    @staticmethod
    def _is_luyingarde(unit: Unit) -> bool:
        return "路因加德" in unit.name or "终湮" in unit.name

    def on_battle_enter(self, engine, unit: Unit) -> None:
        if not self._is_luyingarde(unit):
            return
        unit.flags.update({
            "免疫初级负面", "免疫控制", "非直接伤害归零",
        })
        dragons = [u for u in _allies(engine, unit)
                   if "龙尊" in u.name or "龙皇" in u.name]
        for ally in sorted(dragons, key=lambda u: (-u.fight_power, u.uid))[:2]:
            ally.flags.add("龙尊权能")
        if "龙尊权能" in unit.flags:
            unit.flags.update({"终湮神力", "终湮灵力", "攻击无视免疫", "无视保命"})
            _death_revive(unit, 1.0, 3)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if not self._is_luyingarde(unit):
            return super().get_skill_spec(engine, unit, is_super)
        if is_super or unit.race_id == 6296:
            return SkillSpec(mult_pct=450.0, total_share=True,
                             target_mode="multi", target_count=3,
                             attack_type="physical")
        return SkillSpec(mult_pct=100.0, attack_type="physical")

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if not self._is_luyingarde(unit):
            return super().on_big_round_start(engine, unit, big_round)
        # 共享二回合变身与攻防增益。dmg_amp 是受伤提升，不能作为自身增伤。
        if unit.race_id in (6295, 6296):
            super().on_big_round_start(engine, unit, big_round)
        else:
            unit.atk_boost = min(1.50, unit.atk_boost + 0.10)
            unit.dmg_red = min(0.60, unit.dmg_red + 0.10)
        _add_status(unit, "终湮神力", turns=2, timing="big_round",
                    source=unit, polarity="buff")
        if "龙尊权能" in unit.flags:
            _add_status(unit, "抢占先机", turns=1, timing="big_round",
                        source=unit, polarity="buff")

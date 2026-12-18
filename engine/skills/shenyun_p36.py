"""神运 P3 第 656 批：6025 律则秩序·龙尊 / 6586 无尽天命·我自不休。"""

from __future__ import annotations

import copy
from typing import List

from ..models import EffectTier, ReviveCharge, StatusInstance, Unit, check_attr_relation
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p5 import _add_status, _allies, _death_revive, _enemies


def _dragon_authority(unit: Unit, allies: List[Unit]) -> None:
    dragons = [u for u in allies if "龙尊" in u.name or "龙皇" in u.name]
    for ally in sorted(dragons, key=lambda u: (-u.fight_power, u.uid))[:2]:
        ally.flags.add("龙尊权能")


def _spawn_envoy(engine, unit: Unit) -> None:
    side = engine.sides[unit.team_id]
    if any(u.is_envoy and u.envoy_owner_uid == unit.uid and u.alive for u in side.units):
        return
    occupied = {(u.x, u.y) for u in side.units if u.alive}
    empty = [(x, y) for y in range(4) for x in range(6) if (x, y) not in occupied]
    if not empty:
        return
    envoy = copy.copy(unit)
    envoy.uid = max((u.uid for u in side.units), default=100) + 1
    envoy.x, envoy.y = empty[-1]
    envoy.name = "秩序异灵"
    envoy.role = ""
    envoy.is_envoy = True
    envoy.envoy_owner_uid = unit.uid
    envoy.is_phantom = False
    envoy.is_contract = False
    envoy.summoned_entered = True
    envoy.from_replay = False
    envoy.statuses = []
    envoy.skill_budgets = {}
    envoy.combo_ready = []
    envoy.shield_att = 0.0
    envoy.death_revives = []
    envoy.skill_ids = dict(unit.skill_ids)
    side.units.append(envoy)


def _counter_attr(attr: str) -> str:
    for candidate in ("21", "22", "23", "24", "25", "26", "28"):
        if check_attr_relation(candidate, attr)[0]:
            return candidate
    return attr


@register_race(6025, 6033, 6035, 6037, 6039, 6041, 6043, 6189, 6191, 6193, 7385)
class ShenyunOrderLongzun6025Handler(SkillHandler):
    """律则秩序·龙尊：异灵、龙魂、秩序领域与异灵追击。"""

    CNAME = "律则秩序·龙尊"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫初级负面", "免疫控制", "非直接伤害归零"})
        for _ in range(2):
            _death_revive(unit, 0.33, 1)
        _dragon_authority(unit, _allies(engine, unit))
        if "龙尊权能" in unit.flags:
            unit.flags.add("秩序领域")
        unit.skill_budgets["p36_soul"] = 3
        _spawn_envoy(engine, unit)

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        unit.skill_budgets["p36_soul"] = 3 if "秩序领域" in unit.flags else 0
        unit.skill_budgets["p36_assist_done"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if unit.is_envoy:
            if is_super or unit.has_status("异灵强化"):
                return SkillSpec(mult_pct=200.0)
            return SkillSpec(mult_pct=100.0)
        return SkillSpec(mult_pct=200.0)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if unit.is_envoy or not is_super or not targets:
            return
        if "龙尊权能" in unit.flags:
            target = targets[0]
            original = target.attr
            target.attr = _counter_attr(original)
            _add_status(target, "龙尊权能·属性变化", turns=1, timing="big_round",
                        source=unit, polarity="debuff")
            envoy = self._envoy(engine, unit)
            if envoy is not None:
                _add_status(envoy, "异灵强化", turns=1, timing="big_round",
                            source=unit, polarity="buff")

    def _envoy(self, engine, unit: Unit):
        return next((u for u in engine.sides[unit.team_id].units
                     if u.is_envoy and u.envoy_owner_uid == unit.uid), None)

    def _trigger_pursuit(self, engine, unit: Unit) -> None:
        envoy = self._envoy(engine, unit)
        if envoy is None or not envoy.alive:
            return
        if int(unit.skill_budgets.get("p36_soul", 0)) <= 0:
            return
        unit.skill_budgets["p36_soul"] = int(unit.skill_budgets["p36_soul"]) - 1
        engine.enqueue_post_cast(
            unit.team_id,
            lambda spirit=envoy: self._cast_envoy(engine, spirit),
        )

    def _cast_envoy(self, engine, envoy: Unit) -> None:
        if not envoy.alive:
            return
        saved = envoy.vigour
        try:
            envoy.vigour = max(envoy.vigour, 100.0)
            engine._execute_cast(envoy, fbs=False, pr=1)
        finally:
            envoy.vigour = saved

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results: List) -> None:
        if unit.is_envoy:
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}异灵普攻吸魂")
            if is_super or unit.has_status("异灵强化"):
                for target in _enemies(engine, unit)[:1]:
                    _add_status(target, "气势降低", value=100.0, turns=1,
                                timing="casts", source=unit, polarity="debuff")
                unit.statuses = [s for s in unit.statuses if s.name != "异灵强化"]
            return
        if is_super:
            self._trigger_pursuit(engine, unit)

    def on_ally_after_cast(self, engine, unit: Unit, actor: Unit, is_super: bool,
                           results: List) -> None:
        if unit.is_envoy or actor.uid == unit.uid or not is_super:
            return
        if "秩序领域" in unit.flags and int(unit.skill_budgets.get("p36_assist_done", 0)) == 0:
            unit.skill_budgets["p36_assist_done"] = 1
            self._trigger_pursuit(engine, unit)

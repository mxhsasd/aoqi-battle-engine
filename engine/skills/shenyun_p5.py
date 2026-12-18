"""神运 P3 第 625 批：5387/5526/5534/5748/5801/5807/5903/5905。"""

from __future__ import annotations

from typing import List

from ..models import EffectTier, ReviveCharge, StatusInstance, Unit, normalize_attr
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p2 import _grant_revive


def _add_status(unit: Unit, name: str, *, tier=EffectTier.HIGH, value: float = 0.0,
                polarity: str = "other", turns=None, timing="big_round",
                source: Unit | None = None) -> bool:
    return unit.add_status(StatusInstance(
        name=name, value=value, tier=tier, polarity=polarity,
        source_unit_id=source.uid if source else None,
        source_team_id=source.team_id if source else None,
        remaining_turns=turns, timing_unit=timing, independent=True,
    ))


def _allies(engine, unit: Unit) -> List[Unit]:
    return engine.sides[unit.team_id].alive_units()


def _enemies(engine, unit: Unit) -> List[Unit]:
    return [u for u in engine.sides[1 - unit.team_id].alive_units()
            if u.summoned_entered and not u.is_envoy]


def _shield(unit: Unit, target: Unit, mult: float) -> None:
    if target.alive:
        target.shield_bb = max(target.shield_bb, mult * (float(target.pdef) + float(target.mdef)))


def _death_revive(unit: Unit, pct: float = 1.0, tier: int = 3) -> None:
    unit.death_revives.append(ReviveCharge(
        name=f"死亡复生·{'ⅠⅡⅢⅣ'[max(0, min(3, tier - 1))]}",
        pct=pct, effect_tier=tier, source_base_hp=float(unit.base_hp_max),
        cleanses_no_heal=True,
    ))


def _first_per_row(engine, team_id: int) -> List[Unit]:
    by_row = {}
    for u in engine.sides[team_id].alive_units():
        if u.summoned_entered and not u.is_envoy and u.y not in by_row:
            by_row[u.y] = u
    return list(by_row.values())


@register_race(5387)
class ShenyunManyue5387Handler(SkillHandler):
    CNAME = "神引因缘·满月"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        # 召唤师/契约体系已经由引擎的开局召唤处理；这里只标记满月的隐匿入口。
        unit.flags.add("满月隐匿")
        _add_status(unit, "隐身", turns=1, timing="big_round", source=unit, polarity="buff")

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if not targets:
            return
        target = targets[0]
        if normalize_attr(target.attr) == "神盾":
            unit.dmg_amp += 0.20
            unit.hit_rate = max(unit.hit_rate, 1.2)
            unit.flags.add("攻击无视免疫")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        if unit.has_status("隐身"):
            unit.vigour = min(unit.vigour_max, unit.vigour + 100)
        hidden = [u for u in _allies(engine, unit) if u.has_status("隐身")]
        if len(hidden) > 1:
            for status in list(unit.statuses):
                if status.name == "隐身":
                    unit.statuses.remove(status)


@register_race(5526)
class ShenyunAnhei5526Handler(SkillHandler):
    CNAME = "圣佑缚厄·暗黑"

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if targets:
            _add_status(targets[0], "无法回血", turns=2, timing="hits", source=unit, polarity="high_neg")

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("梦想无限·暗黑")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super or not results:
            return
        target = results[0].target
        if target is not None:
            _add_status(target, "梦想无限·暗黑", value=0.30, turns=2, timing="hits", source=unit, polarity="high_neg")
            target.block_rate = max(0.0, target.block_rate - 0.60)
            target.dodge_rate = max(0.0, getattr(target, "dodge_rate", 0.0) - 0.60)


@register_race(5534)
class ShenyunLianjin5534Handler(SkillHandler):
    CNAME = "知贤沉毅·炼金"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        if any("梦想无限·暗黑" in u.flags or u.has_status("梦想无限·暗黑") for u in _allies(engine, unit)):
            for ally in _allies(engine, unit):
                if ally.uid != unit.uid and ("梦" in ally.name):
                    _add_status(ally, "梦想无限·炼金", turns=9, timing="big_round", source=unit, polarity="buff")

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if big_round == 1:
            unit.hp_max *= 1.33
            unit.base_hp_max *= 1.33
            unit.hp *= 1.33
            _shield(unit, unit, 0.6)
        elif big_round == 2:
            unit.vigour = unit.vigour_max
            _shield(unit, unit, 0.6)


@register_race(5748)
class ShenyunLilith5748Handler(SkillHandler):
    CNAME = "黑桃魔王·莉莉丝"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        if sum(1 for ally in _allies(engine, unit) if ally.gender in {"female", "女"}) >= 3:
            unit.flags.add("皇牌魔兵")
        unit.skill_budgets["shenyun_5748_seeds"] = 3 if "皇牌魔兵" in unit.flags else 0

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if "皇牌魔兵" in unit.flags:
            unit.skill_budgets["shenyun_5748_seeds"] = min(
                3, int(unit.skill_budgets.get("shenyun_5748_seeds", 0)) + 3
            )

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        _shield(unit, unit, 0.9)
        seeds = int(unit.skill_budgets.get("shenyun_5748_seeds", 0))
        for _ in range(seeds):
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}因果魔种")

    def on_full_turn_end(self, engine, unit: Unit, ended_team_id: int) -> None:
        seeds = int(unit.skill_budgets.get("shenyun_5748_seeds", 0))
        if seeds <= 0:
            return
        dead = [a for a in engine.sides[unit.team_id].units if a.hp <= 0 and a.summoned_entered]
        if not dead:
            return
        unit.skill_budgets["shenyun_5748_seeds"] = seeds - 1
        engine.add_soul(1 - unit.team_id, -2, f"{unit.name}因果魔种死亡降魂")
        own_soul = engine.souls.get(unit.team_id)
        enemy_soul = engine.souls.get(1 - unit.team_id)
        if own_soul is not None and enemy_soul is not None and own_soul.points <= enemy_soul.points:
            engine.add_soul(unit.team_id, 2, f"{unit.name}因果魔种补偿")


@register_race(5801)
class ShenyunQi5801Handler(SkillHandler):
    CNAME = "天辉星钥·启"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        if any(a.is_contract for a in _allies(engine, unit)):
            unit.flags.add("契约召唤")
        unit.flags.add("元素技·神光")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super and "契约召唤" in unit.flags:
            unit.skill_budgets["shenyun_5801_savior"] = 2

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if int(unit.skill_budgets.get("shenyun_5801_savior", 0)) <= 0:
            return
        unit.skill_budgets["shenyun_5801_savior"] -= 1
        _grant_revive(engine, unit, unit, name="复生·Ⅲ", pct=1.0, effect_tier=3)
        for ally in _allies(engine, unit):
            if ally.is_contract:
                _grant_revive(engine, unit, ally, name="复生·Ⅲ", pct=1.0, effect_tier=3)


@register_race(5807)
class ShenyunXi5807Handler(SkillHandler):
    CNAME = "光羽启世·夕"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        _death_revive(unit, 1.0, 3)
        _shield(unit, unit, 1.8)
        behind = [a for a in _allies(engine, unit) if a.y > unit.y and a.x == unit.x]
        if behind:
            target = min(behind, key=lambda a: a.y)
            if target.role in {"attack"} or normalize_attr(target.attr) == "神攻":
                _add_status(unit, "集中·横向", turns=2, timing="big_round", source=unit, polarity="buff")
                _death_revive(target, 1.0, 3)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if is_super:
            unit.dmg_amp += 0.60
            unit.dmg_red = max(unit.dmg_red, 0.60)


@register_race(5903)
class ShenyunMermaid5903Handler(SkillHandler):
    CNAME = "凛海泣音·美人鱼"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫初级负面")
        unit.flags.add("反弹伤害归零")
        if getattr(engine, "is_arena", True):
            unit.flags.add("竞技专精")
            unit.flags.add("非直接伤害归零")
            unit.flags.add("免疫无法行动")
            unit.flags.add("免疫气势降低")
        unit.dodge_rate = max(unit.dodge_rate, 2.5)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if "竞技专精" not in unit.flags or not targets:
            return
        count = int(unit.skill_budgets.get("shenyun_5903_drain", 0))
        if count < 3:
            targets[0].vigour = max(0, targets[0].vigour - 100)
            _add_status(unit, "极限闪避", turns=1, timing="hits", source=unit, polarity="buff")
            unit.dodge_rate = max(unit.dodge_rate, 2.5)
            unit.skill_budgets["shenyun_5903_drain"] = count + 1

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if "竞技专精" in unit.flags:
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}属性克制降魂")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if "竞技专精" in unit.flags and results:
            target = results[0].target
            if target is not None and getattr(target, "attr", None) != unit.attr:
                engine.add_soul(1 - unit.team_id, -1, f"{unit.name}克制降魂")


@register_race(5905)
class ShenyunZhengli5905Handler(SkillHandler):
    CNAME = "永世轮回·正理"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("轮回跃境")
        _death_revive(unit, 0.66, 2)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if not targets:
            return
        target = targets[0]
        key = f"shenyun_5905_seen_{target.uid}"
        if not unit.skill_budgets.get(key):
            unit.skill_budgets[key] = 1
            _add_status(target, "疗愈衰减·Ⅳ", value=1.33 * unit.hp_max,
                        tier=EffectTier.LINGCHU, polarity="lingchu_neg",
                        turns=1, timing="hits", source=unit)
        else:
            _add_status(target, "受伤提升", value=1.50, turns=1, timing="hits",
                        source=unit, polarity="high_neg")


__all__ = [
    "ShenyunManyue5387Handler",
    "ShenyunAnhei5526Handler",
    "ShenyunLianjin5534Handler",
    "ShenyunLilith5748Handler",
    "ShenyunQi5801Handler",
    "ShenyunXi5807Handler",
    "ShenyunMermaid5903Handler",
    "ShenyunZhengli5905Handler",
]

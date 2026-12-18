"""神运 P3 第 629 批：5559/5637/5669/5684/5758/5763/5779/5864。"""

from __future__ import annotations

from typing import List, Optional

from ..models import EffectTier, ReviveCharge, StatusInstance, Unit, normalize_attr
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p1 import _is_female
from .shenyun_p2 import _grant_revive
from .shenyun_p5 import _add_status, _allies, _death_revive, _enemies, _first_per_row, _shield


def _is_dream_team(unit: Unit) -> bool:
    return "梦之队" in unit.name or "梦之队" in unit.flags


def _is_shenyun(unit: Unit) -> bool:
    return (
        unit.name.startswith("[神运]")
        or "神运" in unit.flags
        or 5000 <= int(unit.race_id) < 7000
    )


def _lowest_allies(engine, unit: Unit, count: int, pred=None) -> List[Unit]:
    pool = [a for a in _allies(engine, unit) if pred is None or pred(a)]
    return sorted(pool, key=lambda a: (a.hp / max(1.0, a.hp_max), a.uid))[:count]


def _enemy_fronts(engine, unit: Unit) -> List[Unit]:
    by_row = {}
    for enemy in sorted(_enemies(engine, unit), key=lambda u: (u.y, u.x, u.uid)):
        by_row.setdefault(enemy.y, enemy)
    return list(by_row.values())


def _dream_fronts(engine, unit: Unit) -> List[Unit]:
    by_row = {}
    for ally in sorted(_allies(engine, unit), key=lambda a: (a.y, a.x, a.uid)):
        if _is_dream_team(ally):
            by_row.setdefault(ally.y, ally)
    return list(by_row.values())


def _add_death_revive(unit: Unit, name: str, pct: float = 1.0, tier: int = 3) -> None:
    unit.death_revives.append(ReviveCharge(
        name=name,
        pct=pct,
        effect_tier=tier,
        source_base_hp=float(unit.base_hp_max),
        tier=EffectTier.HIGH,
        cleanses_no_heal=True,
        is_death_revive=True,
    ))


@register_race(5559)
class ShenyunAixin5559Handler(SkillHandler):
    """圣洁愈灵·爱心。"""

    CNAME = "圣洁愈灵·爱心"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        _death_revive(unit, 1.0, 3)
        unit.flags.add("梦想无限·爱心")
        allies = _allies(engine, unit)
        has_dark = any("暗黑" in a.name for a in allies)
        for ally in _dream_fronts(engine, unit):
            if ally.uid != unit.uid:
                _add_status(ally, "梦想传递", turns=99, timing="big_round",
                            source=unit, polarity="buff")
        if has_dark:
            for ally in allies:
                if _is_dream_team(ally):
                    _add_status(ally, "梦想无限·爱心", turns=99, timing="big_round",
                                source=unit, polarity="buff")

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if big_round != 2:
            return
        for ally in _allies(engine, unit):
            if _is_dream_team(ally):
                _grant_revive(engine, unit, ally, name="复生·Ⅲ", pct=1.0, effect_tier=3)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        count = int(unit.skill_budgets.get("shenyun_5559_trigger", 0))
        if count >= 3:
            return
        dream = [a for a in _allies(engine, unit) if _is_dream_team(a)]
        for ally in _lowest_allies(engine, unit, 2, _is_dream_team):
            _grant_revive(engine, unit, ally, name="复生·Ⅱ", pct=0.66, effect_tier=2)
        engine.add_soul(1 - unit.team_id, -min(4, len(dream)), f"{unit.name}祈疗灵境")
        unit.skill_budgets["shenyun_5559_trigger"] = count + 1


@register_race(5637)
class ShenyunShengzhu5637Handler(SkillHandler):
    """至崇龙尊·圣主。"""

    CNAME = "至崇龙尊·圣主"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("免疫初级负面")
        unit.flags.add("免疫气势降低")
        unit.flags.add("免疫无法行动")
        unit.flags.add("非直接伤害归零")
        unit.dmg_red = max(unit.dmg_red, 0.45)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        engine.add_soul(1 - unit.team_id, -2, f"{unit.name}御龙战衍天穹")
        contracts = [a for a in engine.sides[unit.team_id].units if a.is_contract]
        if not contracts:
            return
        contract = contracts[0]
        contract.vigour = min(contract.vigour_max, contract.vigour + 50)
        count = int(unit.skill_budgets.get("shenyun_5637_first", 0))
        if count:
            return
        unit.skill_budgets["shenyun_5637_first"] = 1
        _add_status(unit, "免伤", turns=1, timing="hits", source=unit, polarity="buff")
        unit.no_damage = max(unit.no_damage, 1)
        _add_status(contract, "免伤", turns=1, timing="hits", source=unit, polarity="buff")
        contract.no_damage = max(contract.no_damage, 1)
        if _is_shenyun(contract) and "龙尊" not in contract.name:
            _add_status(contract, "连携", turns=1, timing="casts", source=unit, polarity="buff")
            engine.grant_combo(contract, source_id=unit.race_id, generation="legacy",
                               mode="conditional")


@register_race(5669)
class ShenyunNuoya5669Handler(SkillHandler):
    """掣电霆凰·诺亚。"""

    CNAME = "掣电霆凰·诺亚"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        _add_status(unit, "抢占先机", turns=99, timing="big_round",
                    source=unit, polarity="buff")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        used = int(unit.skill_budgets.get("_cast_vigour_used", 0))
        if used >= 250 and results and getattr(results[0], "target", None) is not None:
            target = results[0].target
            target.vigour = max(0, target.vigour - 100)

    def on_after_hit(self, engine, unit: Unit, target: Unit, hit_res, is_super: bool) -> None:
        if not target.alive:
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}击杀降魂")

    def on_ally_after_cast(self, engine, unit: Unit, actor: Unit, is_super: bool, results) -> None:
        attrs = [normalize_attr(a.attr) for a in _allies(engine, unit)]
        allowed = {"神光", "神暗", "神灵", "神无极"}
        if sum(1 for a in attrs if a in allowed) < 4 or len(set(attrs) & allowed) < 3:
            return
        actor_attr = normalize_attr(actor.attr)
        if actor_attr not in allowed:
            return
        key = f"shenyun_5669_attr_{actor_attr}"
        if unit.skill_budgets.get(key):
            return
        unit.skill_budgets[key] = 1
        for ally in _allies(engine, unit):
            if normalize_attr(ally.attr) == "神光":
                ally.vigour = min(ally.vigour_max, ally.vigour + 75)

    def activate_element_skill(self, engine, unit: Unit, target: Optional[Unit] = None) -> None:
        """显式施放 505669 元素技：改目标为神光，全阵神光获得元素活化。"""
        target = target or unit
        target.attr = "神光"
        for ally in engine.sides[unit.team_id].alive_units():
            if normalize_attr(ally.attr) != "神光" or ally.has_status("元素活化"):
                continue
            ally.add_status(StatusInstance(
                name="元素活化", tier=EffectTier.LINGCHU, polarity="other",
                source_unit_id=unit.uid, source_team_id=unit.team_id,
                remaining_turns=None, independent=True,
            ))


@register_race(5684)
class ShenyunTali5684Handler(SkillHandler):
    """万界洞悉·塔梨。"""

    CNAME = "万界洞悉·塔梨"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.dmg_red = max(unit.dmg_red, 0.45)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=200.0, prefer_stealth=True)
        return SkillSpec(mult_pct=100.0)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        _add_status(unit, "秒杀", turns=1, timing="hits", source=unit, polarity="buff")
        if targets:
            self._ku_nan(engine, unit, targets[0])

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        count = int(unit.skill_budgets.get("shenyun_5684_shield", 0))
        if count >= 3:
            return
        for _ in range(2):
            _shield(unit, unit, 0.90)
        _add_status(unit, "护盾·Ⅲ", turns=3, timing="hits", source=unit, polarity="buff")
        unit.taunt = True
        _add_status(unit, "嘲讽", turns=3, timing="hits", source=unit, polarity="buff")
        unit.skill_budgets["shenyun_5684_shield"] = count + 1

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        self._ku_nan(engine, unit, attacker)

    def _ku_nan(self, engine, unit: Unit, target: Unit) -> None:
        if not target.alive:
            return
        count = int(unit.skill_budgets.get("shenyun_5684_ku", 0))
        if count >= 4:
            return
        unit.skill_budgets["shenyun_5684_ku"] = count + 1
        _add_status(target, "苦难剧透", turns=1, timing="big_round",
                    source=unit, polarity="high_neg")
        for name in ("免疫", "免伤"):
            status = next((s for s in target.statuses if s.name == name), None)
            if status is not None:
                target.statuses.remove(status)
                return
        target.block_rate = max(0.0, target.block_rate - 0.60)
        target.anti_crit_rate = max(0.0, target.anti_crit_rate - 0.60)
        engine.add_soul(1 - unit.team_id, -1, f"{unit.name}苦难剧透")


@register_race(5758)
class ShenyunGai5758Handler(SkillHandler):
    """沉灵诉梦·盖西瑞。"""

    CNAME = "沉灵诉梦·盖西瑞"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.dmg_red = max(unit.dmg_red, 0.45)
        unit.base_hp_max *= 2.0
        unit.hp_max *= 2.0
        unit.hp *= 2.0
        if not any(a.taunt for a in _allies(engine, unit)):
            engine.set_focus(unit, "集中·横向", full_turns=2)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        count = int(unit.skill_budgets.get("shenyun_5758_trigger", 0))
        if count >= 2:
            return
        _grant_revive(engine, unit, unit, name="复生·Ⅱ", pct=0.66, effect_tier=2)
        _add_status(unit, "沉梦低吟", turns=1, timing="big_round",
                    source=unit, polarity="buff")
        _shield(unit, unit, 0.90)
        _add_status(unit, "临时护盾·Ⅲ", turns=1, timing="hits",
                    source=unit, polarity="buff")
        unit.skill_budgets["shenyun_5758_shield_layers"] = count + 1
        unit.skill_budgets["shenyun_5758_trigger"] = count + 1

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if not unit.alive:
            return
        engine.add_soul(unit.team_id, 1, f"{unit.name}受击回魂")
        layers = int(unit.skill_budgets.get("shenyun_5758_shield_layers", 0))
        if layers > 0:
            _shield(unit, unit, 0.90)
            _add_status(unit, "临时护盾·Ⅲ", turns=1, timing="hits",
                        source=unit, polarity="buff")
            unit.skill_budgets["shenyun_5758_shield_layers"] = layers - 1


@register_race(5763)
class ShenyunNuoya5763Handler(SkillHandler):
    """祈月王者·诺雅。"""

    CNAME = "祈月王者·诺雅"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.immunity = max(unit.immunity, 1)
        _add_status(unit, "免疫", turns=1, timing="hits", source=unit, polarity="buff")
        females = [a for a in _allies(engine, unit) if _is_female(a)]
        if len(females) >= 5:
            for ally in _female_fronts(engine, unit):
                _add_status(ally, "祈月回响", turns=99, timing="big_round",
                            source=unit, polarity="buff")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0)

    def select_targets(self, engine, unit: Unit, is_super: bool, spec: SkillSpec, enemy_side) -> List[Unit]:
        enemies = sorted(enemy_side.alive_units(), key=lambda u: (u.y, u.x, u.uid))
        return [enemies[-1]] if enemies else []

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        unit.vigour = unit.vigour_max
        count = int(unit.skill_budgets.get("shenyun_5763_trigger", 0))
        if count >= 3:
            return
        for ally in _allies(engine, unit):
            if _is_female(ally):
                ally.immunity = max(ally.immunity, 1)
        unit.skill_budgets["shenyun_5763_trigger"] = count + 1
        if unit.has_status("连携") or "连携" in unit.flags:
            adjacent = [a for a in _allies(engine, unit)
                        if a.uid != unit.uid and a.x == unit.x and _is_female(a)]
            if adjacent:
                adjacent.sort(key=lambda a: a.uid)
                adjacent[0].vigour = min(adjacent[0].vigour_max,
                                         adjacent[0].vigour + 100)

    def on_ally_after_cast(self, engine, unit: Unit, actor: Unit, is_super: bool, results) -> None:
        if not is_super or not actor.has_status("祈月回响"):
            return
        for status in list(actor.statuses):
            if status.name == "祈月回响":
                actor.statuses.remove(status)
        first = next((a for a in _allies(engine, unit)
                      if a.race_id == 5763 and "诺雅" in a.name), None)
        if first is not None and first.alive:
            engine.grant_combo(first, source_id=unit.race_id, generation="legacy",
                               mode="conditional")
            _add_status(first, "连携", turns=1, timing="casts",
                        source=unit, polarity="buff")
        else:
            engine.add_soul(unit.team_id, 2, f"{unit.name}祈月回响")


@register_race(5779)
class ShenyunRose5779Handler(SkillHandler):
    """长梦沉眠·玫瑰公主。"""

    CNAME = "长梦沉眠·玫瑰公主"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.dmg_red = max(unit.dmg_red, 0.60)
        if getattr(engine, "is_arena", True):
            unit.flags.add("竞技专精")
            unit.flags.add("免疫无法行动")
            unit.flags.add("免疫气势降低")
            unit.flags.add("非直接伤害归零")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        count = int(unit.skill_budgets.get("shenyun_5779_trigger", 0))
        if count >= 2:
            return
        engine.set_focus(unit, "集中·纵向", full_turns=1)
        if "竞技专精" in unit.flags:
            _add_status(unit, "纯净酣眠", turns=2, timing="big_round",
                        source=unit, polarity="buff")
        if count == 0 and "竞技专精" in unit.flags and results:
            target = getattr(results[0], "target", None)
            if target is not None:
                if not _add_status(target, "强力枷锁", turns=1, timing="big_round",
                                   source=unit, polarity="ctrl"):
                    engine.add_soul(1 - unit.team_id, -2, f"{unit.name}枷锁免疫补偿")
        unit.skill_budgets["shenyun_5779_trigger"] = count + 1

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if not unit.alive or not unit.has_status("纯净酣眠"):
            return
        _grant_revive(engine, unit, unit, name="复生·Ⅲ", pct=1.0, effect_tier=3)
        unit.block_rate += 0.30


@register_race(5864)
class ShenyunNuoya5864Handler(SkillHandler):
    """启光幻神·诺亚。"""

    CNAME = "启光幻神·诺亚"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        _add_death_revive(unit, "死亡回气复生", 1.0, 3)
        adjacent = [a for a in _allies(engine, unit) if abs(a.x - unit.x) + abs(a.y - unit.y) == 1]
        if adjacent:
            adjacent.sort(key=lambda a: a.uid)
            _add_death_revive(adjacent[0], "死亡回气复生", 1.0, 3)
        unit.skill_budgets["shenyun_5864_stacks"] = 3
        unit.dmg_amp += 0.60
        unit.flags.add("蓄势强击·3")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=450.0, total_share=True, target_mode="row")
        return SkillSpec(mult_pct=200.0)

    def select_targets(self, engine, unit: Unit, is_super: bool, spec: SkillSpec, enemy_side) -> List[Unit]:
        if is_super:
            return _enemy_fronts(engine, unit)
        return super().select_targets(engine, unit, is_super, spec, enemy_side)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        stacks = int(unit.skill_budgets.get("shenyun_5864_stacks", 3))
        if stacks >= 2:
            unit.flags.add("攻击无视免疫")
        if stacks >= 3:
            unit.flags.add("无视保命")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        stacks = int(unit.skill_budgets.get("shenyun_5864_stacks", 3))
        if stacks >= 3:
            unit.skill_budgets["shenyun_5864_stacks"] = 2
            unit.dmg_amp = max(0.0, unit.dmg_amp - 0.20)
            unit.flags.discard("攻击无视免疫")
            unit.flags.discard("无视保命")

    def on_heal(self, engine, unit: Unit, amount: int, *, is_revive: bool = False,
                revive_source: Optional[str] = None) -> None:
        if amount <= 0:
            return
        count = int(unit.skill_budgets.get("shenyun_5864_heals", 0)) + 1
        unit.skill_budgets["shenyun_5864_heals"] = count
        if count % 5 == 0:
            stacks = min(3, int(unit.skill_budgets.get("shenyun_5864_stacks", 0)) + 1)
            unit.skill_budgets["shenyun_5864_stacks"] = stacks
            unit.dmg_amp += 0.20
            unit.flags.add(f"蓄势强击·{stacks}")


def _female_fronts(engine, unit: Unit) -> List[Unit]:
    by_row = {}
    for ally in sorted(_allies(engine, unit), key=lambda a: (a.y, a.x, a.uid)):
        if _is_female(ally):
            by_row.setdefault(ally.y, ally)
    return list(by_row.values())


__all__ = [
    "ShenyunAixin5559Handler",
    "ShenyunShengzhu5637Handler",
    "ShenyunNuoya5669Handler",
    "ShenyunTali5684Handler",
    "ShenyunGai5758Handler",
    "ShenyunNuoya5763Handler",
    "ShenyunRose5779Handler",
    "ShenyunNuoya5864Handler",
]

"""神运 P3 第 637 批：6465/6231/5406/5285/6641。"""

from __future__ import annotations

from typing import List, Optional

from ..models import EffectTier, StatusInstance, Unit, check_attr_relation
from .bwiki_auto import BudongAutoHandler, _load_bwiki
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p5 import _add_status, _allies, _death_revive, _enemies
from .shenyun_p16 import ShenyunBuxiu5390Handler


def _soul_owner(engine, team_id: int) -> Optional[Unit]:
    soul = engine.souls.get(team_id)
    if soul is None or soul.owner_uid is None:
        return None
    return next((u for u in engine.sides[team_id].units
                 if u.uid == soul.owner_uid), None)


def _grant_fate(engine, unit: Unit) -> None:
    soul = engine.souls.get(unit.team_id)
    owner = _soul_owner(engine, unit.team_id)
    if soul is None or owner is None or not owner.alive:
        return
    if soul.rule.times is not None and soul.triggered >= soul.rule.times:
        return
    soul.sealed_enemy_turns = 0
    soul.force_trigger_pending += 1
    owner.add_status(StatusInstance(
        "命运骤临", tier=EffectTier.HIGH, polarity="lingchu_pos"
    ))


@register_race(5285)
class ShenyunBuxiu5285Handler(ShenyunBuxiu5390Handler):
    """不朽天命·我自不休（命运维度·诛）。"""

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
            unit.flags.add("命运维度·诛")
        unit.skill_budgets["buxiu5285_kills"] = 0
        unit.skill_budgets["buxiu5285_triggers"] = 0
        unit.skill_budgets["buxiu5285_orig_attr"] = unit.attr

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        unit.skill_budgets["buxiu5285_orig_attr"] = unit.attr
        if is_super and "龙尊权能" in unit.flags and targets:
            from .shenyun_p16 import _counter_attr
            unit.attr = _counter_attr(targets[0].attr)

    def on_after_hit(self, engine, unit: Unit, target: Unit, hit_res, is_super: bool) -> None:
        if hit_res.died and not hit_res.revived:
            unit.skill_budgets["buxiu5285_kills"] = int(
                unit.skill_budgets.get("buxiu5285_kills", 0)
            ) + 1

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        unit.attr = str(unit.skill_budgets.get("buxiu5285_orig_attr", unit.attr))
        if "命运维度·诛" not in unit.flags:
            return
        kills = int(unit.skill_budgets.get("buxiu5285_kills", 0))
        triggers = int(unit.skill_budgets.get("buxiu5285_triggers", 0))
        while triggers < 2 and kills >= (triggers + 1) * 2:
            _grant_fate(engine, unit)
            triggers += 1
        unit.skill_budgets["buxiu5285_triggers"] = triggers


@register_race(5406)
class ShenyunCiyuan5406Handler(SkillHandler):
    """灼天焚寂·次元龙。"""

    CNAME = "灼天焚寂·次元龙"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("no_reverse_counter_penalty")
        unit.flags.add("非直接伤害归零")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0,
                         segments=2)

    def on_after_hit(self, engine, unit: Unit, target: Unit, hit_res, is_super: bool) -> None:
        if hit_res.kind.name == "ATTACK" and hit_res.countered:
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}克制攻击降魂")
        if hit_res.died and not hit_res.revived:
            engine.add_soul(1 - unit.team_id, -2, f"{unit.name}击杀吸收通灵魂")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super or int(unit.skill_budgets.get("_cast_vigour_used", 0)) < 250:
            return
        enemies = _enemies(engine, unit)
        if not enemies:
            return
        first = max(enemies, key=lambda u: (u.fight_power, -u.uid))
        others = [u for u in enemies if u.uid != first.uid and not u.has_status("强力枷锁")]
        targets = [first]
        if others:
            targets.append(engine.rng.choice(others))
        for target in targets:
            _add_status(target, "强力枷锁", turns=1, timing="big_round",
                        source=unit, polarity="debuff")


@register_race(6231)
class ShenyunZhixu6231Handler(SkillHandler):
    """神宪王者·秩序。"""

    CNAME = "神宪王者·秩序"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫无法行动", "非直接伤害归零"})
        _death_revive(unit, 0.33, 1)
        _death_revive(unit, 0.33, 1)
        for ally in _allies(engine, unit):
            _add_status(ally, "神宪意志", turns=None, timing="big_round",
                        source=unit, polarity="buff")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if not is_super or not unit.has_status("神宪意志"):
            return
        round_no = int(getattr(engine, "current_big_round", 0) or 0)
        if int(unit.skill_budgets.get("shenyun6231_will_round", -1)) == round_no:
            return
        unit.skill_budgets["shenyun6231_will_round"] = round_no
        _add_status(unit, "意志之力", turns=1, timing="big_round",
                    source=unit, polarity="buff")

    def _check_will(self, engine, unit: Unit) -> None:
        role = unit.base_role()
        if not role:
            return
        members = [u for u in _allies(engine, unit) if u.base_role() == role]
        if not members or not all(u.has_status("意志之力") for u in members):
            return
        uses = int(unit.skill_budgets.get("shenyun6231_will_uses", 0))
        if uses >= 4:
            return
        unit.skill_budgets["shenyun6231_will_uses"] = uses + 1
        for member in members:
            member.statuses = [s for s in member.statuses if s.name != "意志之力"]
        owners = [u for u in _allies(engine, unit) if "秩序" in u.name]
        if owners:
            _add_status(owners[0], "连携", turns=1, timing="casts",
                        source=unit, polarity="buff")
            engine.grant_combo(owners[0], source_id=unit.uid,
                               generation="legacy", mode="direct")
        else:
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}神宪意志降魂")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        unit.vigour = unit.vigour_max
        if is_super:
            engine.add_soul(1 - unit.team_id, -3, f"{unit.name}超杀降魂")
        self._check_will(engine, unit)


@register_race(6465)
class ShenyunAres6465Handler(SkillHandler):
    """裁律龙皇·阿瑞斯。"""

    CNAME = "裁律龙皇·阿瑞斯"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({"免疫气势降低", "非直接伤害归零"})
        unit.dmg_red = max(unit.dmg_red, 0.60)
        unit.skill_budgets["6465_extra_done"] = 0
        unit.skill_budgets["6465_revive"] = 0
        unit.skill_budgets["6465_taunt"] = 0
        unit.skill_budgets["6465_shield"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def _mark_order(self, engine, unit: Unit, target: Optional[Unit]) -> None:
        if target is None or not target.alive:
            return
        if not target.has_status("秩序之灵"):
            chosen = target
        else:
            others = [u for u in _enemies(engine, unit)
                      if not u.has_status("秩序之灵")]
            if not others:
                return
            chosen = min(others, key=lambda u: (u.y, u.x, u.uid))
        _add_status(chosen, "秩序之灵", turns=None, timing="big_round",
                    source=unit, polarity="debuff")
        count = sum(1 for u in _enemies(engine, unit) if u.has_status("秩序之灵"))
        if count >= 1 and not unit.skill_budgets.get("6465_revive"):
            unit.skill_budgets["6465_revive"] = 1
            _death_revive(unit, 1.0, 3)
        if count >= 2 and not unit.skill_budgets.get("6465_taunt"):
            unit.skill_budgets["6465_taunt"] = 1
            unit.taunt = True
            _add_status(unit, "集中·全体", turns=None, timing="big_round",
                        source=unit, polarity="buff")
        if count >= 4 and not unit.skill_budgets.get("6465_shield"):
            unit.skill_budgets["6465_shield"] = 1
            unit.shield_bb = max(unit.shield_bb, float(unit.base_hp_max))
            _death_revive(unit, 1.33, 4)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if not targets:
            return
        target = targets[0]
        target.anti_crit_rate = max(0.0, target.anti_crit_rate - 0.80)
        target.block_rate = max(0.0, target.block_rate - 0.80)
        _add_status(target, "防暴降低", value=0.80, turns=2, timing="hits",
                    source=unit, polarity="debuff")
        _add_status(target, "格挡降低", value=0.80, turns=2, timing="hits",
                    source=unit, polarity="debuff")

    def on_after_hit(self, engine, unit: Unit, target: Unit, hit_res, is_super: bool) -> None:
        self._mark_order(engine, unit, target)

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        self._mark_order(engine, unit, attacker)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super and not unit.skill_budgets.get("6465_extra_done"):
            unit.skill_budgets["6465_extra_done"] = 1
            engine.enqueue_extra_hit(unit, 1)


@register_race(6641)
class ShenyunBudong6641Handler(BudongAutoHandler):
    """命尽葬神·我自不动（复用 BWIKI 自动解析，并补元素技/入场标记）。"""

    CNAME = "命尽葬神·我自不动"

    def __init__(self) -> None:
        super().__init__("命尽葬神·我自不动",
                         _load_bwiki()["命尽葬神·我自不动"])

    def on_battle_enter(self, engine, unit: Unit) -> None:
        super().on_battle_enter(engine, unit)
        unit.flags.add("灵初被动")
        allies = _allies(engine, unit)
        speed = [u for u in allies if u.base_role() == "神速"]
        attack = [u for u in allies if u.base_role() == "神攻"]
        if len(speed) >= 2 and len(attack) >= 2:
            for ally in sorted(speed, key=lambda u: (u.y, u.x, u.uid))[:2]:
                _add_status(ally, "葬神不息", turns=None, timing="big_round",
                            source=unit, polarity="buff")
            for ally in sorted(attack, key=lambda u: (-u.y, -u.x, u.uid))[:2]:
                _add_status(ally, "命尽无常", turns=None, timing="big_round",
                            source=unit, polarity="buff")

    def activate_element_skill(self, engine, unit: Unit,
                               target: Optional[Unit] = None) -> None:
        if unit.skill_budgets.get("budong_element"):
            return
        unit.skill_budgets["budong_element"] = 1
        for ally in _allies(engine, unit):
            ally.hp_max += 50000
            ally.hp += 50000
            ally.atk += 50000
            ally.matk += 50000
            ally.pdef += 50000
            ally.mdef += 50000
            ally.dmg_amp += 0.25
            ally.dmg_red = min(0.60, ally.dmg_red + 0.20)

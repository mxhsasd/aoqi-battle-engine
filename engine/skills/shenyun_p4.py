"""神运 P3 第 624 批：5257/5283/5430/5440/5539/5618/5874/6017/6018/6195。

覆盖验收台账中明确写出的缺失条款。竞技场/精英玩法等入口在没有官方
战斗样本时只做可验证的显式开关，不把未确认的全局规则硬编码进通用流程。
"""

from __future__ import annotations

from typing import List, Optional

from ..models import EffectTier, ReviveCharge, StatusInstance, Unit, normalize_attr
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p2 import _grant_revive


def _add_status(
    unit: Unit,
    name: str,
    *,
    tier: EffectTier = EffectTier.HIGH,
    value: float = 0.0,
    polarity: str = "other",
    turns: Optional[int] = None,
    timing: str = "big_round",
    source: Optional[Unit] = None,
    independent: bool = True,
) -> bool:
    return unit.add_status(
        StatusInstance(
            name=name,
            value=value,
            tier=tier,
            polarity=polarity,
            source_unit_id=source.uid if source else None,
            source_team_id=source.team_id if source else None,
            remaining_turns=turns,
            timing_unit=timing,
            independent=independent,
        )
    )


def _allies(engine, unit: Unit) -> List[Unit]:
    return engine.sides[unit.team_id].alive_units()


def _enemies(engine, unit: Unit) -> List[Unit]:
    return [
        target for target in engine.sides[1 - unit.team_id].alive_units()
        if target.summoned_entered and not target.is_envoy
    ]


def _same_column(engine, unit: Unit) -> List[Unit]:
    return [
        ally for ally in engine.sides[unit.team_id].alive_units()
        if ally.uid != unit.uid and ally.x == unit.x
    ]


def _is_dragon(unit: Unit) -> bool:
    return unit.race_id in set(range(6567, 6575)) | {7148, 7149, 7513} or "龙" in unit.name


def _heal(engine, unit: Unit, target: Unit, amount: int) -> None:
    if amount > 0 and target.alive:
        target.apply_heal(amount)


def _shield_iii(unit: Unit, target: Unit) -> None:
    if target.alive:
        target.shield_bb = max(
            getattr(target, "shield_bb", 0.0),
            0.9 * (float(target.pdef) + float(target.mdef)),
        )


def _drain_soul(engine, team_id: int, amount: int, reason: str) -> None:
    engine.add_soul(team_id, -amount, reason)


def _add_death_revive(unit: Unit, name: str = "死亡复生·Ⅲ", pct: float = 1.0, tier: int = 3) -> None:
    unit.death_revives.append(
        ReviveCharge(
            name=name,
            pct=pct,
            effect_tier=tier,
            source_base_hp=float(unit.base_hp_max),
            cleanses_no_heal=True,
        )
    )


@register_race(5257)
class ShenyunJinyu5257Handler(SkillHandler):
    """神愿千金·金玉。"""

    CNAME = "神愿千金·金玉"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.dmg_red = max(unit.dmg_red, 0.30)
        _shield_iii(unit, unit)

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        for ally in _same_column(engine, unit):
            _add_status(
                ally, "富贵险中求", turns=1, timing="big_round",
                source=unit, polarity="buff",
            )

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        used = int(unit.skill_budgets.get("_cast_vigour_used", 0))
        if used >= 150:
            engine.grant_combo(unit, source_id=unit.race_id, generation="legacy", mode="direct")
        if used >= 200:
            _drain_soul(engine, 1 - unit.team_id, 3, f"{unit.name}金福降魂")

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if unit.shield_bb > 0:
            unit.dmg_red = max(unit.dmg_red, 0.60)
        else:
            unit.dmg_red = max(unit.dmg_red, 0.30)

    def on_ally_after_cast(self, engine, unit: Unit, actor: Unit, is_super: bool, results) -> None:
        # [本利奉还]：让金玉回气；有击杀时补护盾·Ⅲ。
        if "本利奉还" in {s.name for s in actor.statuses}:
            unit.vigour = min(unit.vigour_max, unit.vigour + 100)
            if any(getattr(r, "target", None) is not None and getattr(r.target, "hp", 1) <= 0 for r in results):
                _shield_iii(unit, unit)


@register_race(5283)
class ShenyunUglyDuckling5283Handler(SkillHandler):
    """翎梦轻羽·丑小鸭。"""

    CNAME = "翎梦轻羽·丑小鸭"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        if getattr(engine, "is_arena", True):
            unit.flags.add("竞技专精")

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if not is_super or "竞技专精" not in unit.flags:
            return
        used = int(unit.skill_budgets.get("_cast_vigour_used", 0))
        if used >= 150:
            unit.flags.add("攻击无视免疫")
        if used >= 250 and int(unit.skill_budgets.get("shenyun_5283_double", 0)) < 3:
            unit.skill_budgets["shenyun_5283_double"] = int(unit.skill_budgets.get("shenyun_5283_double", 0)) + 1
            engine.grant_combo(unit, source_id=unit.race_id, generation="legacy", mode="direct")
            engine.grant_combo(unit, source_id=unit.race_id, generation="legacy", mode="direct")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        count = int(unit.skill_budgets.get("shenyun_5283_immune", 0))
        if count < 3:
            unit.immunity = max(unit.immunity, 1)
            unit.skill_budgets["shenyun_5283_immune"] = count + 1

    def on_ally_being_hit(self, engine, unit: Unit, attacker: Unit, target: Unit, hit_res, is_super: bool) -> None:
        if target.team_id != unit.team_id or target.uid == unit.uid:
            return
        if target.has_status("嘲讽"):
            unit.hit_rate = max(unit.hit_rate, 1.2)
            unit.dmg_amp = max(unit.dmg_amp, 0.20)

    def on_immune_triggered(self, engine, unit: Unit, target: Unit) -> None:
        if target.team_id == unit.team_id:
            unit.vigour = min(unit.vigour_max, unit.vigour + 35)


@register_race(5430)
class ShenyunAries5430Handler(SkillHandler):
    """白羊座·艾尔瑞兹。"""

    CNAME = "白羊座·艾尔瑞兹"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("狩猎专精")
        unit.dmg_amp = max(unit.dmg_amp, 0.60)

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if not is_super or not targets:
            return
        balance_count = len([
            ally for ally in _allies(engine, unit)
            if normalize_attr(ally.attr) == "神平衡"
        ])
        if balance_count:
            _add_status(
                targets[0], "额外伤害·Ⅱ",
                value=0.5 * unit.atk,
                tier=EffectTier.HIGH,
                polarity="high_neg",
                turns=balance_count,
                timing="hits",
                source=unit,
            )

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        count = int(unit.skill_budgets.get("shenyun_5430_revive", 0))
        if count >= 3:
            return
        dead = [
            ally for ally in engine.sides[unit.team_id].units
            if ally.hp <= 0 and ally.summoned_entered and not ally.is_envoy
        ]
        if dead:
            target = max(dead, key=lambda ally: (ally.base_hp_max, -ally.uid))
            _grant_revive(engine, unit, target, name="复生·Ⅳ", pct=1.0, effect_tier=4)
            unit.skill_budgets["shenyun_5430_revive"] = count + 1

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if "狩猎专精" in unit.flags:
            unit.vigour = min(unit.vigour_max, unit.vigour + 100)
            engine.add_soul(unit.team_id, 2, f"{unit.name}狩猎专精")

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if unit.hp >= unit.hp_max:
            unit.dmg_amp = max(unit.dmg_amp, 0.60)
        else:
            unit.dmg_red = max(unit.dmg_red, 0.60)


@register_race(5440)
class ShenyunZhuge5440Handler(SkillHandler):
    """谋定千古·诸葛亮。"""

    CNAME = "谋定千古·诸葛亮"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        _shield_iii(unit, unit)
        ours = len([
            ally for ally in _allies(engine, unit)
            if normalize_attr(ally.attr) in {"神速", "神攻"} or ally.role in {"speed", "attack"}
        ])
        theirs = len([
            enemy for enemy in _enemies(engine, unit)
            if normalize_attr(enemy.attr) in {"神速", "神攻"} or enemy.role in {"speed", "attack"}
        ])
        if ours < theirs:
            target = min(_enemies(engine, unit), key=lambda enemy: (enemy.y, enemy.x, enemy.uid), default=None)
            if target:
                _add_status(
                    target, "强力枷锁", tier=EffectTier.HIGH, polarity="ctrl",
                    turns=1, timing="big_round", source=unit,
                )
                if target.has_status("强力枷锁"):
                    _drain_soul(engine, 1 - unit.team_id, 2, f"{unit.name}枷锁免疫降魂")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super:
            unit.skill_budgets["shenyun_5440_bagua"] = 3

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        charges = int(unit.skill_budgets.get("shenyun_5440_bagua", 0))
        if not charges:
            return
        unit.skill_budgets["shenyun_5440_bagua"] = charges - 1
        unit.dmg_red = max(unit.dmg_red, 0.60)
        if normalize_attr(attacker.attr) != normalize_attr(unit.attr):
            for enemy in _enemies(engine, unit):
                if normalize_attr(enemy.attr) == normalize_attr(unit.attr):
                    _add_status(
                        enemy, "额外伤害·Ⅰ", value=0.25 * unit.atk,
                        tier=EffectTier.HIGH, polarity="high_neg",
                        turns=1, timing="hits", source=unit,
                    )


@register_race(5539)
class ShenyunBrahma5539Handler(SkillHandler):
    """神决御命·梵天。"""

    CNAME = "神决御命·梵天"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        for enemy in _enemies(engine, unit):
            if enemy.x == unit.x and enemy.y == unit.y:
                self._punish(engine, unit, enemy)

    def _punish(self, engine, unit: Unit, target: Unit) -> None:
        _add_status(
            target, "命运惩戒", tier=EffectTier.HIGH, polarity="other",
            turns=1, timing="big_round", source=unit,
        )
        if not _add_status(
            target, "眩晕", tier=EffectTier.HIGH, polarity="ctrl",
            turns=1, timing="big_round", source=unit,
        ):
            _drain_soul(engine, target.team_id, 2, f"{unit.name}眩晕免疫降魂")

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if unit.skill_budgets.get("shenyun_5539_immune"):
            return
        if normalize_attr(attacker.attr) != "神盾":
            unit.immunity = max(unit.immunity, 2)
            unit.skill_budgets["shenyun_5539_immune"] = 1

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super or unit.skill_budgets.get("shenyun_5539_first"):
            return
        unit.skill_budgets["shenyun_5539_first"] = 1
        enemies = _enemies(engine, unit)
        if not enemies:
            return
        killed = any(getattr(r, "target", None) is not None and getattr(r.target, "hp", 1) <= 0 for r in results)
        if not killed:
            target = engine.sides[1 - unit.team_id].default_primary_target(unit)
        else:
            target = min(enemies, key=lambda enemy: (enemy.fight_power, enemy.uid))
        if target:
            self._punish(engine, unit, target)


@register_race(5618)
class ShenyunMatchGirl5618Handler(SkillHandler):
    """遥夜烛光·火柴女孩。"""

    CNAME = "遥夜烛光·火柴女孩"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        if getattr(engine, "is_arena", True):
            unit.flags.add("竞技专精")
        for ally in _allies(engine, unit):
            if ally.gender == "female" or ally.gender == "女":
                _add_status(
                    ally, "柔光幻梦", turns=2, timing="big_round",
                    source=unit, polarity="buff",
                )

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        unit.no_damage = max(unit.no_damage, 3)
        engine.grant_combo(unit, source_id=unit.race_id, generation="legacy", mode="direct")
        if "竞技专精" in unit.flags:
            unit.skill_budgets["shenyun_5618_soft"] = 3

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        count = int(unit.skill_budgets.get("shenyun_5618_soul", 0))
        if count < 3:
            _drain_soul(engine, 1 - unit.team_id, 2, f"{unit.name}受击降魂")
            unit.skill_budgets["shenyun_5618_soul"] = count + 1

    def on_ally_being_hit(self, engine, unit: Unit, attacker: Unit, target: Unit, hit_res, is_super: bool) -> None:
        if target.team_id != unit.team_id or not target.has_status("柔光幻梦"):
            return
        if target.vigour >= 100 and int(unit.skill_budgets.get("shenyun_5618_soft", 0)) > 0:
            target.no_damage = max(target.no_damage, 1)
            unit.skill_budgets["shenyun_5618_soft"] -= 1
            _drain_soul(engine, 1 - unit.team_id, 2, f"{unit.name}柔光幻梦")


@register_race(5874)
class ShenyunAlois5874Handler(SkillHandler):
    """坠落王冠·阿洛伊斯。"""

    CNAME = "坠落王冠·阿洛伊斯"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.dmg_red = max(unit.dmg_red, 0.30)
        for _ in range(2):
            _add_death_revive(unit, "死亡复生·Ⅲ", 1.0, 3)

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if normalize_attr(attacker.attr) != normalize_attr(unit.attr):
            unit.dmg_red = max(unit.dmg_red, 0.60)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        count = int(unit.skill_budgets.get("shenyun_5874_revive", 0))
        if count >= 3:
            return
        dead = [
            ally for ally in engine.sides[unit.team_id].units
            if ally.hp <= 0 and ally.summoned_entered and not ally.is_envoy
        ]
        for target in sorted(dead, key=lambda ally: (-ally.base_hp_max, ally.uid))[:2]:
            _grant_revive(engine, unit, target, name="复生·Ⅲ", pct=1.0, effect_tier=3)
            target.vigour = target.vigour_max
            if normalize_attr(target.attr) in {"神幻", "神无极"}:
                _add_status(target, "幻象侵袭", turns=1, timing="hits", source=unit, polarity="buff")
        unit.skill_budgets["shenyun_5874_revive"] = count + 1


@register_race(6017)
class ShenyunMuse6017Handler(SkillHandler):
    """画境成神·缪斯。"""

    CNAME = "画境成神·缪斯"

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if not is_super:
            return
        for ally in _same_column(engine, unit) + [unit]:
            _add_status(
                ally, "百变色彩", turns=1, timing="hits",
                source=unit, polarity="buff",
            )
            ally.dmg_red = min(0.60, ally.dmg_red + 0.20)
            ally.anti_crit_rate = max(ally.anti_crit_rate, 0.60)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super:
            _add_death_revive(unit, "死亡复生·Ⅲ", 1.0, 3)

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if big_round > 3:
            return
        attrs = {normalize_attr(ally.attr) for ally in _same_column(engine, unit) + [unit]}
        if len(attrs) >= 3:
            for ally in _same_column(engine, unit) + [unit]:
                _add_status(ally, "百变色彩", turns=1, timing="hits", source=unit, polarity="buff")
            engine.add_soul(unit.team_id, 4, f"{unit.name}百变色彩")

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        count = int(unit.skill_budgets.get("shenyun_6017_soul", 0))
        if count < 3 and normalize_attr(attacker.attr) in {"神暗", "神火", "神水"}:
            _drain_soul(engine, 1 - unit.team_id, 3, f"{unit.name}逆属性降魂")
            unit.skill_budgets["shenyun_6017_soul"] = count + 1


@register_race(6018)
class ShenyunXiuEr6018Handler(SkillHandler):
    """御空龙皇·修尔。"""

    CNAME = "御空龙皇·修尔"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.add("攻击无视免疫")

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if not targets:
            return
        target = targets[0]
        _add_status(
            target, "疗愈衰减·Ⅳ", value=1.33 * unit.hp_max,
            tier=EffectTier.LINGCHU, polarity="lingchu_neg",
            turns=1, timing="hits", source=unit,
        )
        layers = int(unit.skill_budgets.get(f"shenyun_6018_armor_{target.uid}", 0))
        if layers >= 6:
            target.block_rate = max(0.0, target.block_rate - 0.40)
        else:
            _add_status(
                target, "崩甲", value=0.10 * (layers + 1),
                tier=EffectTier.HIGH, polarity="high_neg",
                turns=1, timing="big_round", source=unit,
            )
            unit.skill_budgets[f"shenyun_6018_armor_{target.uid}"] = layers + 1

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        unit.vigour = unit.vigour_max
        engine.grant_combo(unit, source_id=unit.race_id, generation="legacy", mode="direct")
        _drain_soul(engine, 1 - unit.team_id, 2, f"{unit.name}龙皇降魂")


@register_race(6195)
class ShenyunEnde6195Handler(SkillHandler):
    """不灭末日·恩德。"""

    CNAME = "不灭末日·恩德"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.dmg_red = max(unit.dmg_red, 0.60)
        unit.base_hp_max *= 2.0
        unit.hp_max *= 2.0
        unit.hp *= 2.0
        unit.flags.add("非直接伤害归零")

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        if big_round > 3:
            return
        unit.vigour = min(unit.vigour_max, unit.vigour + 100)
        sacrifice = min(max(0.0, unit.hp - 1.0), unit.base_hp_max * 0.66)
        unit.hp -= sacrifice
        unit.shield_att += sacrifice * 2.0

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        enemies = _enemies(engine, unit)
        if not enemies:
            return
        primary = engine.sides[1 - unit.team_id].default_primary_target(unit) or enemies[0]
        row = [enemy for enemy in enemies if enemy.y == primary.y] or enemies
        for _ in range(4):
            unit.hp = max(1.0, unit.hp - 300_000.0)
            target = min(row, key=lambda enemy: (enemy.hp, enemy.uid))
            _add_status(
                target, "毁灭伤害·Ⅳ", value=unit.atk,
                tier=EffectTier.LINGCHU, polarity="lingchu_neg",
                turns=1, timing="hits", source=unit,
            )
            if unit.shield_att <= 0:
                break


__all__ = [
    "ShenyunJinyu5257Handler",
    "ShenyunUglyDuckling5283Handler",
    "ShenyunAries5430Handler",
    "ShenyunZhuge5440Handler",
    "ShenyunBrahma5539Handler",
    "ShenyunMatchGirl5618Handler",
    "ShenyunAlois5874Handler",
    "ShenyunMuse6017Handler",
    "ShenyunXiuEr6018Handler",
    "ShenyunEnde6195Handler",
]

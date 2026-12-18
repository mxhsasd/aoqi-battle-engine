"""神运 P2 第 622 批专属技能。

本模块落地第 622 批的神运形态：
5235 大天使、5451 无烬、6226 寺、5237 玉麒麟、6360 平安神、
5299 以世、5474 帝释天；6236 图鲁斯的辅助 handler 保留在 core_pets.py。
"""

from __future__ import annotations

from typing import Iterable, List, Optional

from ..damage import strike
from ..models import (
    COUNTER_MAP,
    DamageKind,
    EffectTier,
    ReviveCharge,
    StatusInstance,
    Unit,
    normalize_attr,
)
from ..transform import transform_to
from .registry import SkillHandler, SkillSpec, register_race


def _used_units(side) -> List[Unit]:
    return [
        unit for unit in side.units
        if unit.summoned_entered and not unit.is_envoy
    ]


def _attr_count(units: Iterable[Unit], attrs: set[str]) -> int:
    return sum(1 for unit in units if normalize_attr(unit.attr) in attrs)


def _grant_revive(
    engine,
    source: Unit,
    target: Unit,
    *,
    name: str,
    pct: float,
    effect_tier: int,
) -> None:
    """授予[复生]；目标已死亡时立即按复生公式拉回，否则存为死亡复生层。"""
    if target.hp <= 0:
        healed = target.apply_heal(
            source.base_hp_max * pct,
            is_revive=True,
            revive_tier=EffectTier.HIGH,
            cleanses_no_heal=True,
            revive_source=name,
        )
        if healed > 0:
            engine.log.events.append(f"{target.name}获得[{name}]并复生{healed}")
            return
    target.death_revives.append(
        ReviveCharge(
            name=name,
            pct=pct,
            effect_tier=effect_tier,
            source_base_hp=source.base_hp_max,
            tier=EffectTier.HIGH,
            cleanses_no_heal=True,
            is_death_revive=True,
        )
    )


def _destroy_fixed(engine, source: Unit, target: Unit, amount: float) -> None:
    """固定数值的毁灭伤害；用来源攻击面板换算成 strike 的倍率。"""
    if target is None or not target.alive or amount <= 0:
        return
    attack = max(1.0, source.atk)
    result = strike(
        source,
        target,
        amount / attack * 100.0,
        kind=DamageKind.DESTROY,
        rng=engine.rng,
        defending_side=engine.sides[target.team_id],
    )
    if result.died:
        engine._handle_true_deaths([target])


def _distinct_hit_targets(results, team_id: int) -> set[int]:
    return {
        result.target_uid
        for result in results
        if result.target_uid is not None and result.target_team != team_id
    }


def _add_damage_taken(engine, source: Unit, target: Unit, value: float, turns: int) -> None:
    target.add_status(
        StatusInstance(
            name="受伤提升",
            value=value,
            tier=EffectTier.LINGCHU,
            polarity="lingchu_neg",
            source_unit_id=source.uid,
            source_team_id=source.team_id,
            remaining_turns=turns,
            timing_unit="hits",
            independent=False,
        )
    )


def _unit_by_uid(engine, team_id: int, uid: Optional[int]) -> Optional[Unit]:
    if uid is None:
        return None
    for unit in engine.sides[team_id].units:
        if unit.uid == uid:
            return unit
    return None


def _shield_ii(source: Unit, target: Unit) -> float:
    """[护盾·Ⅱ]：来源60%双防之和的普通护盾。"""
    value = 0.60 * (source.pdef + source.mdef)
    target.shield_bb += value
    return value


def _has_shield(unit: Unit) -> bool:
    return unit.shield_bb > 0 or unit.shield_att > 0 or unit.has_status("护盾") or unit.has_status("护盾·Ⅱ")


def _next_enemy_actor(engine, team_id: int) -> Optional[Unit]:
    enemies = [
        unit for unit in engine.sides[1 - team_id].alive_units()
        if unit.summoned_entered and not unit.is_envoy
    ]
    if not enemies:
        return None
    return min(enemies, key=lambda unit: (unit.full_turn_casts, -unit.speed, unit.slot_order))


def _hero_attrs_at_least(engine, team_id: int, attrs: set[str], count: int = 3) -> bool:
    return _attr_count(_used_units(engine.sides[team_id]), attrs) >= count


@register_race(5235)
class ShenyunAngel5235Handler(SkillHandler):
    """[神运]神熠圣魔·大天使。"""

    CNAME = "神熠圣魔·大天使"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update(
            {
                "免疫初级负面",
                "反弹伤害归零",
                "攻击满气势不增气势",
            }
        )
        unit.no_damage = max(unit.no_damage, 1)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            # 205235 是纯辅助超杀：自身不加伤，只处理复生和全阵加气。
            return SkillSpec(mult_pct=0.0, support_only=True)
        return SkillSpec(mult_pct=100.0, target_mode="front")

    def _grant_two_revives(self, engine, unit: Unit) -> None:
        for target in engine.sides[unit.team_id].min_hp_targets(2, include_dead=True):
            _grant_revive(
                engine,
                unit,
                target,
                name="复生·Ⅱ",
                pct=0.66,
                effect_tier=2,
            )

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if is_super and not unit.skill_budgets.get("shenyun_5235_super_revive"):
            unit.skill_budgets["shenyun_5235_super_revive"] = 1
            self._grant_two_revives(engine, unit)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super:
            for ally in engine.sides[unit.team_id].alive_units():
                ally.vigour = min(130, ally.vigour + 35)
            # 925235:4 [免伤]在超杀后刷新一次。
            unit.no_damage = max(unit.no_damage, 1)

    def on_ally_after_cast(self, engine, unit: Unit, actor: Unit, is_super: bool, results) -> None:
        """305235:2/3：三项属性至少 3 位，且一次攻击命中全部存活敌人时，全阵一次复生。"""
        if engine.hero_skills.get(unit.team_id) != 305235:
            return
        if _attr_count(_used_units(engine.sides[unit.team_id]), {"神光", "神暗", "神无极"}) < 3:
            return
        if unit.skill_budgets.get("shenyun_5235_hero_revive"):
            return
        enemy_side = engine.sides[1 - unit.team_id]
        hit_uids = _distinct_hit_targets(results, actor.team_id)
        if len(hit_uids) <= 1 or len(hit_uids) != len(enemy_side.alive_units()):
            return
        self._grant_two_revives(engine, unit)
        unit.skill_budgets["shenyun_5235_hero_revive"] = 1


@register_race(5451)
class ShenyunWujin5451Handler(SkillHandler):
    """[神运]圣璨玄暝·无烬。"""

    CNAME = "圣璨玄暝·无烬"

    def _add_shield_iii(self, unit: Unit) -> float:
        value = 0.9 * (unit.pdef + unit.mdef)
        unit.shield_att += value
        return value

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update(
            {
                "免疫初级负面",
                "反弹伤害归零",
                "攻击满气势不增气势",
            }
        )
        if not unit.skill_budgets.get("shenyun_5451_shield_layers"):
            unit.skill_budgets["shenyun_5451_shield_layers"] = 1
            self._add_shield_iii(unit)

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        unit.skill_budgets["shenyun_5451_hero_round"] = big_round
        unit.skill_budgets["shenyun_5451_hero_count"] = 0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=100.0, target_mode="multi", target_count=2)
        return SkillSpec(mult_pct=100.0, target_mode="front")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        uses = int(unit.skill_budgets.get("shenyun_5451_super_count", 0))
        if uses >= 3:
            return
        unit.skill_budgets["shenyun_5451_super_count"] = uses + 1
        self._add_shield_iii(unit)
        for target in engine.sides[1 - unit.team_id].min_hp_targets(2):
            _destroy_fixed(engine, unit, target, 250_000.0)

    def on_ally_after_cast(self, engine, unit: Unit, actor: Unit, is_super: bool, results) -> None:
        """305451:2/3：三只神平衡，己阵每次出手后对最低血 1 敌造成 25 万毁灭，每大回合 3 次。"""
        if engine.hero_skills.get(unit.team_id) != 305451:
            return
        if sum(1 for ally in _used_units(engine.sides[unit.team_id])
               if ally.base_role() == "神平衡") < 3:
            return
        current_round = engine.current_big_round
        if unit.skill_budgets.get("shenyun_5451_hero_round") != current_round:
            unit.skill_budgets["shenyun_5451_hero_round"] = current_round
            unit.skill_budgets["shenyun_5451_hero_count"] = 0
        count = int(unit.skill_budgets.get("shenyun_5451_hero_count", 0))
        if count >= 3:
            return
        target = engine.sides[1 - unit.team_id].min_hp_targets(1)
        if target:
            unit.skill_budgets["shenyun_5451_hero_count"] = count + 1
            _destroy_fixed(engine, unit, target[0], 250_000.0)

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if attacker is None or not attacker.alive or getattr(hit_res, "dodged", False):
            return
        was_full = unit.hp + max(0.0, getattr(hit_res, "to_hp", 0.0)) >= unit.hp_max
        # 受击时只挂标；攻击者完整出手后由 runner 统一消费并结算25%双攻。
        # 无烬满血时强化为同档[毁灭伤害·Ⅰ]，其余情况保留[额外伤害·Ⅰ]。
        # 同一攻击者身上已有本来源的档位标记时不再叠加（避免重复结算）。
        if any(
            s.name in ("额外伤害·Ⅰ", "毁灭伤害·Ⅰ")
            and (s.source_unit_id, s.source_team_id) == (unit.uid, unit.team_id)
            for s in attacker.statuses
        ):
            return
        value = 0.25 * max(float(unit.atk), float(unit.patk), float(unit.matk))
        attacker.add_status(
            StatusInstance(
                name="毁灭伤害·Ⅰ" if was_full else "额外伤害·Ⅰ",
                value=value,
                tier=EffectTier.HIGH,
                polarity="high_neg",
                source_unit_id=unit.uid,
                source_team_id=unit.team_id,
                remaining_turns=1,
                timing_unit="hits",
                independent=True,
            ),
            allow_while_dead=False,
        )


@register_race(6226)
class ShenyunBaiqishi6226Handler(SkillHandler):
    """[神运]圣卫白骑士·寺。"""

    CNAME = "圣卫白骑士·寺"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update(
            {
                "免疫初级负面",
                "反弹伤害归零",
                "攻击满气势不增气势",
                "免疫无法行动",
                "免疫气势降低",
                "immune_vigour_down",
                "非直接伤害归零",
            }
        )
        unit.add_status(
            StatusInstance(
                name="隐身",
                tier=EffectTier.HIGH,
                polarity="other",
                remaining_turns=1,
                timing_unit="big_round",
                independent=True,
            )
        )
        side = engine.sides[unit.team_id]
        has_attacker = any(
            ally.base_role() == "神攻" for ally in _used_units(side)
        )
        if not has_attacker:
            unit.patk *= 1.40
            unit.pierce_rate += 1.20
            unit.flags.add("shenyun_6226_no_attacker_boost")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(
            mult_pct=100.0 if is_super else 200.0,
            target_mode="max_fp",
        )

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        for target in targets:
            _add_damage_taken(engine, unit, target, 0.30, 2)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super:
            engine.enqueue_extra_hit(unit, count=2)


@register_race(5237)
class ShenyunQilin5237Handler(SkillHandler):
    """[神运]星芒辰辉·玉麒麟。"""

    CNAME = "星芒辰辉·玉麒麟"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update(
            {
                "免疫初级负面",
                "反弹伤害归零",
                "攻击满气势不增气势",
            }
        )
        if not unit.skill_budgets.get("shenyun_5237_def_boost"):
            unit.skill_budgets["shenyun_5237_def_boost"] = 1
            unit.skill_budgets["shenyun_5237_def_hits"] = 3
            unit.pdef += 200_000.0
            unit.mdef += 200_000.0

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0, target_mode="front")

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        left = int(unit.skill_budgets.get("shenyun_5237_def_hits", 0))
        if left <= 0:
            return
        left -= 1
        unit.skill_budgets["shenyun_5237_def_hits"] = left
        if left <= 0:
            unit.pdef = max(0.0, unit.pdef - 200_000.0)
            unit.mdef = max(0.0, unit.mdef - 200_000.0)

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        if not unit.skill_budgets.get("shenyun_5237_super_shield"):
            unit.skill_budgets["shenyun_5237_super_shield"] = 1
            side = engine.sides[unit.team_id]
            for y in (0, 1, 2):
                target = side.front_alive_in_row(y)
                if target is None:
                    continue
                had_shield = _has_shield(target)
                _shield_ii(unit, target)
                if had_shield:
                    engine.add_soul(unit.team_id, 1, f"{unit.name}护盾·Ⅱ追加通灵之魂")
        # 925237:4：首次超杀后，受击回气改为通灵之魂。
        unit.skill_budgets["shenyun_5237_hit_soul"] = 1

    def on_ally_after_cast(self, engine, unit: Unit, actor: Unit, is_super: bool, results) -> None:
        """305237:2/3：三只神光/神无极时，攻击多目标令出手者获[护盾·Ⅱ]，全阵2次。"""
        if engine.hero_skills.get(unit.team_id) != 305237:
            return
        if not _hero_attrs_at_least(engine, unit.team_id, {"神光", "神无极"}):
            return
        if len(_distinct_hit_targets(results, actor.team_id)) <= 1:
            return
        count = int(unit.skill_budgets.get("shenyun_5237_hero_shields", 0))
        if count >= 2:
            return
        unit.skill_budgets["shenyun_5237_hero_shields"] = count + 1
        _shield_ii(unit, actor)


@register_race(6360)
class ShenyunPinganshen6360Handler(SkillHandler):
    """[神运]圣祝天护·平安神。"""

    CNAME = "圣祝天护·平安神"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update(
            {
                "免疫初级负面",
                "反弹伤害归零",
                "攻击满气势不增气势",
                "非直接伤害归零",
            }
        )
        if not unit.skill_budgets.get("shenyun_6360_hp_boost"):
            unit.skill_budgets["shenyun_6360_hp_boost"] = 1
            unit.base_hp_max *= 2.0
            unit.hp_max *= 2.0
            unit.hp *= 2.0
        unit.dmg_red = max(unit.dmg_red, 0.60)
        unit.skill_budgets["shenyun_6360_peace_power"] = 1

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0, target_mode="front")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super or unit.skill_budgets.get("shenyun_6360_revive_used"):
            return
        unit.skill_budgets["shenyun_6360_revive_used"] = 1
        for target in engine.sides[unit.team_id].min_hp_targets(4, include_dead=True):
            _grant_revive(
                engine,
                unit,
                target,
                name="复生·Ⅲ",
                pct=1.0,
                effect_tier=3,
            )

    def on_full_turn_end(self, engine, unit: Unit, ended_team_id: int) -> None:
        """926360:5：敌阵完整出手后，2名以上己阵死亡时触发平安神力。"""
        if ended_team_id == unit.team_id or not unit.alive:
            return
        if not unit.skill_budgets.get("shenyun_6360_peace_power"):
            return
        side = engine.sides[unit.team_id]
        dead = [
            ally for ally in side.all_roster()
            if ally.summoned_entered and ally.hp <= 0
        ]
        if len(dead) < 2:
            return
        unit.skill_budgets["shenyun_6360_peace_power"] = 0
        for target in engine.rng.sample(dead, 2):
            _grant_revive(
                engine,
                unit,
                target,
                name="复生·Ⅲ",
                pct=1.0,
                effect_tier=3,
            )
        next_enemy = _next_enemy_actor(engine, unit.team_id)
        if next_enemy is not None:
            next_enemy.add_status(
                StatusInstance(
                    name="强力迷惑",
                    tier=EffectTier.HIGH,
                    polarity="high_neg",
                    remaining_turns=1,
                    timing_unit="own_full_turn",
                    independent=True,
                )
            )


@register_race(5299)
class ShenyunYishi5299Handler(SkillHandler):
    """[神运]继承兆示·以世。"""

    CNAME = "继承兆示·以世"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update(
            {
                "免疫初级负面",
                "反弹伤害归零",
                "攻击满气势不增气势",
                "攻击无视免疫",
            }
        )
        unit.immunity = max(unit.immunity, 1)

    def _immune_count(self, engine, unit: Unit) -> int:
        return sum(
            1 for ally in engine.sides[unit.team_id].alive_units()
            if ally.immunity > 0 or ally.has_status("免疫")
        )

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if not is_super:
            return SkillSpec(mult_pct=100.0, target_mode="front")
        mult = 200.0 if self._immune_count(engine, unit) >= 2 else 100.0
        return SkillSpec(mult_pct=mult, target_mode="row")

    def select_targets(self, engine, unit: Unit, is_super: bool, spec: SkillSpec, enemy_side):
        if not is_super:
            primary = enemy_side.default_primary_target(unit)
            return [primary] if primary else []
        primary = enemy_side.default_primary_target(unit)
        if primary is None:
            return []
        row = sorted(
            (target for target in enemy_side.alive_units()
             if target.y == primary.y and not target.has_status("隐身")),
            key=lambda target: (target.x, target.uid),
        )
        if not row:
            return [primary]
        return row[:2]

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super:
            return
        used = int(unit.skill_budgets.get("shenyun_5299_immune_grants", 0))
        if used >= 3:
            return
        unit.skill_budgets["shenyun_5299_immune_grants"] = used + 1
        unit.immunity += 1
        unit.vigour = min(130, unit.vigour + 100)

    def _hero_trigger(self, engine, unit: Unit) -> None:
        if engine.hero_skills.get(unit.team_id) != 305299:
            return
        if not _hero_attrs_at_least(engine, unit.team_id, {"神灵", "神无极"}):
            return
        round_no = int(engine.current_big_round)
        if unit.skill_budgets.get("shenyun_5299_hero_round") == round_no:
            return
        allies = engine.sides[unit.team_id].alive_units()
        if not allies:
            return
        target = min(allies, key=lambda ally: (ally.vigour, -ally.speed, ally.slot_order))
        unit.skill_budgets["shenyun_5299_hero_round"] = round_no
        target.vigour = min(130, target.vigour + 100)

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if getattr(hit_res, "immune", False):
            self._hero_trigger(engine, unit)

    def on_ally_being_hit(self, engine, unit: Unit, attacker: Unit, target: Unit, hit_res, is_super: bool) -> None:
        if getattr(hit_res, "immune", False):
            self._hero_trigger(engine, unit)


@register_race(5474)
class ShenyunDishitian5474Handler(SkillHandler):
    """[神运]星穹圣王·帝释天。"""

    CNAME = "星穹圣王·帝释天"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update(
            {
                "免疫初级负面",
                "反弹伤害归零",
                "攻击满气势不增气势",
            }
        )
        if not unit.skill_budgets.get("shenyun_5474_entry_buff"):
            unit.skill_budgets["shenyun_5474_entry_buff"] = 1
            unit.skill_budgets["shenyun_5474_buff_until"] = int(engine.current_big_round) + 1
            unit._sd5474_hit = unit.hit_rate
            unit._sd5474_pierce = unit.pierce_rate
            unit._sd5474_crit = unit.crit_rate
            unit.hit_rate += 1.20
            unit.pierce_rate += 1.20
            unit.crit_rate += 0.80
            unit.add_status(
                StatusInstance(
                    name="隐身",
                    tier=EffectTier.HIGH,
                    polarity="other",
                    remaining_turns=1,
                    timing_unit="big_round",
                    independent=True,
                )
            )

    def on_big_round_start(self, engine, unit: Unit, big_round: int) -> None:
        until = int(unit.skill_budgets.get("shenyun_5474_buff_until", 0))
        if until and big_round > until:
            unit.skill_budgets.pop("shenyun_5474_buff_until", None)
            unit.hit_rate = getattr(unit, "_sd5474_hit", unit.hit_rate)
            unit.pierce_rate = getattr(unit, "_sd5474_pierce", unit.pierce_rate)
            unit.crit_rate = getattr(unit, "_sd5474_crit", unit.crit_rate)
        orig = getattr(unit, "_sd5474_orig", None)
        if orig is not None and big_round > int(unit.skill_budgets.get("shenyun_5474_transform_until", 0)):
            race_id, name, skill_ids = orig
            transform_to(
                unit, race_id, name=name, skill_ids=skill_ids,
                reason="星穹圣王变身结束", engine=engine,
            )
            delattr(unit, "_sd5474_orig")
            unit.skill_budgets.pop("shenyun_5474_transform_until", None)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0, target_mode="front")

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if targets:
            unit.skill_budgets["shenyun_5474_target_uid"] = targets[0].uid
        if getattr(unit, "_sd5474_orig", None) is None or not targets:
            return
        target = targets[0]
        if target.base_role() in {"神攻", "神平衡"}:
            target_attr = normalize_attr(target.attr)
            for attr, beats in COUNTER_MAP.items():
                if target_attr in beats:
                    unit.attr = attr
                    break
            if not unit.skill_budgets.get("shenyun_5474_dmg_bonus"):
                unit.skill_budgets["shenyun_5474_dmg_bonus"] = 1
                unit.dmg_amp += 0.20

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super:
            count = int(unit.skill_budgets.get("shenyun_5474_transform_count", 0))
            if count < 3 and getattr(unit, "_sd5474_orig", None) is None:
                target = _unit_by_uid(
                    engine, 1 - unit.team_id,
                    unit.skill_budgets.get("shenyun_5474_target_uid"),
                )
                if target is not None:
                    unit.skill_budgets["shenyun_5474_transform_count"] = count + 1
                    unit.skill_budgets["shenyun_5474_transform_until"] = int(engine.current_big_round) + 1
                    unit._sd5474_orig = (unit.race_id, unit.name, dict(unit.skill_ids))
                    transform_to(
                        unit,
                        target.race_id,
                        name=target.name,
                        skill_ids=dict(target.skill_ids),
                        reason="星穹圣王变身",
                        engine=engine,
                    )
                    unit.vigour = min(130, unit.vigour + 100)
                    engine.grant_combo(unit, source_id=unit.uid, mode="direct")
        if getattr(unit, "_sd5474_orig", None) is not None:
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}变身吸魂")
            unit.vigour = unit.vigour_max
        if unit.skill_budgets.pop("shenyun_5474_dmg_bonus", 0):
            unit.dmg_amp = max(0.0, unit.dmg_amp - 0.20)


__all__ = [
    "ShenyunAngel5235Handler",
    "ShenyunWujin5451Handler",
    "ShenyunBaiqishi6226Handler",
    "ShenyunQilin5237Handler",
    "ShenyunPinganshen6360Handler",
    "ShenyunYishi5299Handler",
    "ShenyunDishitian5474Handler",
]

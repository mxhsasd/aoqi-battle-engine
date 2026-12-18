"""神运 P3 第 646 批：5327 唤灵至高·究 / 5275 神谕命绘·女帝。"""

from __future__ import annotations

from typing import List, Optional

from ..models import EffectTier, StatusInstance, Unit, normalize_attr
from ..transform import transform_to
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p16 import _counter_attr, _taunt
from .shenyun_p5 import _add_status, _allies, _enemies


def _cleanse_and_full_heal(unit: Unit, *, source: str = "") -> None:
    """通灵/复生通用：清初级负面、控制与无法回血，然后恢复满血。"""
    unit.statuses = [
        s for s in unit.statuses
        if not (
            s.tier in (EffectTier.LOW, EffectTier.HIGH)
            and (s.polarity or "").endswith("neg")
        )
    ]
    unit.flags.discard("无法回血")
    unit.apply_heal(unit.hp_max, is_revive=True, revive_tier=EffectTier.LINGCHU,
                    cleanses_no_heal=True)


def _next_form(race_id: int, table: dict[int, int]) -> int:
    return table.get(race_id, race_id)


@register_race(5327, 5328, 5329, 5330, 5331, 5332, 5333, 5334, 5335, 5336,
               5339, 5340, 5348, 5349, 5699, 5700, 6709, 6710)
class ShenyunJiu5327Handler(SkillHandler):
    """唤灵至高·究：免疫/克制变属性/克制降魂/神无极减伤加魂/通灵。"""

    CNAME = "唤灵至高·究"

    _NEXT = {
        5327: 5328, 5328: 5329, 5329: 5330, 5330: 5331, 5331: 5332,
        5332: 5333, 5333: 5334, 5334: 5335, 5335: 5336, 5336: 5339,
        5339: 5340, 5340: 5348, 5348: 5349, 5349: 5699, 5699: 5700,
        5700: 6709, 6709: 6710,
    }

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.flags.update({
            "免疫初级负面", "免疫控制", "非直接伤害归零",
            "攻击满气势不增气势",
        })
        unit.skill_budgets.setdefault("jiu5327_combo_uses", 0)
        unit.skill_budgets.setdefault("jiu5327_counter_soul", 0)
        # 受到神无极攻击时减伤 60%：用敌方阵容近似标记，逐次命中的精确判定见
        # on_being_hit 的加魂/日志部分。
        if any(normalize_attr(e.attr) == "神无极" for e in _enemies(engine, unit)):
            unit.flags.add("jiu5327_vs_wuji")
            unit.dmg_red = max(unit.dmg_red, 0.60)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=150.0 if not is_super else 100.0,
                         target_mode="front", target_count=2)

    def select_targets(self, engine, unit: Unit, is_super: bool, spec: SkillSpec,
                       enemy_side) -> List[Unit]:
        primary = enemy_side.default_primary_target(unit)
        if primary is None:
            return []
        if is_super:
            return [primary]
        same_attr = [
            e for e in enemy_side.alive_units()
            if normalize_attr(e.attr) == normalize_attr(primary.attr)
        ]
        if len(same_attr) >= 2:
            same_attr.sort(key=lambda u: (u.y, u.x, u.uid))
            return same_attr[:2]
        return [primary]

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if targets:
            unit.attr = _counter_attr(targets[0].attr)
            engine.log.events.append(f"{unit.name}攻击前变为{unit.attr}")

    def on_after_hit(self, engine, unit: Unit, target: Unit, hit_res, is_super: bool) -> None:
        if getattr(hit_res, "countered", False):
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}克制攻击降魂")
            unit.skill_budgets["jiu5327_counter_soul"] = int(
                unit.skill_budgets.get("jiu5327_counter_soul", 0)
            ) + 1

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if normalize_attr(attacker.attr) != "神无极":
            return
        engine.add_soul(unit.team_id, 2, f"{unit.name}受神无极攻击加魂")
        engine.log.events.append(f"{unit.name}受神无极攻击减伤/加魂")

    def on_ally_after_cast(self, engine, unit: Unit, actor: Unit, is_super: bool) -> None:
        if actor.uid != unit.uid and normalize_attr(actor.attr) == "神无极" and actor.alive:
            engine.add_soul(unit.team_id, 2, f"{unit.name}神无极队友出手加魂")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if is_super:
            return
        if int(unit.skill_budgets.get("jiu5327_combo_uses", 0)) < 2:
            engine.grant_combo(unit, source_id=unit.uid, mode="conditional")
            unit.skill_budgets["jiu5327_combo_uses"] = int(
                unit.skill_budgets.get("jiu5327_combo_uses", 0)
            ) + 1

    def on_resonance(self, engine, unit: Unit) -> None:
        _cleanse_and_full_heal(unit, source="通灵")
        target = _next_form(unit.race_id, self._NEXT)
        if target != unit.race_id:
            transform_to(unit, target, skill_ids=unit.skill_ids, reason="究通灵")
        engine.grant_combo(unit, source_id=unit.uid, mode="resonance")
        engine.log.events.append(f"{unit.name}通灵：满血并立刻出手")


@register_race(5275, 5276, 5277, 5278, 5279, 5280, 5281, 5282, 5294, 5295)
class ShenyunNvdi5275Handler(SkillHandler):
    """神谕命绘·女帝：嘲讽/减伤/额外伤害/通灵。"""

    CNAME = "神谕命绘·女帝"

    _NEXT = {
        5275: 5276, 5276: 5277, 5277: 5278, 5278: 5279, 5279: 5280,
        5280: 5281, 5281: 5282, 5282: 5294, 5294: 5295,
    }

    def on_battle_enter(self, engine, unit: Unit) -> None:
        unit.dmg_red = max(unit.dmg_red, 0.30)
        _taunt(unit, 2)
        _add_status(unit, "免疫", turns=1, timing="hits", source=unit,
                    polarity="buff")
        unit.dmg_red = max(unit.dmg_red, 0.60)
        unit.skill_budgets.setdefault("nvdi5275_immune_soul", 0)

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if not is_super else 100.0,
                         target_mode="front")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        targets = [r.target for r in results if getattr(r, "target", None) is not None]
        for target in targets:
            _add_status(target, "额外伤害·Ⅰ", value=0.25, turns=1,
                        timing="big_round", source=unit, polarity="debuff")
        if is_super:
            _taunt(unit, 3)
            unit.dmg_red = max(unit.dmg_red, 0.60)

    def on_being_hit(self, engine, unit: Unit, attacker: Unit, hit_res, is_super: bool) -> None:
        if getattr(hit_res, "immune", False):
            engine.add_soul(unit.team_id, 3, f"{unit.name}免疫攻击加魂")
            unit.skill_budgets["nvdi5275_immune_soul"] = int(
                unit.skill_budgets.get("nvdi5275_immune_soul", 0)
            ) + 1

    def on_resonance(self, engine, unit: Unit) -> None:
        _cleanse_and_full_heal(unit, source="通灵")
        target = _next_form(unit.race_id, self._NEXT)
        if target != unit.race_id:
            transform_to(unit, target, skill_ids=unit.skill_ids, reason="女帝通灵")
        _add_status(unit, "免疫", turns=1, timing="hits", source=unit,
                    polarity="buff")
        engine.log.events.append(f"{unit.name}通灵：满血、免疫并立刻出手")

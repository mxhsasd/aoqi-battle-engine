"""神运 P0 专属技能：5322 紫晖圣女·菲娜娜 / 6274 璨境星冕·星绛。

这两个 handler 只覆盖当前验收包中缺失的核心语义；更细的星级/形态分支
继续沿用引擎已有的通用规则。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from ..data_loader import lookup_pet_stats
from ..models import EffectTier, StatusInstance, Unit
from ..transform import transform_to
from .registry import SkillHandler, SkillSpec, register_race


_ENTRY_DONE_FLAG = "xingjiang_shenyun_entry_done"


def _grant_entry_passive(unit: Unit) -> None:
    """神运星绛入场自带的一次[不灭隐身]（当前引擎用一次免伤帧表示）。"""
    unit.skill_budgets["bumie_yinshen"] = 1
    unit.no_damage += 1
    unit.flags.add("不灭隐身")


def _cast_vigour(unit: Unit, default: int = 100) -> int:
    """Return the vigour spent by the current cast (set by BattleEngine._execute_cast)."""
    try:
        return int(unit.skill_budgets.get("_cast_vigour_used", default))
    except (TypeError, ValueError):
        return default


def _front_and_last(units: List[Unit]) -> List[Unit]:
    """站位最前/最后各一只；只有一个合法目标时只返回一次。"""
    ordered = sorted(units, key=lambda u: (u.x, u.y, u.uid))
    if not ordered:
        return []
    out = [ordered[0]]
    if ordered[-1] is not ordered[0]:
        out.append(ordered[-1])
    return out


_FORM_STAT_FIELDS = (
    "atk",
    "patk",
    "matk",
    "def_val",
    "pdef",
    "mdef",
    "speed",
    "crit_rate",
    "anti_crit_rate",
    "hit_rate",
    "dodge_rate",
    "pierce_rate",
    "block_rate",
)


def _copy_panel(target: Unit, source: Unit) -> None:
    for name in _FORM_STAT_FIELDS:
        setattr(target, name, getattr(source, name, 0.0))
    target.role = source.role


def _apply_panel(target: Unit, stats: Optional[Dict[str, Any]]) -> None:
    if not stats:
        return
    for name in _FORM_STAT_FIELDS:
        if name in stats:
            setattr(target, name, float(stats[name]))
    if "hp" in stats:
        new_hp = float(stats["hp"])
        ratio = (target.hp / target.hp_max) if target.hp_max > 0 else 1.0
        target.hp_max = new_hp
        target.base_hp_max = new_hp
        target.hp = max(0.0, min(new_hp, new_hp * ratio))


def _snapshot_form(target: Unit) -> Dict[str, Any]:
    return {
        "race_id": target.race_id,
        "name": target.name,
        "skill_ids": dict(target.skill_ids),
        "hp_max": target.hp_max,
        "base_hp_max": target.base_hp_max,
        "hp": target.hp,
        "role": target.role,
        "stats": {name: getattr(target, name, 0.0) for name in _FORM_STAT_FIELDS},
    }


def _restore_form(target: Unit, snapshot: Dict[str, Any]) -> None:
    ratio = (target.hp / target.hp_max) if target.hp_max > 0 else 1.0
    target.race_id = int(snapshot["race_id"])
    target.name = str(snapshot["name"])
    target.skill_ids = dict(snapshot.get("skill_ids", {}))
    target.hp_max = float(snapshot.get("hp_max", target.hp_max))
    target.base_hp_max = float(snapshot.get("base_hp_max", target.hp_max))
    target.hp = max(0.0, min(target.hp_max, target.hp_max * ratio))
    target.role = str(snapshot.get("role", target.role))
    for name, value in snapshot.get("stats", {}).items():
        setattr(target, name, value)


def _add_form_status(
    target: Unit,
    source: Unit,
    status_name: str,
    snapshot: Dict[str, Any],
    *,
    polarity: str,
) -> None:
    target.add_status(
        StatusInstance(
            name=status_name,
            tier=EffectTier.HIGH,
            polarity=polarity,
            source_unit_id=source.uid,
            source_team_id=source.team_id,
            remaining_turns=1,
            timing_unit="own_full_turn",
            independent=True,
            applied_before_cast=True,
            meta={"xingjiang_original": snapshot},
        )
    )


@register_race(5322)
class FeinanaShenyunHandler(SkillHandler):
    """紫晖圣女·菲娜娜（神运）。

    - 205322 超杀：各横排最前敌人 100%；
      本次消耗气势 >=200 时挂[无法复活]（一次攻击）与[疗愈衰减·Ⅳ]；
      >=250 时本次攻击无视[免伤]/[护盾]/[不灭]等保命效果。
    """

    CNAME = "紫晖圣女·菲娜娜"

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=100.0, target_mode="multi", target_count=3)
        return SkillSpec(mult_pct=100.0, target_mode="front")

    def select_targets(self, engine, unit, is_super, spec, enemy_side):
        if not is_super:
            return super().select_targets(engine, unit, is_super, spec, enemy_side)
        enemies = [u for u in enemy_side.alive_units() if not u.has_status("隐身")]
        if not enemies:
            enemies = list(enemy_side.alive_units())
        if not enemies:
            return []
        out: List[Unit] = []
        for y in sorted({u.y for u in enemies}):
            row = [u for u in enemies if u.y == y]
            out.append(min(row, key=lambda t: (t.x, t.uid)))
        return out

    def on_before_cast(self, engine, unit, is_super, targets):
        if not is_super:
            return
        spent = _cast_vigour(unit)
        if spent >= 200:
            for target in targets:
                target.add_status(
                    StatusInstance(
                        name="无法复活",
                        tier=EffectTier.HIGH,
                        polarity="other",
                        source_unit_id=unit.uid,
                        source_team_id=unit.team_id,
                        remaining_turns=1,
                        timing_unit="casts",
                        independent=True,
                        applied_before_cast=True,
                    )
                )
                target.add_status(
                    StatusInstance(
                        name="疗愈衰减",
                        value=1.33,
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_neg",
                        source_unit_id=unit.uid,
                        source_team_id=unit.team_id,
                        source_base_hp=unit.base_hp_max,
                        remaining_turns=None,
                        timing_unit="own_full_turn",
                        independent=True,
                        applied_before_cast=True,
                    )
                )
        if spent >= 250:
            unit.flags.add("无视保命")

    def on_after_cast(self, engine, unit, is_super, results):
        unit.flags.discard("无视保命")
        if not is_super:
            return
        # [无法复活] is explicitly "持续1次攻击"; it belongs to this cast only.
        for side in engine.sides.values():
            for target in side.units:
                target.statuses = [
                    s for s in target.statuses
                    if not (
                        s.name == "无法复活"
                        and s.source_unit_id == unit.uid
                        and s.source_team_id == unit.team_id
                    )
                ]


@register_race(6274)
class XingjiangShenyunHandler(SkillHandler):
    """璨境星冕·星绛（神运）。"""

    CNAME = "璨境星冕·星绛"

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 100.0)

    def on_battle_enter(self, engine, unit):
        # 入场只结算一次。星绛会把排在其后的友方变成神运星绛，而
        # _phase_battle_enter 按当前 race_id 取 handler；没有这道门，被变形
        # 的友方轮到时会再次释放福/祸（是否重复甚至取决于它在队伍中的顺序
        # 与旧面板的极限战斗力）。
        if _ENTRY_DONE_FLAG in unit.flags:
            return
        unit.flags.add(_ENTRY_DONE_FLAG)
        _grant_entry_passive(unit)

        # 多只神运星绛同时上阵时，仅极限战斗力最高的一只释放变身效果。
        allies = list(engine.sides[unit.team_id].alive_units())
        same = [u for u in allies if u.race_id == 6274]
        leader = max(same, key=lambda u: (u.fight_power, u.uid)) if same else unit
        if leader.uid != unit.uid:
            return

        ally_targets = _front_and_last(allies)
        enemy_side = engine.sides[1 - unit.team_id]
        enemy_targets = _front_and_last(list(enemy_side.alive_units()))
        enemy_has_xingjiang = any(u.race_id == 6274 and u.alive for u in enemy_side.units)

        for target in ally_targets:
            if target.race_id == 6274:
                _add_form_status(
                    target,
                    unit,
                    "璨境星象·福",
                    _snapshot_form(target),
                    polarity="other",
                )
                continue
            snapshot = _snapshot_form(target)
            transform_to(
                target,
                6274,
                skill_ids=dict(unit.skill_ids),
                name=unit.name,
                hp_max=unit.hp_max,
                inherit_hp_ratio=True,
                engine=engine,
                reason="璨境星象·福",
            )
            _copy_panel(target, unit)
            _add_form_status(target, unit, "璨境星象·福", snapshot, polarity="other")
            # 友方变身后继承星绛形态的入场被动，并在变身落地时就结算，
            # 不依赖它排在队伍前还是后。标记已结算，轮到它时不再释放
            # 第二轮福/祸；它的旧面板极限战斗力也不再参与选择。
            _grant_entry_passive(target)
            target.flags.add(_ENTRY_DONE_FLAG)

        if not enemy_has_xingjiang:
            for target in enemy_targets:
                if target.race_id == 713:
                    continue
                snapshot = _snapshot_form(target)
                stats = lookup_pet_stats(713, "小天")
                _apply_panel(target, stats)
                transform_to(
                    target,
                    713,
                    name="小天",
                    hp_max=(stats or {}).get("hp"),
                    inherit_hp_ratio=True,
                    engine=engine,
                    reason="璨境星象·祸",
                )
                # 小天没有独立专属技能，清空技能 ID 后走默认攻击规则。
                target.skill_ids.clear()
                _add_form_status(target, unit, "璨境星象·祸", snapshot, polarity="high_neg")

    def on_before_cast(self, engine, unit, is_super, targets):
        if not is_super:
            return
        if "xingjiang_pierce_active" not in unit.flags:
            unit.pierce_rate += 1.20
            unit.flags.add("xingjiang_pierce_active")
        unit.skill_budgets["xingjiang_pierce_turns"] = 2

    def on_big_round_start(self, engine, unit, big_round):
        remaining = int(unit.skill_budgets.get("xingjiang_pierce_turns", 0))
        if remaining <= 0:
            return
        remaining -= 1
        if remaining <= 0:
            unit.skill_budgets.pop("xingjiang_pierce_turns", None)
            if "xingjiang_pierce_active" in unit.flags:
                unit.flags.discard("xingjiang_pierce_active")
                unit.pierce_rate = max(0.0, unit.pierce_rate - 1.20)
        else:
            unit.skill_budgets["xingjiang_pierce_turns"] = remaining

    def on_after_cast(self, engine, unit, is_super, results):
        if not is_super:
            return
        engine.add_soul(1 - unit.team_id, -3, f"{unit.name}超杀降魂")
        if _cast_vigour(unit) >= 250:
            unit.vigour = unit.vigour_max
            engine.grant_combo(unit, source_id=unit.uid, mode="conditional")

    def on_full_turn_end(self, engine, unit, ended_team_id):
        # 福/祸持续 1 回合；在状态计数真正扣减前恢复原形态。
        for side in engine.sides.values():
            for target in side.units:
                expired = []
                for status in target.statuses:
                    snapshot = status.meta.get("xingjiang_original")
                    if not snapshot or status.name not in ("璨境星象·福", "璨境星象·祸"):
                        continue
                    if status.timing_unit != "own_full_turn" or ended_team_id != target.team_id:
                        continue
                    if status.just_applied_this_turn and not status.applied_before_cast:
                        continue
                    if status.remaining_turns is not None and status.remaining_turns <= 1:
                        expired.append(status)
                for status in expired:
                    _restore_form(target, status.meta["xingjiang_original"])
                    target.statuses = [s for s in target.statuses if s is not status]

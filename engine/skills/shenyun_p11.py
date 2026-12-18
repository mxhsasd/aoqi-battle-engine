"""神运 P3 第 631 批：6350/6368/6469。"""

from __future__ import annotations

from typing import List, Optional

from ..models import EffectTier, Unit
from .registry import SkillHandler, SkillSpec, register_race
from .shenyun_p5 import _add_status, _allies, _death_revive, _enemies
from .shenyun_p10 import ShenyunAiling6330Handler


def _front_in_row(engine, unit: Unit) -> Optional[Unit]:
    row = [e for e in _enemies(engine, unit) if e.y == unit.y]
    return min(row, key=lambda e: (e.x, e.uid), default=None)


@register_race(6350)
class ShenyunAiling6350Handler(ShenyunAiling6330Handler):
    """双灵誓约·爱灵：与 6330 同机制的另一形态。"""

    CNAME = "双灵誓约·爱灵"


@register_race(6368)
class ShenyunAtlas6368Handler(SkillHandler):
    """逆风执剑·阿特拉斯。"""

    CNAME = "逆风执剑·阿特拉斯"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        target = next(
            (e for e in _enemies(engine, unit) if e.x == unit.x and e.y == unit.y),
            None,
        )
        if target is not None:
            _add_status(target, "逐风猎印", turns=99, timing="big_round",
                        source=unit, polarity="high_neg")

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if is_super:
            unit.pierce_rate += 1.20
            _add_status(unit, "破击提升", turns=2, timing="big_round",
                        source=unit, polarity="buff")
        if not targets:
            return
        target = targets[0]
        if "神盾" in (target.role or "") or "神盾" in (target.name or ""):
            unit.dmg_amp += 0.20
            unit.pierce_rate += 1.20
            unit.flags.add("无视保命")
            _add_status(target, "变身封印", turns=1, timing="big_round",
                        source=unit, polarity="high_neg")

    def on_after_cast(self, engine, unit: Unit, is_super: bool, results) -> None:
        if not is_super or int(unit.skill_budgets.get("shenyun_6368_no_damage", 0)):
            return
        if int(unit.skill_budgets.get("_cast_vigour_used", 0)) >= 200:
            unit.no_damage += 2
            unit.skill_budgets["shenyun_6368_no_damage"] = 1

    def on_ally_after_cast(self, engine, unit: Unit, actor: Unit, is_super: bool, results) -> None:
        # [逐风猎印] 的持有者在获得连携时，使己阵神运神攻阿特拉斯回气 50；
        # 该状态挂在敌阵，无法从己方 hook 观察，按同名被动触发近似处理。
        if "阿特拉斯" in unit.name and "神攻" in (unit.role or ""):
            unit.vigour = min(unit.vigour_max, unit.vigour + 50)


@register_race(6469)
class ShenyunBlade6469Handler(SkillHandler):
    """影矢黑骑士·布莱德。"""

    CNAME = "影矢黑骑士·布莱德"

    def on_battle_enter(self, engine, unit: Unit) -> None:
        _death_revive(unit, 1.33, 4)
        target = _front_in_row(engine, unit)
        if target is not None:
            row = sorted(
                [e for e in _enemies(engine, unit) if e.y == target.y],
                key=lambda e: (e.x, e.uid),
            )
            if row:
                _add_status(row[-1], "黑暗侵蚀", turns=99, timing="big_round",
                            source=unit, polarity="high_neg")

    def get_skill_spec(self, engine, unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0 if is_super else 200.0)

    def select_targets(self, engine, unit: Unit, is_super: bool, spec: SkillSpec, enemy_side):
        if not is_super:
            return super().select_targets(engine, unit, is_super, spec, enemy_side)
        primary = enemy_side.default_primary_target(unit)
        if primary is None:
            return []
        row = sorted(
            [e for e in enemy_side.alive_units() if e.y == primary.y],
            key=lambda e: (e.x, e.uid),
        )
        stealth = [e for e in row if e.has_status("隐身")]
        return [stealth[-1] if stealth else row[-1]] if row else []

    def on_before_cast(self, engine, unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if not is_super:
            return
        unit.dmg_amp += 0.60
        unit.dmg_red = min(0.90, unit.dmg_red + 0.60)
        _add_status(unit, "黑暗加护", turns=1, timing="big_round",
                    source=unit, polarity="buff")

    def on_after_hit(self, engine, unit: Unit, target: Unit, hit_res, is_super: bool) -> None:
        if not target.has_status("黑暗侵蚀") or target.alive:
            return
        target.statuses = [s for s in target.statuses if s.name != "黑暗侵蚀"]
        allies = _allies(engine, unit)
        same_col = [a for a in allies if a.x == target.x]
        receiver = (same_col or allies)
        if receiver:
            victim = min(receiver, key=lambda a: (a.hp / max(1.0, a.hp_max), a.uid))
            _add_status(victim, "毁灭伤害·Ⅳ", value=unit.atk,
                        turns=1, timing="hits", source=unit, polarity="high_neg")
            _add_status(victim, "黑暗侵蚀", turns=99, timing="big_round",
                        source=unit, polarity="high_neg")


__all__ = [
    "ShenyunAiling6350Handler",
    "ShenyunAtlas6368Handler",
    "ShenyunBlade6469Handler",
]

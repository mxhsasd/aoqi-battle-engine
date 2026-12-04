from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .models import Unit


@dataclass
class Side:
    """3x3 九宫格阵营（坐标 x=0..2 前排到后排，y=0..2 上中下横排）"""
    team_id: int
    name: str
    units: List[Unit] = field(default_factory=list)
    dodge_spirit: float = 0.0  # [闪避灵力] 阵营共享
    team_immunity: int = 0     # 阵营共享免疫次数（如[圣魔护佑]）
    target_rule: str = "front_row"  # front_row | mirror_column

    def decay_dodge_spirit_on_turn_start(self) -> float:
        """BWIKI: 己阵完整回合开始前，扣除 max(400, 当前50%) 的闪避灵力"""
        if self.dodge_spirit <= 0:
            return 0.0
        cost = max(400.0, self.dodge_spirit * 0.5)
        actual = min(self.dodge_spirit, cost)
        self.dodge_spirit = max(0.0, self.dodge_spirit - actual)
        return actual

    def alive_units(
        self,
        *,
        include_phantom: bool = False,
        include_spirit: bool = False,
        include_envoy: bool = False,
    ) -> List[Unit]:
        out = []
        for u in self.units:
            if not u.summoned_entered:
                continue
            if u.is_envoy and not include_envoy:
                continue
            if u.race_id == 7356:
                if include_spirit and not u.is_phantom:
                    out.append(u)
                continue
            if u.hp <= 0:
                continue
            if not include_phantom and u.is_phantom:
                continue
            out.append(u)
        return out

    def hidden_contracts(self) -> List[Unit]:
        """R55: 尚未召唤入场但处于隐藏占位状态的契约兽"""
        return [
            u for u in self.units
            if u.is_contract and not u.summoned_entered and not u.unentered_dead and u.hp > 0
        ]

    def all_roster(
        self,
        *,
        include_phantom: bool = False,
        include_spirit: bool = False,
        include_envoy: bool = False,
    ) -> List[Unit]:
        out = []
        for u in self.units:
            if u.is_envoy and not include_envoy:
                continue
            if not include_phantom and u.is_phantom:
                continue
            if u.race_id == 7356 and not include_spirit:
                continue
            out.append(u)
        return out

    def unit_at(self, x: int, y: int) -> Optional[Unit]:
        for u in self.alive_units(include_phantom=False):
            if u.x == x and u.y == y:
                return u
        return None

    def action_sequence(self, *, include_dead: bool = False) -> List[Unit]:
        roster = self.all_roster() if include_dead else self.alive_units()
        return sorted((u for u in roster if u.summoned_entered), key=lambda u: (u.x, u.y, u.uid))

    def front_alive_in_row(self, y: int, *, exclude_hidden: bool = True) -> Optional[Unit]:
        cands = [
            u for u in self.alive_units()
            if u.y == y and (not exclude_hidden or not u.has_status("隐身"))
        ]
        if not cands:
            return None
        return sorted(cands, key=lambda u: (u.x, u.uid))[0]

    def default_primary_target(self, attacker: Unit) -> Optional[Unit]:
        """Use the selected targeting assumption, then fall back to the front-row rule."""
        if self.target_rule == "mirror_column":
            same_column = [
                u for u in self.alive_units()
                if u.x == attacker.x and not u.has_status("隐身")
            ]
            if same_column:
                return min(same_column, key=lambda u: (u.y != attacker.y, abs(u.y - attacker.y), u.y, u.uid))
        t = self.front_alive_in_row(attacker.y)
        if t:
            return t
        for y in (0, 1, 2):
            t = self.front_alive_in_row(y)
            if t:
                return t
        t = self.front_alive_in_row(attacker.y, exclude_hidden=False)
        if t:
            return t
        for y in (0, 1, 2):
            t = self.front_alive_in_row(y, exclude_hidden=False)
            if t:
                return t
        return None

    def max_fp_target(self) -> Optional[Unit]:
        cands = [u for u in self.alive_units() if not u.has_status("隐身")]
        if not cands:
            cands = self.alive_units()
        return max(cands, key=lambda u: (u.fight_power, -u.x, -u.y)) if cands else None

    def min_hp_targets(self, count: int = 1, *, include_dead: bool = False) -> List[Unit]:
        pool = self.all_roster() if include_dead else self.alive_units()
        pool = [u for u in pool if u.summoned_entered]
        pool.sort(key=lambda u: (u.hp, u.y, u.x))
        return pool[:count]


def select_adjacent(
    side: Side,
    primary: Unit,
    count: int = 2,
    rng: Optional[random.Random] = None,
) -> List[Unit]:
    """R10/R29: 上下左右 4 邻格（不含斜角）随机选最多 count 位"""
    coords = [
        (primary.x - 1, primary.y),
        (primary.x + 1, primary.y),
        (primary.x, primary.y - 1),
        (primary.x, primary.y + 1),
    ]
    cands: List[Unit] = []
    for nx, ny in coords:
        if 0 <= nx < 3 and 0 <= ny < 3:
            u = side.unit_at(nx, ny)
            if u and u.uid != primary.uid and not u.has_status("隐身"):
                cands.append(u)
    if len(cands) <= count:
        return cands
    if rng:
        return rng.sample(cands, count)
    return cands[:count]


def redirect_targets(
    defending_side: Side,
    raw_targets: List[Unit],
    *,
    ignore_focus: bool = False,
) -> List[Unit]:
    """
    R30/R47: 命中重定向（有嘲讽时集中失效；全阵同时仅 1 个集中，后顶前）。
    返回实际承伤目标列表（保留重复次数以供保护者多次承伤或均分倍率合并计算）。
    """
    if ignore_focus or not raw_targets:
        return list(raw_targets)

    alive = defending_side.alive_units()
    taunters = [u for u in alive if u.taunt]
    if taunters:
        taunter = min(taunters, key=lambda u: (u.y, u.x, u.uid))
        return [taunter for _ in raw_targets]

    focus_holders = [u for u in alive if u.focus]
    if not focus_holders:
        return list(raw_targets)

    # 后顶前 (R47)
    holder = max(focus_holders, key=lambda u: u.focus_order)
    out: List[Unit] = []
    for tgt in raw_targets:
        if tgt.uid == holder.uid:
            out.append(tgt)
            continue
        if holder.focus == "集中·全体":
            out.append(holder)
        elif holder.focus == "集中·横向" and tgt.y == holder.y:
            out.append(holder)
        elif holder.focus == "集中·纵向" and tgt.x == holder.x:
            out.append(holder)
        else:
            out.append(tgt)
    return out

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple


@dataclass(frozen=True)
class ResonanceRule:
    name: str
    pbid: int
    threshold: int
    times: Optional[int] = None
    shield_pct: float = 0.30
    death_revive_pct: float = 0.20
    extra_action: bool = True
    cleanse_decay: bool = True
    # 官方战报实证：220486 昆吾首次通灵在「己阵首个完整回合结束后」即触发，
    # 三场战报首个触发点魂值分别 5/6/10（均 < mp=14），故首通灵按「本队回合结束且魂>0」判定；
    # 后续通灵仍按 threshold 累计。
    first_free: bool = False


RESONANCE_RULES: Dict[int, ResonanceRule] = {
    220486: ResonanceRule("创始开初·昆吾", 220486, threshold=14, first_free=True),
    220489: ResonanceRule("造化凝时·弥娅", 220489, threshold=16),
    220459: ResonanceRule("圣佑御魂·暗黑", 220459, threshold=12),
    220471: ResonanceRule("无上绝武·无敌", 220471, threshold=12),
    220482: ResonanceRule("万灵圣冕·究", 220482, threshold=14),
    220483: ResonanceRule("万灵神冕·究", 220483, threshold=14),
    220485: ResonanceRule("日月临曦·诺雅", 220485, threshold=14),
    220469: ResonanceRule("蛇心之缚·瑟柏娜", 220469, threshold=12),
    220467: ResonanceRule("危情时刻·昆仑", 220467, threshold=12),
    220475: ResonanceRule("神预天命·女帝", 220475, threshold=12),
    220480: ResonanceRule("封魔镇魄·黛安娜", 220480, threshold=14),
}


def get_resonance_rule(pbid: int, name: str = "现代通灵师", threshold: int = 12) -> ResonanceRule:
    if pbid in RESONANCE_RULES:
        return RESONANCE_RULES[pbid]
    return ResonanceRule(name=name, pbid=pbid, threshold=threshold)


@dataclass
class SoulState:
    """
    通灵之魂状态机（对齐 R48-R53 战报实锤口径）：
      - checkpoint: after_action_full（完整回合所有后置效果/降魂全部结算完毕后才检查）
      - overflow: reset_zero（超门槛触发后全部清零）
      - hp_base: base_max + floor（20% 复活按纯背包血量向下取整）
      - first_death: true_death_only（死亡复生原地复活不给魂，真死归0才给+2）
      - priority: alternate_opponent_first（双方同时满魂，上完整回合的对方先通灵）
    """
    team_id: int
    rule: ResonanceRule
    points: int = 0
    triggered: int = 0
    sealed_enemy_turns: int = 0  # 如 [命运渺远] 封禁通灵回合数
    owner_uid: Optional[int] = None
    counter_mult_acc: float = 0.0
    log: List[str] = field(default_factory=list)
    force_trigger_pending: int = 0

    def add(self, delta: int, reason: str = "") -> int:
        old = self.points
        self.points = max(0, self.points + delta)
        if delta != 0:
            self.log.append(f"T{self.team_id} 魂 {old}->{self.points} ({delta:+d}: {reason})")
        return self.points

    def can_trigger(self, own_turn: bool = True) -> bool:
        if self.rule.times is not None and self.triggered >= self.rule.times:
            return False
        if self.sealed_enemy_turns > 0 and self.force_trigger_pending <= 0:
            return False
        if self.force_trigger_pending > 0:
            return True
        # 首通灵特例（昆吾）：己阵本回合结束后魂>0 即触发
        if self.rule.first_free and self.triggered == 0 and self.points > 0 and own_turn:
            return True
        return self.points >= self.rule.threshold

    def consume_for_trigger(self) -> int:
        old = self.points
        self.points = 0  # R53: 超门槛触发后全部清零
        self.force_trigger_pending = max(0, self.force_trigger_pending - 1)
        self.triggered += 1
        self.log.append(f"T{self.team_id} 触发通灵[{self.rule.name}] 魂 {old}->0 (第{self.triggered}次)")
        return old

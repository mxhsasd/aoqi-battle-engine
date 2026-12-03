from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class EliteProfile:
    """挑战关卡[精英特征]配置"""
    atk: float = 1_250_000.0
    def_val: float = 600_000.0
    crit_rate: float = 2.25
    anti_crit_rate: float = 1.59
    resist_point: float = 550.0
    end_of_round_extra_turns: int = 3
    attack_target_count: int = 2
    attack_mult_pct: float = 400.0
    pierce_rate: Optional[float] = None
    transformed_attack_floor: bool = False
    max_damage_per_full_turn: float = 45_000_000.0


DEFAULT_ELITE_ATK = 1_250_000.0
SHURE_ELITE_ATK = 1_723_791.0
# Replays 9/10: 3 blocks in 19 second-action hits on the 190% block tank.
SHURE_ELITE_PIERCE_RATE = 1.90 - 3.0 / 19.0


@dataclass(frozen=True)
class ChallengeRule:
    """通用挑战关卡规则插件"""
    name: str
    max_big_rounds: Optional[int] = None
    lingchu_only: bool = False
    elite_profile: Optional[EliteProfile] = None
    elite_uid: int = 1
    elite_before_cast_vigour_reserve: bool = False
    elite_after_cast_heal_lowest2: float = 0.0
    elite_transform_on_player_turn_end: bool = False
    elite_combo_on_diff_role: bool = False


def make_standard_elite_challenge(name: str = "elite_3r", max_big_rounds: int = 3) -> ChallengeRule:
    """标准3回合精英挑战（大回合计时·3 + 精英特征 + 4500万单完整回合承伤上限）"""
    return ChallengeRule(
        name=name,
        max_big_rounds=max_big_rounds,
        lingchu_only=True,
        elite_profile=EliteProfile(),
    )


def make_screenshot_transform_challenge(elite_atk: float = DEFAULT_ELITE_ATK,
                                       elite_pierce_rate: Optional[float] = None,
                                       transformed_attack_floor: bool = False) -> ChallengeRule:
    """截图4联规则挑战：3回合计时 + 精英特征 + 回气储备 + 低血回400万 + 回合末变身 + 异职业连携"""
    return ChallengeRule(
        name="screenshot_transform_challenge",
        max_big_rounds=3,
        lingchu_only=True,
        elite_profile=EliteProfile(atk=elite_atk, pierce_rate=elite_pierce_rate,
                                   transformed_attack_floor=transformed_attack_floor),
        elite_before_cast_vigour_reserve=True,
        elite_after_cast_heal_lowest2=4_000_000.0,
        elite_transform_on_player_turn_end=True,
        elite_combo_on_diff_role=True,
    )

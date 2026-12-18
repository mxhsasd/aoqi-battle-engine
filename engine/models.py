from __future__ import annotations

import math
import weakref
from dataclasses import dataclass, field
from enum import Enum, IntEnum
from typing import Any, Dict, List, Optional


class EffectTier(IntEnum):
    """效果/状态代码代际等级（R05/R06：高级覆盖低级）"""
    LOW = 1       # 早期禁复活/无法回血（如修尔）
    MID = 2       # 星际时代无法回血
    HIGH = 3      # 神运级：高级复活、现代复生、高级负面
    LINGCHU = 4   # 灵初级：疗愈衰减、灵初负面/正面、灵盾


class DamageKind(str, Enum):
    ATTACK = "attack"
    FIXED = "fixed"
    DESTROY = "destroy"
    DOT = "dot"
    REFLECT = "reflect"


ATTR_CODE_TO_NAME: Dict[str, str] = {
    "21": "神草",
    "22": "神水",
    "23": "神火",
    "24": "神暗",
    "25": "神光",
    "26": "神灵",
    "27": "神无极",
    "28": "神幻",
}

COUNTER_MAP: Dict[str, set[str]] = {
    "神水": {"神火"},
    "神火": {"神草", "神灵"},
    "神草": {"神水"},
    "神光": {"神暗", "神幻"},
    "神暗": {"神光", "神幻"},
    "神灵": {"神光", "神暗"},
    "神幻": {"神灵", "神火"},
    "神无极": set(),
}


def normalize_attr(attr: str) -> str:
    s = str(attr or "").strip()
    return ATTR_CODE_TO_NAME.get(s, s)


def check_attr_relation(att_attr: str, tgt_attr: str) -> tuple[bool, bool]:
    """返回 (countered, weak)：克制1.5x / 弱效0.5x，神光神暗互克，神无极互不克制"""
    a = normalize_attr(att_attr)
    t = normalize_attr(tgt_attr)
    if not a or not t or a == "神无极" or t == "神无极":
        return (False, False)
    if t in COUNTER_MAP.get(a, set()):
        return (True, False)
    if a in COUNTER_MAP.get(t, set()):
        return (False, True)
    return (False, False)


@dataclass
class StatusInstance:
    """单位身上的状态实例"""
    name: str
    value: float = 0.0
    stacks: int = 1
    tier: EffectTier = EffectTier.LINGCHU
    polarity: str = "other"  # lingchu_pos | lingchu_neg | high_neg | ctrl | low_neg | other
    source_unit_id: Optional[int] = None
    source_base_hp: float = 0.0
    remaining_turns: Optional[int] = None  # None 表示永久或按次数消耗
    timing_unit: str = "own_full_turn"     # own_full_turn | enemy_full_turn | big_round | hits | casts
    independent: bool = True               # R12: 独立计时不刷新旧层
    applied_before_cast: bool = False      # R68: 出手前获得本完整回合末扣1，出手后本回合不扣
    just_applied_this_turn: bool = False
    refresh_on_reapply: bool = False       # R36/R37: 同源再次施加刷新持续时间不叠加
    meta: Dict[str, Any] = field(default_factory=dict)
    source_team_id: Optional[int] = None  # Paired with source_unit_id; appended for positional compatibility.


@dataclass
class ReviveCharge:
    """复活/死亡复生储备"""
    name: str
    pct: float = 1.0                       # 如 1.0=100%, 0.5=50%
    effect_tier: Optional[int] = None      # 若为分级复生（Ⅰ=1,Ⅱ=2,Ⅲ=3），按 round(base * tier / 3)
    source_base_hp: float = 0.0
    tier: EffectTier = EffectTier.HIGH
    cleanses_no_heal: bool = True
    is_death_revive: bool = True


@dataclass
class ComboToken:
    """连携机会"""
    source_id: int
    generation: str = "lingchu"  # lingchu | legacy
    mode: str = "conditional"    # direct | conditional | chain
    triggered_by_action: int = 0
    contract_uid: Optional[int] = None  # 本次连携临时借用的同阵契约形态
    pre_turn: bool = False       # 完整回合开始前就已持有（如大回合开始获得的[连携]）


@dataclass
class Unit:
    """参战精灵实体"""
    uid: int
    race_id: int
    name: str
    team_id: int
    x: int
    y: int
    attr: str = "27"
    speed: float = 0.0
    fight_power: float = 0.0
    is_contract: bool = False
    is_envoy: bool = False
    envoy_owner_uid: Optional[int] = None
    is_phantom: bool = False
    is_elite: bool = False
    role: str = ""
    gender: str = ""  # "female" / "male" / ""（无来源时留空）
    pr_damage_cap: float = 0.0
    pr_damage_taken: float = 0.0
    big_round_mult_taken: float = 0.0  # 英雄技307616：本大回合受到的攻击/毁灭伤害倍率合计(%)
    xueguan_pool: float = 0.0  # 英雄技307605：[血冠灵力]池（上限1200，每大回合开始重置）
    has_summon_on_cast_starwheel: bool = False  # R54: 出手召唤星轮
    summoned_entered: bool = True               # 契约兽开局是否已入场
    unentered_dead: bool = False                # R55: 未入场前即被特判置死，无法再召唤

    # 生命与护盾（R24/R51/R66：严格区分纯背包基础血量与局内上限）
    base_hp_max: float = 1_000_000.0
    hp_max: float = 1_000_000.0
    hp: float = 1_000_000.0
    shield_att: float = 0.0   # 灵盾（最高级额外血量，不改上限）
    shield_bb: float = 0.0    # 普通护盾（被毁灭伤害穿透）

    # 攻防面板
    atk: float = 100_000.0    # 双攻最大值
    def_val: float = 0.0
    patk: float = 0.0         # 超物攻
    pdef: float = 0.0         # 超物防
    matk: float = 0.0         # 超魔攻
    mdef: float = 0.0         # 超魔防
    vigour: int = 130
    vigour_max: int = 100     # 100即可释放超杀
    vigour_reserve: int = 0   # R31: 回气储备

    # 特殊属性（百分比小数，如 0.80 = 80%）
    crit_rate: float = 0.35
    anti_crit_rate: float = 0.20
    crit_mult: float = 2.0    # BWIKI 战斗百科：暴击伤害翻倍
    dodge_rate: float = 0.15
    hit_rate: float = 0.15
    block_rate: float = 0.0   # 传统格挡率
    block_point: float = 0.0  # [格挡之力]
    resist_point: float = 264.0
    resist_base: float = 264.0
    enhance_point: float = 220.0
    base_crit_rate: Optional[float] = None
    base_anti_crit_rate: Optional[float] = None
    base_block_rate: Optional[float] = None
    from_replay: bool = False
    badge_experiment_mode: str = "off"  # off | body | total; only settled-before-shield experiment
    badge_attack_rate: float = 0.0
    badge_defense_rate: float = 0.0
    star_shilu_boost: float = 0.0  # 显式固定测试值，不假定服务器随机分布
    star_guard_rate: float = 0.0
    star_guard_mode: str = "off"  # off | hp_only | pre_shield | settled_before_shield；实验乘区
    qiguan_level: int = 0  # 显式气贯星河等级；0为未配置，不能由初始气势猜测

    # 伤害乘区与减免（BWIKI上限：增伤/受提 150%，减伤/伤降 60%）
    atk_boost: float = 0.0
    atk_cut: float = 0.0
    dmg_red: float = 0.0
    trial_damage_red: float = 0.0   # Official trial star/badge reduction pool
    dmg_amp: float = 0.0
    soul_awake_boost: float = 0.0   # 元魂觉醒增伤
    hero_atk_boost: bool = False    # 超级英雄技：自身区独立 ×1.25
    hero_dmg_red: bool = False      # 超级英雄技：目标区独立 ×0.80
    enhanced_dmg_red: bool = False  # [强化受伤降低]：同时减免毁灭伤害
    full_boost: float = 0.0         # [全伤提升·N]
    flat_reduce: float = 0.0        # [固伤降低·N]
    flat_boost: float = 0.0         # [固伤提升·N]
    pierce_rate: float = 0.0
    pierce_flat: float = 0.0

    # 硬免与保护
    immunity: int = 0               # [免疫] 剩余受击次数
    no_damage: int = 0              # [免伤] 剩余受击次数
    undying_charges: int = 0        # [不灭]：受到致命攻击伤害时保留1点的剩余次数
    focus: Optional[str] = None     # 集中·全体 | 集中·横向 | 集中·纵向
    focus_order: int = 0            # R47: 后顶前排序戳
    focus_enemy_pr_left: Optional[int] = None  # 按敌阵完整回合持续的集中倒计时
    taunt: bool = False

    # 状态、复活与资源预算
    death_revives: List[ReviveCharge] = field(default_factory=list)
    statuses: List[StatusInstance] = field(default_factory=list)
    skill_budgets: Dict[str, int] = field(default_factory=dict)
    first_death_paid: bool = False
    combo_ready: List[ComboToken] = field(default_factory=list)
    combo_reserve: int = 0
    big_round_casts: int = 0
    full_turn_casts: int = 0
    transformed_from: Optional[int] = None
    entry_snapshot: Dict[str, Any] = field(default_factory=dict)
    flags: set[str] = field(default_factory=set)
    skill_ids: Dict[str, int] = field(default_factory=dict)  # normal / super / hero / destiny / soul
    initial_buff_ids: List[int] = field(default_factory=list)  # replay cts[].bfs; raw IDs, effects resolved separately
    focus_full_turns_left: Optional[int] = None
    focus_full_turn_team_id: Optional[int] = None

    @property
    def alive(self) -> bool:
        if self.race_id == 7356:
            return not self.is_phantom
        return self.hp > 0 and not self.is_phantom

    @property
    def slot_order(self) -> tuple[int, int, int]:
        """站位 1-9 顺位：从上到下(y=0..2)、从前到后(x=0..2)"""
        return (self.y, self.x, self.uid)

    def base_role(self) -> str:
        """提取基础职业：神攻 / 神盾 / 神速 / 神平衡"""
        if self.race_id == 7356:
            return ""
        for r in ("神攻", "神盾", "神速", "神平衡"):
            if r in (self.role or ""):
                return r
        return ""

    def effective_atk_and_def(self, target: "Unit", attack_type: Optional[str] = None) -> tuple[float, float]:
        """基础区双攻/双防匹配：优先按 patk>=matk 区分超物攻/超魔攻，否则回退 atk/def_val"""
        if attack_type not in (None, "physical", "magical"):
            raise ValueError("attack_type 必须为 physical、magical 或 None")
        def reduce_for_armour_break(value: float) -> float:
            layers = min(6, target.status_stacks("崩甲"))
            return value * (1.0 - 0.10 * layers)

        if attack_type is not None:
            # 未提供细分面板时保留旧的聚合面板；有细分面板时0也是有效值。
            detailed_atk = self.patk != 0 or self.matk != 0
            detailed_def = target.pdef != 0 or target.mdef != 0
            a = self.patk if attack_type == "physical" else self.matk
            d = target.pdef if attack_type == "physical" else target.mdef
            defense = d if detailed_def else target.def_val
            return (a if detailed_atk else self.atk, reduce_for_armour_break(defense))
        if self.patk > 0 or self.matk > 0:
            if self.patk >= self.matk:
                defense = target.pdef if target.pdef > 0 else target.def_val
                return self.patk, reduce_for_armour_break(defense)
            defense = target.mdef if target.mdef > 0 else target.def_val
            return self.matk, reduce_for_armour_break(defense)
        return self.atk, reduce_for_armour_break(target.def_val)

    def is_lingchu(self) -> bool:
        return "[灵初]" in self.name or "灵初被动" in self.flags

    def is_action_locked(self) -> bool:
        return any(
            s.name in ("灵力枷锁", "暗影枷锁", "魔气枷锁", "强力枷锁", "眩晕", "无法行动")
            for s in self.statuses
        )

    def is_super_sealed(self) -> bool:
        return any(s.name == "超杀封印" for s in self.statuses)

    def has_status(self, name: str) -> bool:
        return any(s.name == name for s in self.statuses)

    def status_stacks(self, name: str) -> int:
        return sum(s.stacks for s in self.statuses if s.name == name)

    def get_crit_charge(self) -> float:
        """R33/R34: 同一完整出手多个[暴击蓄力]仅取数值最高者"""
        charges = [s.value for s in self.statuses if s.name == "暴击蓄力"]
        return max(charges) if charges else 0.0

    def get_crit_fatigue(self) -> float:
        fatigues = [s.value for s in self.statuses if s.name == "暴击乏力"]
        return max(fatigues) if fatigues else 0.0

    def get_total_full_boost(self) -> float:
        return self.full_boost + sum(s.value * s.stacks for s in self.statuses if s.name == "全伤提升")

    def get_total_flat_reduce(self) -> float:
        return self.flat_reduce + sum(s.value * s.stacks for s in self.statuses if s.name == "固伤降低")

    def get_total_flat_boost(self) -> float:
        return self.flat_boost + sum(s.value * s.stacks for s in self.statuses if s.name == "固伤提升")

    def get_total_atk_boost(self) -> float:
        return self.atk_boost + sum(s.value * s.stacks for s in self.statuses if s.name == "伤害提升")

    def get_total_atk_cut(self) -> float:
        return self.atk_cut + sum(s.value * s.stacks for s in self.statuses if s.name == "伤害降低")

    def get_total_dmg_red(self) -> float:
        return self.dmg_red + sum(s.value * s.stacks for s in self.statuses if s.name == "受伤降低")

    def get_total_dmg_amp(self) -> float:
        return self.dmg_amp + sum(s.value * s.stacks for s in self.statuses if s.name == "受伤提升")

    def get_anti_crit_boost(self) -> float:
        return sum(s.value * s.stacks for s in self.statuses if s.name == "防暴提升")

    def get_crit_mult_bonus(self) -> float:
        """[暴伤提升·{X}%]：造成的暴击伤害倍率提升"""
        return sum(s.value * s.stacks for s in self.statuses if s.name == "暴伤提升")

    def get_solid_defense(self) -> float:
        """[坚固防御·{X}]：受到的攻击伤害降低 {X} 万点"""
        return sum(s.value * s.stacks * 10_000.0 for s in self.statuses if s.name == "坚固防御")

    def get_battle_intent_bonus(self) -> float:
        """[战意激增·{X}%]：下1次攻击提升 {X}% 攻击伤害倍率"""
        return sum(s.value * s.stacks for s in self.statuses if s.name == "战意激增")

    def get_wide_strike_bonus(self) -> int:
        """[广域打击·{X}]：群体攻击时攻击目标数量增加 {X}"""
        return sum(int(s.value) * s.stacks for s in self.statuses if s.name == "广域打击")

    def get_elemental_activation(self) -> tuple[float, float]:
        """[元素活化]：伤害提升10%，受伤减少10%"""
        if self.has_status("元素活化"):
            return (0.10, 0.10)
        return (0.0, 0.0)

    def reset_resist_for_big_round(self) -> None:
        """BWIKI词条百科：每个大回合开始时抵抗之力恢复至基础值"""
        self.resist_point = self.resist_base

    def add_status(
        self,
        status: StatusInstance,
        *,
        resist_cost: float = 0.0,
        enhance_cost: float = 0.0,
        allow_while_dead: bool = False,
    ) -> bool:
        """挂载状态，处理死亡拦截、免疫等级、抵抗之力与强化之力消耗"""
        if self.hp <= 0 and not allow_while_dead:
            return False

        # [灵初被动] 免疫初级负面与控制技；部分神运天命技也显式带此 flag。
        if (
            {"免疫初级负面", "免疫初级负面效果"} & self.flags
        ) and status.polarity in ("low_neg", "ctrl"):
            return False
        if self.is_lingchu() and status.polarity in ("low_neg", "ctrl"):
            return False

        # 免疫无法行动阻断枷锁类，不触发后续联动 (R39)
        if status.name in ("灵力枷锁", "暗影枷锁", "魔气枷锁", "眩晕", "无法行动"):
            if "免疫无法行动" in self.flags or (
                self.is_lingchu() and status.polarity == "ctrl"
            ):
                return False

        # 消耗抵抗之力（R39: 足够才消耗并抵消）
        if resist_cost > 0:
            if self.resist_point >= resist_cost:
                self.resist_point -= resist_cost
                return False

        # 消耗强化之力（R70: 不足则该条效果失效）
        if enhance_cost > 0:
            if self.enhance_point < enhance_cost:
                return False
            self.enhance_point -= enhance_cost

        # 集中后顶前 (R47)
        if status.name.startswith("集中·"):
            self.focus = status.name

        if status.refresh_on_reapply:
            existing = next(
                (s for s in self.statuses if s.name == status.name
                 and (s.source_team_id, s.source_unit_id) == (status.source_team_id, status.source_unit_id)),
                None,
            )
            if existing:
                if status.remaining_turns is not None:
                    existing.remaining_turns = status.remaining_turns
                existing.just_applied_this_turn = True
                self._notify_battle_engine("status_gained", status.name)
                return True

        if status.independent or status.refresh_on_reapply:
            self.statuses.append(status)
        else:
            existing = next((s for s in self.statuses if s.name == status.name), None)
            if existing:
                existing.stacks += status.stacks
                if status.remaining_turns is not None:
                    existing.remaining_turns = status.remaining_turns
            else:
                self.statuses.append(status)
        self._notify_battle_engine("status_gained", status.name)
        return True

    def _notify_battle_engine(self, event: str, *args: Any) -> None:
        engine_ref = getattr(self, "_battle_engine_ref", None)
        engine = engine_ref() if engine_ref is not None else None
        if engine is not None:
            engine._on_unit_event(self, event, *args)

    def cleanse_by_tier(self, target_names: tuple[str, ...], max_tier: EffectTier = EffectTier.LINGCHU) -> int:
        removed = 0
        kept: List[StatusInstance] = []
        for s in self.statuses:
            if s.name in target_names and s.tier <= max_tier:
                removed += 1
            else:
                kept.append(s)
        self.statuses = kept
        return removed

    def on_true_death(self) -> None:
        """R07/BWIKI: 真正死亡后清除[连携]和[连携储备]，其余增益/减益保留"""
        self.combo_ready.clear()
        self.combo_reserve = 0
        self.statuses = [s for s in self.statuses if s.name not in ("连携", "连携储备")]

    def apply_heal(
        self,
        raw_amount: float,
        *,
        is_revive: bool = False,
        revive_tier: EffectTier = EffectTier.HIGH,
        cleanses_no_heal: bool = False,
        floor_mode: bool = False,
        revive_source: Optional[str] = None,
    ) -> int:
        """
        统一治疗与复活结算（R03/R04/R05/R06/R51）：
        1. 若带 cleanses_no_heal，先解除中/低级无法回血（但不自动清高级疗愈衰减，除非通灵师自身通灵时显式清）。
        2. 代际压制：高级复活（HIGH/LINGCHU）无视低级禁复活(LOW)与中级无法回血(MID)。
        3. 疗愈衰减：按每条衰减（来源base_hp * pct）在计算后与本次恢复量抵消；
           若为复活且净恢复 < 1，则复活失败（返回0）。
        4. 取整：默认四舍五入；现代通灵20%固定复活(floor_mode=True)向下取整。
        """
        if cleanses_no_heal:
            self.cleanse_by_tier(("无法回血",), max_tier=EffectTier.MID)

        # 低级禁复活 / 中级无法回血 对普通治疗或低级复活才拦截
        if is_revive:
            has_block_revive = any(s.name == "无法复活" and s.tier >= revive_tier for s in self.statuses)
            if has_block_revive:
                return 0
        else:
            has_no_heal = any(s.name == "无法回血" and s.tier >= EffectTier.HIGH for s in self.statuses)
            if has_no_heal:
                return 0

        base_heal = math.floor(raw_amount) if floor_mode else round(raw_amount)
        if base_heal <= 0:
            return 0

        # 抵消疗愈衰减（R04: FIFO 消耗；单条>=复活血量则1抵1，不足则合并多条衰减压同1次复活，溢出不保留）
        remaining_heal = base_heal
        remaining_statuses: List[StatusInstance] = []
        for s in self.statuses:
            if s.name == "疗愈衰减" and remaining_heal >= 1:
                src_hp = s.source_base_hp if s.source_base_hp > 0 else self.base_hp_max
                decay = round(src_hp * s.value)
                remaining_heal -= decay
            else:
                remaining_statuses.append(s)
        self.statuses = remaining_statuses

        net_heal = remaining_heal
        if net_heal < 1:
            return 0

        if is_revive:
            self.hp = min(self.hp_max, float(net_heal))
            healed = int(round(self.hp))
            if healed > 0:
                self._notify_battle_engine("healed", healed, True, revive_source)
            return healed

        if self.hp <= 0:
            return 0
        old_hp = self.hp
        self.hp = min(self.hp_max, self.hp + float(net_heal))
        healed = int(round(self.hp - old_hp))
        if healed > 0:
            self._notify_battle_engine("healed", healed, False, revive_source)
        return healed

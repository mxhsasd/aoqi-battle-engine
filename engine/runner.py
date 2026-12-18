from __future__ import annotations

import math
import copy
import random
import weakref
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable, Deque, Dict, FrozenSet, List, Optional, Tuple

from .challenge import ChallengeRule
from . import hero_skills as hero_fx
from .damage import (
    IMMUNE_VIGOUR_DOWN_FLAG,
    REVIVE_VIGOUR_GUARD_FLAG,
    HitResult,
    strike,
)
from .field import Side, redirect_targets
from .models import ComboToken, DamageKind, EffectTier, StatusInstance, Unit, check_attr_relation
from .skills.core_pets import (
    jieshen_before_marked_super,
    jieshen_on_marked_kill,
    jieshen_priority_target,
    superdragon_before_cast,
    superdragon_round_start,
    superstar_after_hit,
)
from .skills.registry import DEFAULT_HANDLER, get_handler_for_unit, resolve_attack_type
from .soul import SoulState

PREEMPTIVE_STATUS = "\u62a2\u5360\u5148\u673a"

# R1: 7 个 team0 超杀技带「独立固定区伤害」500000/次（不随 atk/mult 缩放、绕过格挡）。
# 铁证：34 份官方回放里全部 496 条 ab_hps 含 -500000 的记录，si 100% 落在这 7 个值上
# （207356:139 / 207616:108 / 207532:71 / 207355:62 / 206862:42 / 207215:41 / 207078:33），
# 且全为 tti=1 打敌方，其中 87 条 att_hps=0（被格挡）时 HP 实扣恰好 500000。
# 「每次施放只加一次」而非每段一次：(总段数, 含 500000 的段数) = (1,1)/(2,1)/(4,1)，
# 含 500000 的段数恒为 1。实现见 damage.strike 的 super_kill_flat 分支（i == 0 才加）。
SUPER_KILL_FLAT: FrozenSet[int] = frozenset({207356, 207616, 207532, 207355, 206862, 207215, 207078})
SUPER_KILL_FLAT_VALUE: float = 500_000.0
# R1b 收窄：能真正触发该固伤的施放者 raceId 只有这 7 只灵初/璨金精灵。
# 实测 2570 次 si∈S7 的敌方命中：race∈本集合 => TPR 1.0000(499/499)，剔除 156 次误伤
# （修尔 166932 / 火次元 166852 / 恩德 166196，共 156 次命中，0 次带 500000）。
SUPER_KILL_RACES: FrozenSet[int] = frozenset({7616, 6862, 7532, 7356, 7355, 7078, 7215})

# [龙尊觉醒] 全量 15 只灵初精灵及官方极限战斗力
LONGZUN_AWAKENING_FP: Dict[str, int] = {
    "殛灭战神·雷": 32688,
    "虚构神权·奈非利塔": 32588,
    "无尽天命·我自不休": 32488,
    "终骸噬神·薄伽丘": 32388,
    "断界终湮·路因加德": 32288,
    "终愿希望·夏因": 32188,
    "圣意解神·赤": 32088,
    "圣意解神·亦": 32088,
    "天刑罪裁·龙尊": 32088,
    "天刑圣裁·龙尊": 32088,
    "初启神源·斐希司": 31988,
    "恒规秩序·龙尊": 31988,
    "至高王者·龙尊": 31888,
    "星宙超神·龙尊": 31688,
    "御界次元·龙尊": 31588,
}

LONGZUN_AWAKENING_RID_FP: Dict[int, int] = {
    6984: 32688, 6985: 32688, 6986: 32688, 6987: 32688, 7433: 32688,
    7403: 32588,
    6581: 32488, 6582: 32488, 6583: 32488,
    6764: 32388,
    7580: 32288, 7581: 32288,
    7078: 32188, 7079: 32188,
    7238: 32088, 7250: 32088, 7546: 32088,
    7355: 31988, 7356: 31988,
    7179: 31688, 7180: 31688, 7181: 31688, 7182: 31688, 7183: 31688, 7184: 31688,
    7600: 32288,
    7666: 31888, 7680: 31888, 7682: 31888,
}


def _get_longzun_awakening_fp(unit: Unit) -> int:
    clean = unit.name.split("]")[-1].strip()
    if clean in LONGZUN_AWAKENING_FP:
        return LONGZUN_AWAKENING_FP[clean]
    return LONGZUN_AWAKENING_RID_FP.get(unit.race_id, 0)


@dataclass
class StepEvent:
    big_round: int
    pr: int
    team_id: int
    actor_uid: Optional[int]
    actor_name: str
    is_super: bool
    fbs: bool
    is_resonance: bool = False
    hits: List[HitResult] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    state_after: Dict[str, Dict[str, float]] = field(default_factory=dict)
    actor_race_id: Optional[int] = None
    skill_id: Optional[int] = None
    attack_type: Optional[str] = None
    support_only: bool = False
    action_skipped: bool = False
    state_after_full_turn: Optional[Dict[str, Dict[str, float]]] = None


@dataclass
class VigourEvent:
    """一次气势变动的可审计记录；不改变任何结算规则。"""

    big_round: int
    team_id: int
    uid: int
    kind: str
    before: int
    after: int
    source_uid: Optional[int] = None
    skill_id: Optional[int] = None
    is_super: Optional[bool] = None

    @property
    def delta(self) -> int:
        return self.after - self.before


@dataclass
class BattleLog:
    first_team: int = 0
    winner: Optional[int] = None
    big_rounds_played: int = 0
    steps: List[StepEvent] = field(default_factory=list)
    events: List[str] = field(default_factory=list)
    vigour_events: List[VigourEvent] = field(default_factory=list)


class BattleEngine:
    """《奥奇传说》规则引擎主循环"""

    def __init__(
        self,
        team0_units: List[Unit],
        team1_units: List[Unit],
        soul0: Optional[SoulState] = None,
        soul1: Optional[SoulState] = None,
        *,
        team0_speed: Optional[float] = None,
        team1_speed: Optional[float] = None,
        rng: Optional[random.Random] = None,
        max_big_rounds: int = 20,
        max_pr_steps: int = 30,
        challenge: Optional[ChallengeRule] = None,
        trace_states: bool = False,
        duola_rules: str = "june_2026",
        target_rule: str = "front_row",
        hero_skills: Optional[Dict[int, int]] = None,
    ) -> None:
        self.sides: Dict[int, Side] = {
            0: Side(0, "己阵", list(team0_units)),
            1: Side(1, "敌阵", list(team1_units)),
        }
        self.souls: Dict[int, Optional[SoulState]] = {0: soul0, 1: soul1}
        self.speeds: Dict[int, float] = {
            0: team0_speed if team0_speed is not None else sum(u.speed for u in team0_units if not u.is_contract and not u.is_envoy),
            1: team1_speed if team1_speed is not None else sum(u.speed for u in team1_units if not u.is_contract and not u.is_envoy),
        }
        self.rng = rng or random.Random(42)
        if duola_rules not in ("bwiki", "local_legacy", "june_2026"):
            raise ValueError("duola_rules 必须为 bwiki、local_legacy 或 june_2026")
        self.duola_rules = duola_rules
        if target_rule not in ("front_row", "mirror_column"):
            raise ValueError("target_rule 必须为 front_row 或 mirror_column")
        for side in self.sides.values():
            side.target_rule = target_rule
        for u in team0_units + team1_units:
            if type(u.qiguan_level) is not int or not 0 <= u.qiguan_level <= 8:
                raise ValueError("气贯星河等级必须是0至8的整数")
        self.hero_skills: Dict[int, int] = dict(hero_skills or {})
        self.trace_states = trace_states
        self.challenge = challenge
        self.max_big_rounds = challenge.max_big_rounds if (challenge and challenge.max_big_rounds) else max_big_rounds
        self.max_pr_steps = max_pr_steps
        self.log = BattleLog()

        self.pr_counter: Dict[int, int] = {0: 0, 1: 0}
        self.last_full_turn_team: Optional[int] = None
        self.completed_full_turns = 0
        self._entry_crit_growth_units: set[tuple[int, int]] = set()
        self.current_big_round: int = 0
        self.focus_seq: int = 0

        # 当前完整回合内队列（深度优先子触发 + 连击 + 连携）
        self._extra_hit_queue: Deque[Unit] = deque()
        self._combo_queue: Deque[Tuple[Unit, ComboToken]] = deque()
        self._post_cast_queue: Deque[Tuple[int, Callable[[], None]]] = deque()
        self._lingchu_combo_used_this_pr: int = 0
        self._jieshen_confuse_pending: set[int] = set()
        self._next_actor_lock_pending: dict[int, list[float]] = {0: [], 1: []}

        # Unit owns only a weak reference, so copied replay teams can be rebound
        # without retaining an old battle or copying its queues and log.
        for side in self.sides.values():
            for unit in side.units:
                unit._battle_engine_ref = weakref.ref(self)

    def _on_unit_event(self, unit: Unit, event: str, *args: Any) -> None:
        handler = get_handler_for_unit(unit.race_id, unit.name)
        if event == "healed":
            amount, is_revive, revive_source = args
            handler.on_heal(self, unit, amount, is_revive=is_revive, revive_source=revive_source)
        elif event == "status_gained":
            handler.on_status_gained(self, unit, args[0])
        elif event == "immune_triggered":
            target = args[0] if args else unit
            for side in self.sides.values():
                for ally in side.units:
                    get_handler_for_unit(ally.race_id, ally.name).on_immune_triggered(
                        self, ally, target
                    )

    def record_vigour_event(
        self,
        unit: Unit,
        kind: str,
        before: int,
        after: int,
        *,
        source_uid: Optional[int] = None,
        skill_id: Optional[int] = None,
        is_super: Optional[bool] = None,
    ) -> None:
        """记录有编号的气势事件或超杀支付，保留变动前后的真实数值。"""
        self.log.vigour_events.append(
            VigourEvent(
                big_round=self.current_big_round,
                team_id=unit.team_id,
                uid=unit.uid,
                kind=kind,
                before=int(before),
                after=int(after),
                source_uid=source_uid,
                skill_id=skill_id,
                is_super=is_super,
            )
        )

    def find_unit_by_name(self, team_id: int, name: str) -> Optional[Unit]:
        for u in self.sides[team_id].units:
            if u.name == name:
                return u
        return None

    def set_focus(
        self,
        unit: Unit,
        focus_name: str,
        enemy_pr_turns: Optional[int] = None,
        *,
        hits_left: Optional[int] = None,
        keep_on_block_or_immune: bool = False,
        full_turns: Optional[int] = None,
        timing_team_id: Optional[int] = None,
        skip_current_full_turn: bool = False,
    ) -> None:
        self.focus_seq += 1
        unit.focus = focus_name
        unit.focus_order = self.focus_seq
        unit.focus_enemy_pr_left = enemy_pr_turns
        unit.focus_full_turns_left = full_turns
        unit.focus_full_turn_team_id = (
            (unit.team_id if timing_team_id is None else timing_team_id)
            if full_turns is not None else None
        )
        unit.skill_budgets["focus_full_turn_skip_tick"] = int(
            bool(full_turns is not None and skip_current_full_turn)
        )
        if hits_left is not None:
            unit.skill_budgets["focus_hits_left"] = hits_left
        else:
            unit.skill_budgets.pop("focus_hits_left", None)
        if keep_on_block_or_immune:
            unit.skill_budgets["focus_keep_on_block_or_immune"] = 1
        else:
            unit.skill_budgets.pop("focus_keep_on_block_or_immune", None)

    def add_soul(self, team_id: int, delta: int, reason: str = "") -> None:
        s = self.souls.get(team_id)
        if s is not None and delta != 0:
            s.add(delta, reason)

    def enqueue_extra_hit(self, unit: Unit, count: int = 1) -> None:
        """同一次完整出手内的连击 / 二段连击（连续多次出手时无法叠加）"""
        if not unit.alive or count <= 0:
            return
        if any((u.team_id, u.uid) == (unit.team_id, unit.uid) for u in self._extra_hit_queue):
            return
        for _ in range(count):
            self._extra_hit_queue.append(unit)

    def enqueue_post_cast(self, team_id: int, callback: Callable[[], None]) -> None:
        """Run a cast-triggered follow-up after this turn's attacks and combos."""
        self._post_cast_queue.append((team_id, callback))

    def grant_combo(
        self,
        unit: Unit,
        *,
        source_id: int,
        generation: str = "lingchu",
        mode: str = "conditional",
    ) -> bool:
        """
        R15/R16/R18/R19/BWIKI:
          - 灵初连携每个完整回合全阵最多 4 次；满上限后不再获得（不跨回合暂存）
          - 旧版连携（神运及以前）不占灵初 4 次上限（R14/R65）
          - mode: direct(直接获得/连携储备, 先连携自己再顺位) | conditional(条件获得, 直接进顺位) | chain(点名拉动)
        """
        if not unit.alive:
            return False
        if generation == "lingchu" and self._lingchu_combo_used_this_pr >= 4:
            return False
        tok = ComboToken(source_id=source_id, generation=generation, mode=mode)
        unit.combo_ready.append(tok)
        self._combo_queue.append((unit, tok))
        return True

    def grant_combo_reserve(self, unit: Unit, count: int = 1) -> None:
        """R16: 连携储备无获得限制，死亡清除"""
        if unit.alive and count > 0:
            unit.combo_reserve += count

    def trigger_combo_reserve(self, unit: Unit) -> int:
        """R16: 触发连携储备转为 direct 连携，超出当前回合4次上限的储备浪费不保留"""
        if not unit.alive or unit.combo_reserve <= 0:
            return 0
        cnt = unit.combo_reserve
        unit.combo_reserve = 0
        granted = 0
        for _ in range(cnt):
            if self.grant_combo(unit, source_id=unit.uid, generation="lingchu", mode="direct"):
                granted += 1
        return granted

    def _check_winner(self) -> Optional[int]:
        alive0 = len(self.sides[0].alive_units())
        alive1 = len(self.sides[1].alive_units())
        if alive0 == 0 and alive1 == 0:
            return 1
        if alive1 == 0:
            return 0
        if alive0 == 0:
            return 1
        return None

    def _phase_battle_enter(self) -> None:
        """
        R54: 开局召唤优先级最高，必须早于[抢占先机]与大回合开始。
        随后执行各精灵 on_battle_enter，并生成入场快照。
        """
        if self.challenge and self.challenge.elite_profile and self.sides[1].units:
            elite = next((u for u in self.sides[1].units if u.uid == self.challenge.elite_uid),
                         max(self.sides[1].units, key=lambda u: u.hp_max))
            elite.is_elite = True
        for tid in (0, 1):
            for u in self.sides[tid].units:
                if u.is_contract and not u.has_summon_on_cast_starwheel:
                    u.summoned_entered = True
                    self.log.events.append(f"开局召唤: T{tid} {u.name}")
                elif u.is_contract and u.has_summon_on_cast_starwheel:
                    u.summoned_entered = False

        for tid in (0, 1):
            # 同队存在多个 7666（回放预置分身）时，仅本体（最小 uid）参与[龙尊权能]名额竞争
            wz_primary_uid = min(
                (u.uid for u in self.sides[tid].units if u.race_id in (7666, 7682)),
                default=None,
            )
            lz_units = [
                u for u in self.sides[tid].units
                if u.race_id != 7356
                and (u.race_id not in (7666, 7682) or u.uid == wz_primary_uid)
                and _get_longzun_awakening_fp(u) > 0
            ]
            lz_units.sort(key=lambda u: (_get_longzun_awakening_fp(u), -u.y, -u.x), reverse=True)
            for u in lz_units[:2]:
                u.flags.add("龙尊权能")

        for tid in (0, 1):
            for u in self.sides[tid].units:
                if u.summoned_entered:
                    handler = None if u.is_elite else get_handler_for_unit(u.race_id, u.name)
                    # Replay 21 consumes the 40200 marker on the first hit: for
                    # race 7238 it records the same single charge as the passive.
                    passive_records_40200 = u.race_id == 7238 and getattr(handler, 'enter_no_damage', 0) == 1
                    if 40200 in u.initial_buff_ids and not passive_records_40200:
                        u.no_damage += 1
                    if 31302 in u.initial_buff_ids:
                        u.add_status(StatusInstance(PREEMPTIVE_STATUS, tier=EffectTier.LINGCHU))
                    # 灵初2.0 溯灵效果：用户截图规则：防暴>=200% 入场+25%生命；格挡率×600格挡之力
                    if u.is_lingchu():
                        b_anti = u.base_anti_crit_rate if u.base_anti_crit_rate is not None else u.anti_crit_rate
                        if b_anti >= 2.0 and not u.from_replay:
                            u.hp_max = float(round(u.hp_max * 1.25))
                            u.hp = float(round(u.hp * 1.25))
                        if u.block_point == 0:
                            b_blk = u.base_block_rate if u.base_block_rate is not None else u.block_rate
                            if b_blk > 0:
                                u.block_point = float(math.ceil(b_blk * 600.0))
                    entry_crit = u.base_crit_rate if u.base_crit_rate is not None else u.crit_rate
                    if u.is_lingchu() and entry_crit >= 1.50:
                        self._entry_crit_growth_units.add((u.team_id, u.uid))
                    u.entry_snapshot = {
                        "base_hp_max": u.base_hp_max,
                        "hp_max": u.hp_max,
                        "crit_rate": u.crit_rate,
                        "block_rate": u.block_rate,
                        "attr": u.attr,
                    }
                    if handler is not None:
                        handler.on_battle_enter(self, u)
                elif 31302 in u.initial_buff_ids:
                    u.summoned_entered = True
                    u.add_status(StatusInstance(PREEMPTIVE_STATUS, tier=EffectTier.LINGCHU))
                    get_handler_for_unit(u.race_id, u.name).on_battle_enter(self, u)
            hero_fx.on_battle_enter(self, tid)
            s_tid = self.souls.get(tid)
            if s_tid and s_tid.rule.pbid in (220485, 220486) and not any(u.from_replay for u in self.sides[tid].units):
                self.add_soul(tid, 5, "通灵入场+5魂")

        # 挑战关卡：[精英特征] 面板覆盖
        if self.challenge and self.challenge.elite_profile and self.sides[1].units:
            ep = self.challenge.elite_profile
            elite = next((u for u in self.sides[1].units if u.uid == self.challenge.elite_uid), None)
            if elite is None:
                elite = max(self.sides[1].units, key=lambda u: u.hp_max)
            elite.is_elite = True
            elite.atk = ep.atk
            elite.patk = ep.atk
            elite.matk = ep.atk
            elite.def_val = ep.def_val
            elite.pdef = ep.def_val
            elite.mdef = ep.def_val
            elite.crit_rate = ep.crit_rate
            elite.anti_crit_rate = ep.anti_crit_rate
            if ep.pierce_rate is not None:
                elite.pierce_rate = ep.pierce_rate
            elite.resist_point = ep.resist_point
            elite.resist_base = ep.resist_point
            elite.pr_damage_cap = ep.max_damage_per_full_turn
            elite.vigour = 50
            elite.hero_atk_boost = False

    def _phase_big_round_start(self, big_round: int) -> None:
        """大回合开始：抵抗之力回基础值、[灵初被动]第2回合起回满气势、[抢占先机]"""
        self.current_big_round = big_round
        preemptive_units: List[Unit] = []
        for tid in (0, 1):
            hero_fx.on_big_round_start(self, tid)
        # 先结算大回合开始时的赠气，再统一执行灵初的保底回气。必须跨全队
        # 预扫描：不能让受者先回气、赠者后结算，否则结果会依赖队列顺序。
        for tid in (0, 1):
            for u in self.sides[tid].alive_units():
                if not u.is_elite:
                    get_handler_for_unit(u.race_id, u.name).on_big_round_before_vigour_restore(
                        self, u, big_round
                    )
        for tid in (0, 1):
            for u in self.sides[tid].alive_units():
                u.big_round_casts = 0
                u.reset_resist_for_big_round()
                if big_round >= 2 and u.is_lingchu():
                    vigour_before_floor = int(u.vigour)
                    u.vigour = max(u.vigour, 100)
                    self.record_vigour_event(
                        u, "200077", vigour_before_floor, u.vigour, source_uid=u.uid
                    )
                # 配装增量独立于灵初回满；初始气势已经由阵容/战报提供，不再叠加。
                if big_round >= 2:
                    u.vigour += {7: 10, 8: 20}.get(u.qiguan_level, 0)
                # [生命补给] 与 [永久气势补给] 结算
                kept_br_statuses: List[StatusInstance] = []
                for s in u.statuses:
                    if s.name == "生命补给":
                        if s.just_applied_this_turn:
                            s.just_applied_this_turn = False
                            kept_br_statuses.append(s)
                            continue
                        amt = u.base_hp_max * s.value if s.meta.get("mode") == "pct" else s.value
                        u.apply_heal(amt)
                        continue
                    if s.name == "永久气势补给" and big_round >= 2:
                        u.vigour = min(130, u.vigour + int(s.value))
                    if s.name == "神命启示":
                        s.stacks -= 1
                        if s.stacks <= 0:
                            continue
                    kept_br_statuses.append(s)
                u.statuses = kept_br_statuses

                if not u.is_elite:
                    get_handler_for_unit(u.race_id, u.name).on_big_round_start(self, u, big_round)
                if u.has_status("抢占先机"):
                    preemptive_units.append(u)

        superdragon_round_start(self, big_round)
        # 抢占先机：晚于开局召唤，大回合开始时普攻1次，并结算先机触发的连携与回合初连携
        # 双方均有先机时，按本场先手阵营优先，同阵保留原站位顺序。
        preemptive_units.sort(key=lambda u: -self.speeds[u.team_id])
        for u in preemptive_units:
            if u.alive and self._check_winner() is None:
                self.pr_counter[u.team_id] += 1
                pr = self.pr_counter[u.team_id]
                self._last_turn_is_resonance = False
                u.cleanse_by_tier(("抢占先机",))
                self._extra_hit_queue.clear()
                self._post_cast_queue.clear()
                self._combo_queue = deque(
                    (queued_unit, token)
                    for queued_unit, token in self._combo_queue
                    if queued_unit.alive and token in queued_unit.combo_ready
                )
                self._lingchu_combo_used_this_pr = 0
                for ally in self.sides[u.team_id].units:
                    ally.full_turn_casts = 0
                for ally in self.sides[u.team_id].alive_units():
                    if ally.skill_budgets.pop("round_start_combo_pending", 0):
                        if self.grant_combo(ally, source_id=ally.uid, mode="direct"):
                            ally.combo_ready[-1].pre_turn = True
                self._execute_cast(u, force_normal=True, fbs=False, pr=pr)
                last_uid = self._drain_pr_queues(u.uid, team_id=u.team_id,
                                                 pr=pr, is_resonance=False)
                self._complete_full_turn(u.team_id, u, last_uid)
                self._try_trigger_resonance_chain()

    def _handle_true_deaths(self, newly_dead: List[Unit]) -> None:
        """R50/R55: 真正死亡归0才发首次死亡+2魂，并唤醒同队未入场契约兽"""
        for dead in newly_dead:
            if not dead.first_death_paid:
                dead.first_death_paid = True
                self.add_soul(dead.team_id, 2, f"{dead.name}首次真死")
            hero_fx.on_death(self, dead)
            get_handler_for_unit(dead.race_id, dead.name).on_owner_death(self, dead)
            for ally in self.sides[dead.team_id].hidden_contracts():
                ally.summoned_entered = True
                self.log.events.append(f"召唤师死亡唤醒契约兽: T{dead.team_id} {ally.name}")
                get_handler_for_unit(ally.race_id, ally.name).on_battle_enter(self, ally)

    def _execute_cast(
        self,
        unit: Unit,
        *,
        force_normal: bool = False,
        fbs: bool = True,
        pr: int = 1,
        is_resonance: bool = False,
        borrowed_form: Optional[Unit] = None,
    ) -> None:
        if not unit.alive:
            return
        _guard_targets: List[Unit] = []
        try:
            self._execute_cast_body(
                unit,
                force_normal=force_normal,
                fbs=fbs,
                pr=pr,
                is_resonance=is_resonance,
                guard_targets=_guard_targets,
                borrowed_form=borrowed_form,
            )
        finally:
            # 复生降气势豁免只在「触发复生的这一受击步」有效：本步结束立即 discard。
            self._clear_revive_vigour_guards([unit, *_guard_targets])

    def _execute_cast_body(
        self,
        unit: Unit,
        *,
        force_normal: bool = False,
        fbs: bool = True,
        pr: int = 1,
        is_resonance: bool = False,
        guard_targets: Optional[List[Unit]] = None,
        borrowed_form: Optional[Unit] = None,
    ) -> None:

        if unit.team_id in self._jieshen_confuse_pending:
            self._jieshen_confuse_pending.remove(unit.team_id)
            unit.add_status(
                StatusInstance(
                    name="灵力迷惑",
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_neg",
                    remaining_turns=1,
                    timing_unit="own_full_turn",
                    applied_before_cast=True,
                ),
                resist_cost=264.0,
            )

        # 召唤延迟契约兽（若佩戴出手召唤星轮，首次出手时召唤）
        for ally in self.sides[unit.team_id].units:
            if ally.is_contract and not ally.summoned_entered:
                ally.summoned_entered = True
                self.log.events.append(f"首次出手召唤: T{unit.team_id} {ally.name}")
                get_handler_for_unit(ally.race_id, ally.name).on_battle_enter(self, ally)

        if (
            not getattr(self, "_in_order_assist", False)
            and unit.race_id != 7356
            and self._next_actor_lock_pending.get(unit.team_id)
        ):
            resist_cost = self._next_actor_lock_pending[unit.team_id].pop(0)
            unit.add_status(
                StatusInstance(
                    name="灵力枷锁",
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_neg",
                    remaining_turns=1,
                    timing_unit="casts",
                ),
                resist_cost=resist_cost,
            )

        # 检查是否被锁定无法行动
        if unit.is_action_locked():
            is_super = (not force_normal and not unit.is_super_sealed()
                        and (unit.vigour >= 100 or unit.vigour_reserve > 0))
            self.log.steps.append(
                StepEvent(
                    big_round=self.current_big_round,
                    pr=pr,
                    team_id=unit.team_id,
                    actor_uid=unit.uid,
                    actor_name=unit.name,
                    is_super=is_super,
                    fbs=fbs,
                    is_resonance=is_resonance,
                    notes=["被控制跳过行动"],
                    actor_race_id=unit.race_id,
                    skill_id=self._cast_skill_id(borrowed_form or unit, is_super),
                    state_after=self._trace_unit_states(),
                    action_skipped=True,
                )
            )
            unit.statuses = [s for s in unit.statuses if s.timing_unit != "casts"]
            # R15: 被控跳过攻击时，若仍有出手后自身连携类机制仍可继续（这里保留队列检查）
            return

        enemy_side = self.sides[1 - unit.team_id]
        if superdragon_before_cast(self, unit):
            return
        # 精英的基础攻击由关卡定义；外观同名的普通精灵技能不参与，变身技能单独调用。
        handler = DEFAULT_HANDLER if unit.is_elite else get_handler_for_unit((borrowed_form or unit).race_id, (borrowed_form or unit).name)
        pre_combo_reserve = unit.combo_reserve

        # 挑战关卡：精英出手前获得[回气储备]
        if unit.is_elite and self.challenge and self.challenge.elite_before_cast_vigour_reserve:
            unit.vigour_reserve += 100

        # R31: 出手前若气势不足100且有回气储备，优先补满
        if (not force_normal) and unit.vigour < 100 and unit.vigour_reserve > 0 and not unit.is_super_sealed():
            take = min(unit.vigour_reserve, 100)
            unit.vigour_reserve -= take
            unit.vigour = min(130, unit.vigour + take)

        is_super = (not force_normal) and (unit.vigour >= 100) and (not unit.is_super_sealed())
        vigour_used = 100 if unit.is_elite else (unit.vigour if is_super else 100)
        self._resolve_desire_on_cast(unit)
        # Handlers need the current cast's vigour cost (e.g. 神运菲娜娜 200/250 breakpoints).
        # Keep it out of the replay-visible budget keys; it is overwritten on every cast.
        unit.skill_budgets["_cast_vigour_used"] = int(vigour_used)
        normal_cast_gain_pending = False
        if is_super:
            paid_from = int(unit.vigour)
            unit.vigour = 0
            self.record_vigour_event(
                unit,
                "pay",
                paid_from,
                unit.vigour,
                source_uid=unit.uid,
                skill_id=self._cast_skill_id(borrowed_form or unit, True),
                is_super=True,
            )
        elif not unit.is_lingchu():
            # 非灵初普攻命中至少一个目标后才回气50；全部落空时保留原气势。
            # 先记为待结算，避免在选目标/闪避判定之前提前加气改变下一轮技能。
            normal_cast_gain_pending = True

        unit.big_round_casts += 1
        unit.full_turn_casts += 1

        from .skills.registry import SkillSpec
        wuji_instant_kill = unit.has_status("瞬杀")
        tf_handler = (
            get_handler_for_unit(unit.transformed_from)
            if (unit.is_elite and unit.transformed_from is not None)
            else None
        )
        if tf_handler is not None:
            # Handlers may return a cached mutable spec. Never modify that cache.
            spec = copy.copy(tf_handler.get_skill_spec(self, unit, is_super))
            if self.challenge and self.challenge.elite_profile:
                ep = self.challenge.elite_profile
                count = max(ep.attack_target_count, spec.target_count)
                spec.target_count = count
                if spec.target_mode == 'front':
                    spec.target_mode = 'multi'
                if ep.transformed_attack_floor:
                    # A damage floor is separate from the elite's target count.
                    minimum = ep.attack_mult_pct * (count if spec.total_share else 1)
                    spec.mult_pct = max(spec.mult_pct, minimum)
        elif unit.is_elite and self.challenge and self.challenge.elite_profile:
            ep = self.challenge.elite_profile
            spec = SkillSpec(mult_pct=ep.attack_mult_pct, target_mode="multi", target_count=ep.attack_target_count)
        else:
            spec = handler.get_skill_spec(self, unit, is_super)
        if spec.kind == DamageKind.ATTACK and wuji_instant_kill:
            spec.instant_kill_flat = max(spec.instant_kill_flat, 3_999_999.0)
        # [广域打击·{X}]: 群体攻击时攻击目标数量增加 {X}
        wide_bonus = unit.get_wide_strike_bonus()
        if wide_bonus > 0 and spec.target_mode in ("multi", "adjacent"):
            spec.target_count += wide_bonus
            unit.statuses = [s for s in unit.statuses if not (s.name == "广域打击" and s.timing_unit == "casts")]

        target_handler = tf_handler if tf_handler is not None else handler
        raw_targets = ([] if spec.support_only else
                       target_handler.select_targets(self, unit, is_super, spec, enemy_side))
        if (tf_handler is not None and self.challenge and self.challenge.elite_profile
                and raw_targets and len(raw_targets) < spec.target_count):
            # Retain skill-specific primary/range priorities, then supplement
            # the elite's minimum recipients before focus redirects them.
            fallback = SkillSpec(target_mode='multi', target_count=spec.target_count)
            for candidate in DEFAULT_HANDLER.select_targets(self, unit, is_super, fallback, enemy_side):
                if len(raw_targets) >= spec.target_count:
                    break
                if candidate not in raw_targets:
                    raw_targets.append(candidate)
        # [解神掌控]/[解神印记]：双方互相优先攻击（替换主目标，无视隐身）
        if raw_targets and spec.target_mode != "all":
            prio = jieshen_priority_target(self, unit)
            if prio is not None:
                if raw_targets[0] is not prio:
                    raw_targets = [prio] + [t for t in raw_targets if t is not prio][:max(0, len(raw_targets) - 1)]
                # 解神掌控/印记词条明确写明优先攻击无视集中与隐身。
                # 目标优先级已选中解神目标后，不能再被通用集中重定向覆盖。
                spec.ignore_focus = True
        if not raw_targets and not spec.support_only:
            if normal_cast_gain_pending:
                # 没有可选目标时沿用原有口径：仍算完成一次非灵初普攻回气。
                unit.vigour = min(130, unit.vigour + 50)
            return

        # R30/R47: 先选相邻等目标，再按集中/嘲讽重定向
        actual_targets = ([] if spec.support_only else
                          redirect_targets(enemy_side, raw_targets, ignore_focus=spec.ignore_focus))
        if normal_cast_gain_pending and not actual_targets:
            # 支持型技能/无实际攻击目标：不涉及闪避，保留原有加气行为。
            unit.vigour = min(130, unit.vigour + 50)
            normal_cast_gain_pending = False

        # [强力混乱]：攻击改为攻击自身（单目标实测为本人）。
        if actual_targets and unit.has_status("强力混乱"):
            actual_targets = [unit]

        # [灵力迷惑]: 攻击时每位攻击目标都改为攻击自身
        if unit.has_status("灵力迷惑"):
            actual_targets = [unit for _ in actual_targets]
        # [强力迷惑]: 攻击时改为攻击自身（高级负面）。
        if unit.has_status("强力迷惑"):
            actual_targets = [unit for _ in actual_targets]

        # 出手前钩子（R72: 可影响本次伤害）
        hero_fx.on_before_cast(self, unit, actual_targets)
        if is_super:
            jieshen_before_marked_super(self, unit)
        handler.on_before_cast(self, unit, is_super, actual_targets)

        magic_attack_attr = unit.attr
        if actual_targets and unit.has_status("魔术变幻"):
            counter_attrs = [
                attr for attr in ("21", "22", "23", "24", "25", "26", "27", "28")
                if check_attr_relation(attr, actual_targets[0].attr)[0]
            ]
            if len(counter_attrs) == 1:
                magic_attack_attr = counter_attrs[0]
                status_index = next(
                    i for i, status in enumerate(unit.statuses)
                    if status.name == "魔术变幻"
                )
                unit.statuses.pop(status_index)
        if unit.is_elite and unit.transformed_from is not None:
            get_handler_for_unit(unit.transformed_from).on_before_cast(self, unit, is_super, actual_targets)

        attack_type = spec.attack_type
        if attack_type is None and not unit.is_elite and not spec.support_only:
            attack_type = resolve_attack_type(unit, is_super)
        default_mult = spec.mult_pct / len(actual_targets) if spec.total_share and actual_targets else spec.mult_pct
        attack_floor = None
        if (tf_handler is not None and self.challenge and self.challenge.elite_profile
                and self.challenge.elite_profile.transformed_attack_floor):
            # All-target shared damage can have more recipients than target_count.
            attack_floor = self.challenge.elite_profile.attack_mult_pct

        hits: List[HitResult] = []
        newly_dead: List[Unit] = []
        # 复生当步降气势豁免：本步内被复生的单位立即挂 immune_vigour_down，
        # 使同一施放里后续的 vigour_absorb 结算也豁免（回放34 rec0 rl5 即此形态）。
        revive_guarded: List[Unit] = []
        for idx, tgt in enumerate(actual_targets):
            if not tgt.alive:
                continue
            # 本步已被复生的单位：挂当步降气势豁免，覆盖同一次施放内后续目标的吸收结算。
            if tgt in revive_guarded:
                tgt.flags.add(IMMUNE_VIGOUR_DOWN_FLAG)
            target_mult = spec.secondary_mult_pct if idx > 0 and spec.secondary_mult_pct is not None else default_mult
            per_mult = max(target_mult, attack_floor) if attack_floor is not None else target_mult
            body = next((u for u in self.sides[unit.team_id].units if u.race_id == 7355), None) if unit.race_id == 7356 else None
            converted_attr = None
            if unit.race_id == 7356 and body is not None and body.alive and is_super:
                converted_attr = next(
                    (attr for attr in ("21", "22", "23", "24", "25", "26", "27", "28")
                     if check_attr_relation(unit.attr, attr)[0]),
                    None,
                )
            original_attr = tgt.attr
            if converted_attr is not None:
                tgt.attr = converted_attr
            defender_magic_change = False
            effective_target_attr = tgt.attr
            if tgt.has_status("魔术变幻"):
                target_attrs = [
                    attr for attr in ("21", "22", "23", "24", "25", "26", "27", "28")
                    if check_attr_relation(attr, magic_attack_attr)[0]
                ]
                if len(target_attrs) == 1:
                    effective_target_attr = target_attrs[0]
                    defender_magic_change = True
                    status_index = next(
                        i for i, status in enumerate(tgt.statuses)
                        if status.name == "魔术变幻"
                    )
                    tgt.statuses.pop(status_index)
            countered, weak = check_attr_relation(magic_attack_attr, effective_target_attr)
            if ("auto_counter_defend" in tgt.flags
                    and not tgt.has_status("秩序灵力·属性变化")
                    and not defender_magic_change):
                countered, weak = False, True
            if idx == 0 and unit.has_status("元素变化·进攻"):
                countered, weak = True, False
                for idx_s, st in enumerate(unit.statuses):
                    if st.name == "元素变化·进攻":
                        unit.statuses.pop(idx_s)
                        break
            try:
                # R1: 仅 7 个白名单超杀技带 500000/次 的独立固定区伤害。
                # 技能 ID 取本次施法实际使用的 si（与 StepEvent.skill_id 同源）。
                # R1b：再限定施放者 race_id ∈ SUPER_KILL_RACES（剔除 156 次零命中的假阳性）。
                # 注：目标无盾（bd_bfs 为空）实测也能剔除 107 条，但会丢 3 条真召回，
                # 收益/代价不划算，故不落地；该假设记录在单测里留待运行期数据验证。
                cast_si = self._cast_skill_id(borrowed_form or unit, is_super)
                # The 500k channel was observed in challenge reports. Ordinary
                # battles record these same skills without that extra HP delta.
                super_kill_flat = (
                    SUPER_KILL_FLAT_VALUE
                    if (cast_si is not None
                        and cast_si in SUPER_KILL_FLAT
                        and unit.race_id in SUPER_KILL_RACES
                        and self.challenge is not None)
                    else 0.0
                )
                hr = strike(
                    unit,
                    tgt,
                    per_mult,
                    kind=spec.kind,
                    attack_type=attack_type,
                    segments=spec.segments,
                    countered=countered,
                    weak=weak,
                    rng=self.rng,
                    instant_kill_flat=spec.instant_kill_flat,
                    super_kill_flat=super_kill_flat,
                    defending_side=self.sides[tgt.team_id],
                    vigour_used=vigour_used,
                    is_super=is_super,
                )
            finally:
                tgt.attr = original_attr
            hits.append(hr)
            if normal_cast_gain_pending and not hr.dodged:
                # strike 已判定本次至少有一段未落空，在受击回气与出手后钩子之前结算。
                unit.vigour = min(130, unit.vigour + 50)
                normal_cast_gain_pending = False
            if hr.revived:
                revive_guarded.append(tgt)
                if guard_targets is not None:
                    guard_targets.append(tgt)
            att_soul = self.souls.get(unit.team_id)
            if att_soul and att_soul.rule.pbid in (220482, 220483) and spec.kind == DamageKind.ATTACK and countered and not hr.dodged:
                # Ordinary battles collect the actual countered attack, including
                # battle intent. Preserve the older challenge skill variant.
                actual_mult = att_soul.rule.pbid == 220482 or self.challenge is None
                att_soul.counter_mult_acc += hr.mult_pct if actual_mult else per_mult
                if not (att_soul.rule.pbid == 220483 and self.challenge is None):
                    while att_soul.counter_mult_acc >= 600.0:
                        att_soul.counter_mult_acc -= 600.0
                        self.add_soul(unit.team_id, 6, "究全阵600%克制伤+6魂")
            def_soul = self.souls.get(tgt.team_id)
            if def_soul and def_soul.rule.pbid == 220475 and spec.kind == DamageKind.ATTACK and hr.immune and not hr.dodged:
                def_soul.counter_mult_acc += per_mult
                while def_soul.counter_mult_acc >= 500.0:
                    def_soul.counter_mult_acc -= 500.0
                    self.add_soul(tgt.team_id, 8, "女帝免疫500%伤害+8魂")
            if tgt.focus:
                if tgt.skill_budgets.get("focus_keep_on_block_or_immune") and not (hr.is_block or hr.immune):
                    tgt.focus = ""
                    tgt.focus_enemy_pr_left = None
                    tgt.focus_full_turns_left = None
                    tgt.focus_full_turn_team_id = None
                    tgt.skill_budgets.pop("focus_keep_on_block_or_immune", None)
                elif "focus_hits_left" in tgt.skill_budgets:
                    left = tgt.skill_budgets["focus_hits_left"] - 1
                    if left <= 0:
                        tgt.focus = ""
                        tgt.focus_enemy_pr_left = None
                        tgt.focus_full_turns_left = None
                        tgt.focus_full_turn_team_id = None
                        tgt.skill_budgets.pop("focus_hits_left", None)
                    else:
                        tgt.skill_budgets["focus_hits_left"] = left
            absorb = spec.vigour_absorb if not hr.dodged else 0
            if absorb:
                # 吸收结算在目标本次受击回气之前；击杀不阻止吸收。
                # 官方口径：只吸目标实际拥有的气势（min(目标气势, 吸收量)），
                # 目标气势不足时吸多少算多少，不是固定满额转移。
                if {"免疫气势降低", "immune_vigour_down"} & tgt.flags:
                    absorbed = 0
                elif tgt in revive_guarded:
                    # 本步刚被复生：豁免该次降气势（保留原值），当步结束由 finally discard。
                    absorbed = 0
                else:
                    absorbed = min(tgt.vigour, absorb)
                    tgt.vigour = max(0, tgt.vigour - absorbed)
                unit.vigour = min(130, unit.vigour + absorbed)
            if (not tgt.is_lingchu() and not hr.dodged and hr.to_hp > 0
                    and not ("攻击满气势不增气势" in unit.flags and tgt.vigour >= 130)
                    and not (absorb and hr.died)):
                if tgt.skill_budgets.get("shenyun_5237_hit_soul"):
                    self.add_soul(tgt.team_id, 1, f"{tgt.name}护盾·Ⅱ回魂")
                else:
                    tgt.vigour = min(130, tgt.vigour + 25)
            if hr.died:
                if (
                    any(flag.endswith("_element_soul") for flag in unit.flags)
                    and check_attr_relation(unit.attr, tgt.attr)[0]
                ):
                    self.add_soul(1 - unit.team_id, -1, f"{unit.name}元素击杀吸魂")
                newly_dead.append(tgt)
                # 解神击杀奖励只在「真正击杀」（无复生可触发）时结算；
                # 仅打出复生（hr.revived）不算击杀，不应触发。
                jieshen_on_marked_kill(unit, tgt)
            hero_fx.on_after_hit(self, tgt, not hr.dodged)
            handler.on_after_hit(self, unit, tgt, hr, is_super)
            get_handler_for_unit(tgt.race_id, tgt.name).on_being_hit(self, tgt, unit, hr, is_super)
            for ally in self.sides[tgt.team_id].alive_units():
                if ally.uid == tgt.uid:
                    continue
                get_handler_for_unit(ally.race_id, ally.name).on_ally_being_hit(
                    self, ally, unit, tgt, hr, is_super
                )
            superstar_after_hit(self, tgt, hr)
            if idx == 0:
                # R33: 暴击蓄力/暴击乏力在群攻时仅对第一个目标生效
                unit.statuses = [
                    s for s in unit.statuses
                    if not (s.name in ("暴击蓄力", "暴击乏力") and s.timing_unit == "casts")
                ]

        if normal_cast_gain_pending and not hits:
            # 目标全部已离场、未产生实际命中记录：保持旧行为。
            unit.vigour = min(130, unit.vigour + 50)
            normal_cast_gain_pending = False

        # 通灵加魂：尚未接入官方专属聚魂规则的通灵师按目标数兜底加魂
        soul_state = self.souls.get(unit.team_id)
        if soul_state is not None and actual_targets and soul_state.rule.pbid not in (220467, 220475, 220482, 220483, 220485, 220486, 220489):
            self.add_soul(unit.team_id, len(actual_targets), f"{unit.name}出手命中{len(actual_targets)}目标")

        if newly_dead:
            self._handle_true_deaths(newly_dead)

        if actual_targets and wuji_instant_kill and spec.kind == DamageKind.ATTACK:
            for index, status in enumerate(unit.statuses):
                if status.name == "瞬杀":
                    unit.statuses.pop(index)
                    break

        handler.on_after_cast(self, unit, is_super, hits)
        hero_fx.on_after_cast(self, unit, is_super, hits)
        self._apply_desire_extra_damage(unit)
        self._apply_extra_damage_statuses(unit)
        if unit.is_elite and unit.transformed_from is not None:
            get_handler_for_unit(unit.transformed_from).on_after_cast(self, unit, is_super, hits)

        # 挑战关卡：精英出手后给低血2位回血；异职业队友出手给精英1次连携
        if self.challenge:
            if unit.is_elite and self.challenge.elite_after_cast_heal_lowest2 > 0:
                for ally in self.sides[unit.team_id].min_hp_targets(2):
                    ally.apply_heal(self.challenge.elite_after_cast_heal_lowest2)
            elif unit.team_id == 1 and not unit.is_elite and self.challenge.elite_combo_on_diff_role:
                elite = next((u for u in self.sides[1].alive_units() if u.is_elite), None)
                if elite is not None:
                    r_u, r_e = unit.base_role(), elite.base_role()
                    if r_u and r_e and r_u != r_e:
                        self.grant_combo(elite, source_id=unit.uid, mode="chain")

        # 清理按次消耗的[暴击蓄力]/[暴击乏力]
        unit.statuses = [s for s in unit.statuses if s.timing_unit != "casts"]

        # R16: 出手前持有的[连携储备]在本次出手后转为 direct 连携
        if pre_combo_reserve > 0 and unit.alive and not getattr(self, "_in_order_assist", False):
            take_cnt = min(pre_combo_reserve, unit.combo_reserve)
            if take_cnt > 0:
                later_reserve = unit.combo_reserve - take_cnt
                unit.combo_reserve = take_cnt
                self.trigger_combo_reserve(unit)
                unit.combo_reserve += later_reserve

        self.log.steps.append(
            StepEvent(
                big_round=self.current_big_round,
                pr=pr,
                team_id=unit.team_id,
                actor_uid=unit.uid,
                actor_name=unit.name,
                is_super=is_super,
                fbs=fbs,
                is_resonance=is_resonance,
                hits=hits,
                actor_race_id=unit.race_id,
                attack_type=attack_type,
                support_only=spec.support_only,
                skill_id=self._cast_skill_id(borrowed_form or unit, is_super),
                state_after=self._trace_unit_states(),
            )
        )

        if not getattr(self, "_in_order_assist", False) and unit.race_id != 7356:
            for ally in list(self.sides[unit.team_id].alive_units()):
                get_handler_for_unit(ally.race_id, ally.name).on_ally_after_cast(
                    self, ally, unit, is_super, hits
                )
            for spirit in list(self.sides[unit.team_id].units):
                if spirit.race_id == 7356 and not spirit.is_phantom:
                    get_handler_for_unit(spirit.race_id, spirit.name).on_ally_after_cast(
                        self, spirit, unit, is_super, hits
                    )

        if unit.race_id != 7356:
            for ally in list(self.sides[unit.team_id].alive_units()):
                get_handler_for_unit(ally.race_id, ally.name).on_team_cast_completed(
                    self, ally, unit, is_super
                )

        # [战神领域]：每位精灵每个大回合出手后，雷（含阵亡）获得 1 点[战意]
        seen_map = getattr(self, "_lei_domain_acted", None)
        if seen_map is None:
            seen_map = {}
            self._lei_domain_acted = seen_map
        br_set = seen_map.setdefault(self.current_big_round, set())
        act_key = (unit.team_id, unit.uid)
        if act_key not in br_set:
            br_set.add(act_key)
            for side_u in self.sides.values():
                for lu in side_u.units:
                    if "战神领域" in lu.flags:
                        lu.skill_budgets["lei_zhanyi"] = lu.skill_budgets.get("lei_zhanyi", 0) + 1

        # 通用神使机制：携神者每次出手后，其绑定的神使立即出手一次（不占阵型与出手机会）
        if (
            not unit.is_envoy
            and not getattr(self, "_in_envoy_followup", False)
            and self._check_winner() is None
        ):
            envoys = [
                e for e in self.sides[unit.team_id].units
                if e.is_envoy and e.envoy_owner_uid == unit.uid and e.hp > 0 and not e.unentered_dead
            ]
            if envoys:
                envoy = envoys[0]
                if not envoy.summoned_entered:
                    envoy.summoned_entered = True
                    self.log.events.append(f"{unit.name}携神出手: T{unit.team_id} {envoy.name}")
                self._in_envoy_followup = True
                try:
                    self._execute_cast(envoy, is_resonance=False)
                finally:
                    self._in_envoy_followup = False

    @staticmethod
    def _clear_revive_vigour_guards(units) -> None:
        """当步受击结算结束时 discard 复生降气势豁免 flag。

        官方口径：复生只豁免「触发复生的那一受击步」附带的降气势，气势原值保留；
        该步结束后豁免必须立即失效，恢复单位下一次出手照常耗气（回放34 rec0 rl8
        0:3277 放完 si=206874 后 cn.avg=0 即为该口径）。
        """
        for u in units:
            if u is None:
                continue
            u.flags.discard(REVIVE_VIGOUR_GUARD_FLAG)
            u.flags.discard(IMMUNE_VIGOUR_DOWN_FLAG)

    @staticmethod
    def _cast_skill_id(unit: Unit, is_super: bool) -> Optional[int]:
        if unit.is_elite and unit.transformed_from is not None:
            return (200000 if is_super else 100000) + unit.transformed_from
        return unit.skill_ids.get("super" if is_super else "normal")

    def _trace_unit_states(self) -> Dict[str, Dict[str, float]]:
        if not self.trace_states:
            return {}
        return {
            f"{unit.team_id}:{unit.uid}": {"hp": unit.hp, "shield": unit.shield_att, "vigour": unit.vigour}
            for side in self.sides.values() for unit in side.units if unit.race_id != 7356
        }

    def _tick_statuses_on_full_turn_end(self, ended_team_id: int) -> None:
        """
        R68 & R07 & R22 & R37 & C26:
          1. 先执行回血/复生（on_full_turn_end）；
          2. 再结算[热血焚火] 75% 毁灭伤害（先加后减，死后不触发，末回合先跳伤再移除）；
          3. 最后扣减存活单位的完整回合状态计数（死亡单位暂停不扣减）。
        """
        for tid in (0, 1):
            for u in list(self.sides[tid].units):
                if u.alive or u.race_id in (6984, 6985, 6986, 6987, 7355, 7433):
                    get_handler_for_unit(u.race_id, u.name).on_full_turn_end(self, u, ended_team_id)

        for u in self.sides[ended_team_id].alive_units():
            for s in list(u.statuses):
                if s.name == "热血焚火" and u.alive:
                    caster = None
                    if s.source_unit_id is not None:
                        source_team = s.source_team_id if s.source_team_id is not None else 1 - ended_team_id
                        for cand in self.sides[source_team].units:
                            if cand.uid == s.source_unit_id:
                                caster = cand
                                break
                    if caster is not None:
                        hr = strike(caster, u, 75.0, kind=DamageKind.DESTROY, rng=self.rng)
                        if hr.died:
                            self._handle_true_deaths([u])

        for tid in (0, 1):
            for u in self.sides[tid].alive_units():
                if tid != ended_team_id and u.focus and u.focus_enemy_pr_left is not None:
                    u.focus_enemy_pr_left -= 1
                    if u.focus_enemy_pr_left <= 0:
                        u.focus = None
                        u.focus_enemy_pr_left = None
                if (u.focus and u.focus_full_turns_left is not None
                        and u.focus_full_turn_team_id == ended_team_id):
                    if u.skill_budgets.pop("focus_full_turn_skip_tick", 0):
                        pass
                    else:
                        u.focus_full_turns_left -= 1
                        if u.focus_full_turns_left <= 0:
                            u.focus = None
                            u.focus_enemy_pr_left = None
                            u.focus_full_turns_left = None
                            u.focus_full_turn_team_id = None
                kept: List[StatusInstance] = []
                for s in u.statuses:
                    should_tick = (
                        (s.timing_unit == "own_full_turn" and tid == ended_team_id)
                        or (s.timing_unit == "enemy_full_turn" and tid != ended_team_id)
                        or (s.timing_unit == "own_pr" and tid == ended_team_id)
                        or (s.timing_unit == "enemy_pr" and tid != ended_team_id)
                    )
                    if should_tick and s.remaining_turns is not None:
                        if s.just_applied_this_turn and not s.applied_before_cast:
                            s.just_applied_this_turn = False
                            kept.append(s)
                        else:
                            s.just_applied_this_turn = False
                            s.remaining_turns -= 1
                            if s.remaining_turns > 0:
                                kept.append(s)
                    else:
                        s.just_applied_this_turn = False
                        kept.append(s)
                u.statuses = kept

    def _resolve_desire_on_cast(self, unit: Unit) -> None:
        """结算 5842 [欲望障目] 在目标出手时的分支。"""
        desire = next((s for s in unit.statuses if s.name == "欲望障目"), None)
        if desire is None:
            return
        unit.statuses = [s for s in unit.statuses if s is not desire]
        source_team = desire.source_team_id if desire.source_team_id is not None else 1 - unit.team_id
        source_uid = desire.source_unit_id
        if unit.hit_rate < 1.20:
            unit.add_status(
                StatusInstance(
                    name="强力混乱",
                    tier=EffectTier.HIGH,
                    polarity="high_neg",
                    source_unit_id=source_uid,
                    source_team_id=source_team,
                    remaining_turns=1,
                    timing_unit="own_full_turn",
                    independent=True,
                )
            )
        else:
            unit.add_status(
                StatusInstance(
                    name="伤害降低",
                    value=0.45,
                    tier=EffectTier.HIGH,
                    polarity="high_neg",
                    source_unit_id=source_uid,
                    source_team_id=source_team,
                    remaining_turns=1,
                    timing_unit="own_full_turn",
                    independent=True,
                )
            )
            unit.skill_budgets["shenyun_desire_source"] = source_uid

    def _apply_desire_extra_damage(self, unit: Unit) -> None:
        """5842 [额外伤害·Ⅳ]：出手后受到来源100%双攻最大值的固伤。"""
        source_uid = unit.skill_budgets.pop("shenyun_desire_source", None)
        if source_uid is None or not unit.alive:
            return
        source = next(
            (
                candidate
                for team in self.sides.values()
                for candidate in team.units
                if candidate.uid == source_uid
            ),
            None,
        )
        if source is None:
            return
        hr = strike(source, unit, 100.0, kind=DamageKind.FIXED, rng=self.rng)
        if hr.died:
            self._handle_true_deaths([unit])

    def _apply_extra_damage_statuses(self, unit: Unit) -> None:
        """结算通用[额外伤害]/[毁灭伤害]：持有者完整出手后逐层受来源的定额伤害。

        Ⅰ/Ⅱ/Ⅲ/Ⅳ对应来源双攻最大值的25%/50%/75%/100%；「毁灭伤害」
        走 DESTROY，额外伤害走 FIXED。状态的面板 value 只作展示，结算
        倍率以状态档位为准，避免没有填 value 的施加者漏掉伤害。
        """
        if not unit.alive:
            return
        tier_pct = {"Ⅰ": 25.0, "Ⅱ": 50.0, "Ⅲ": 75.0, "Ⅳ": 100.0}
        pending = [
            s for s in unit.statuses
            if s.name.startswith(("额外伤害·", "毁灭伤害·"))
            and s.name[-1] in tier_pct
        ]
        for status in pending:
            if not unit.alive:
                break
            unit.statuses = [s for s in unit.statuses if s is not status]
            source_uid = status.meta.get("source_uid", status.source_unit_id)
            source = next(
                (
                    candidate
                    for team in self.sides.values()
                    for candidate in team.units
                    if candidate.uid == source_uid
                ),
                None,
            )
            if source is None:
                continue
            kind = (
                DamageKind.DESTROY
                if status.name.startswith("毁灭伤害·")
                else DamageKind.FIXED
            )
            hr = strike(
                source,
                unit,
                tier_pct[status.name[-1]],
                kind=kind,
                rng=self.rng,
                defending_side=self.sides[unit.team_id],
            )
            if hr.died:
                self._handle_true_deaths([unit])

    def _pop_next_combo(self, last_actor_uid: Optional[int],
                       team_id: int) -> Tuple[Unit, ComboToken]:
        """R16/R18/R19: chain 优先 -> direct 自身优先 -> 其余按站位 1-9 顺位"""
        q_list = list(self._combo_queue)
        eligible = [i for i, (u, _) in enumerate(q_list)
                    if u.team_id == team_id]
        if not eligible:
            raise ValueError('No combo belongs to the current full-turn team')
        chosen_idx = None
        for idx in eligible:
            u, tok = q_list[idx]
            if tok.mode == "chain":
                chosen_idx = idx
                break
        if chosen_idx is None and last_actor_uid is not None:
            for idx in eligible:
                u, tok = q_list[idx]
                if tok.mode == "direct" and u.uid == last_actor_uid:
                    chosen_idx = idx
                    break
        if chosen_idx is None:
            chosen_idx = min(eligible, key=lambda i: q_list[i][0].slot_order)
        item = q_list.pop(chosen_idx)
        self._combo_queue = deque(q_list)
        return item

    def _drain_pr_queues(
        self,
        last_actor_uid: Optional[int],
        *,
        team_id: int,
        pr: int,
        is_resonance: bool,
    ) -> Optional[int]:
        """仅排空当前阵营的队列；敌回合获得的己方连携留待己方出手。"""
        steps_in_pr = 0
        while steps_in_pr < self.max_pr_steps:
            extra = next((u for u in self._extra_hit_queue if u.team_id == team_id), None)
            combo_pending = any(u.team_id == team_id for u, _ in self._combo_queue)
            callback_index = next(
                (i for i, (tid, _) in enumerate(self._post_cast_queue) if tid == team_id),
                None,
            )
            if extra is None and not combo_pending and callback_index is None:
                break
            if self._check_winner() is not None:
                break
            steps_in_pr += 1
            if extra is not None:
                u = extra
                self._extra_hit_queue.remove(u)
                if u.alive:
                    last_actor_uid = u.uid
                    self._execute_cast(u, fbs=False, pr=pr, is_resonance=is_resonance)
                continue

            if combo_pending:
                u, tok = self._pop_next_combo(last_actor_uid, team_id)
                if tok in u.combo_ready:
                    u.combo_ready.remove(tok)
                if not u.alive:
                    continue
                if tok.generation == "lingchu":
                    if self._lingchu_combo_used_this_pr >= 4:
                        continue
                    self._lingchu_combo_used_this_pr += 1
                last_actor_uid = u.uid
                form = next((other for other in self.sides[team_id].units
                             if other.uid == tok.contract_uid and other.is_contract), None)
                self._execute_cast(u, fbs=False, pr=pr, is_resonance=is_resonance, borrowed_form=form)
                continue

            tid, callback = self._post_cast_queue[callback_index]
            del self._post_cast_queue[callback_index]
            callback()
        return last_actor_uid

    def _run_full_turn(self, team_id: int, actor: Optional[Unit], *, is_resonance: bool = False) -> None:
        """执行 1 个完整回合（正常出手 + 连击 + 连携队列 + 回合末结算）"""
        if self._check_winner() is not None:
            return

        self.pr_counter[team_id] += 1
        pr = self.pr_counter[team_id]
        self.sides[team_id].decay_dodge_spirit_on_turn_start()
        self._last_turn_is_resonance = is_resonance
        self._extra_hit_queue.clear()
        self._post_cast_queue.clear()
        self._combo_queue = deque(
            (queued_unit, token)
            for queued_unit, token in self._combo_queue
            if queued_unit.alive and token in queued_unit.combo_ready
        )
        self._lingchu_combo_used_this_pr = 0

        # [超级蓄能]在上一个己阵完整回合结束时获得，等下一位己方精灵
        # 出手后触发连携；这样不会把“回合结束后获得”回填到已结算的队列。
        for u in self.sides[team_id].alive_units(include_envoy=True):
            if u.skill_budgets.pop("chaoneng_dream_combo_pending", 0):
                self.grant_combo(u, source_id=u.uid, mode="direct")
            if u.skill_budgets.pop("resonance_combo_pending", 0):
                self.grant_combo(u, source_id=u.uid, mode="direct")
            if u.skill_budgets.pop("round_start_combo_pending", 0):
                if self.grant_combo(u, source_id=u.uid, mode="direct"):
                    u.combo_ready[-1].pre_turn = True

        for tid in (0, 1):
            for u in self.sides[tid].units:
                u.pr_damage_taken = 0.0
                if tid == team_id:
                    u.full_turn_casts = 0

        last_actor_uid: Optional[int] = None
        if actor is not None and actor.alive:
            last_actor_uid = actor.uid
            self._execute_cast(actor, fbs=not is_resonance, pr=pr, is_resonance=is_resonance)

        last_actor_uid = self._drain_pr_queues(last_actor_uid, team_id=team_id,
                                              pr=pr, is_resonance=is_resonance)

        self._complete_full_turn(team_id, actor, last_actor_uid)

    def _complete_full_turn(
        self,
        team_id: int,
        actor: Optional[Unit],
        last_actor_uid: Optional[int],
    ) -> None:
        """Apply the shared end-of-turn hooks and clocks after all turn queues drain."""
        hero_fx.on_full_turn_end(self, team_id, actor)
        self._tick_statuses_on_full_turn_end(team_id)
        for unit in self.sides[team_id].units:
            unit.cleanse_by_tier(("灵力迷惑", "强力迷惑"))
        self._settle_jieshen_lingli(team_id)
        self._settle_jieshen_lingli(1 - team_id)
        self._settle_turn_end_soul(team_id, last_actor_uid)
        if team_id == 0 and self.challenge and self.challenge.elite_transform_on_player_turn_end and last_actor_uid is not None:
            last_actor = next((u for u in self.sides[0].units if u.uid == last_actor_uid), None)
            elite = next((u for u in self.sides[1].alive_units() if u.is_elite), None)
            if last_actor is not None and elite is not None:
                elite.transformed_from = last_actor.skill_budgets.get("active_form_race_id", last_actor.race_id)
                elite.role = last_actor.role
        self._finish_critical_growth_turn()
        self.last_full_turn_team = team_id
        if self.trace_states and self.log.steps:
            last_step = self.log.steps[-1]
            if (last_step.team_id == team_id and last_step.big_round == self.current_big_round
                    and last_step.pr == self.pr_counter[team_id]):
                last_step.state_after_full_turn = self._trace_unit_states()

    def _settle_jieshen_lingli(self, team_id: int) -> None:
        for unit in self.sides[team_id].alive_units():
            if unit.race_id not in (7545, 7546):
                continue
            points = unit.skill_budgets.get("jieshen_lingli", 0)
            if points < 2:
                continue
            unit.skill_budgets["jieshen_lingli"] = points - 2
            self.add_soul(1 - team_id, -4, f"{unit.name}解神灵力-4魂")
            self._jieshen_confuse_pending.add(1 - team_id)

    def _settle_turn_end_soul(self, team_id: int, last_actor_uid: Optional[int]) -> None:
        turn_soul = self.souls.get(team_id)
        if not turn_soul:
            return
        if (turn_soul.rule.pbid == 220483 and self.challenge is None
                and turn_soul.counter_mult_acc >= 600.0):
            gain = int(turn_soul.counter_mult_acc // 100)
            turn_soul.counter_mult_acc -= gain * 100
            self.add_soul(team_id, gain, f"究完整出手克制伤+{gain}魂")
        if turn_soul.rule.pbid in (220482, 220483):
            wuji_cnt = sum(1 for u in self.sides[team_id].alive_units()
                           if u.entry_snapshot.get("attr", u.attr) in ("27", "神无极"))
            if wuji_cnt > 0:
                gain = min(3, wuji_cnt)
                self.add_soul(team_id, gain, f"究回合末神无极+{gain}魂")
        elif turn_soul.rule.pbid == 220467:
            casts = sum(u.full_turn_casts for u in self.sides[team_id].units)
            gain = (0, 0, 2, 5, 8, 12)[min(casts, 5)]
            self.add_soul(team_id, gain, f"昆仑回合末{casts}次出手+{gain}魂")
        elif turn_soul.rule.pbid == 220489 and last_actor_uid is not None:
            miya_attrs = {"28", "25", "23", "27", "神幻", "神光", "神火", "神无极"}
            if any(u.attr in miya_attrs for u in self.sides[team_id].units if u.full_turn_casts > 0):
                self.add_soul(team_id, 6, "弥娅回合末+6魂")
        elif turn_soul.rule.pbid == 220486 and last_actor_uid is not None:
            kunwu_attrs = {"23", "21", "22", "27", "神火", "神草", "神水", "神无极"}
            if any(u.attr in kunwu_attrs for u in self.sides[team_id].units if u.full_turn_casts > 0):
                self.add_soul(team_id, 5, "昆吾回合末+5魂")
        elif turn_soul.rule.pbid == 220485 and last_actor_uid is not None:
            riyue_attrs = {"25", "24", "26", "27", "神光", "神暗", "神灵", "神无极"}
            if any(u.attr in riyue_attrs for u in self.sides[team_id].units if u.full_turn_casts > 0):
                self.add_soul(team_id, 5, "诺雅回合末+5魂")

    def _finish_critical_growth_turn(self) -> None:
        """截图：第10、20个双方完整回合结束时永久+20%，连击不另计。"""
        self.completed_full_turns += 1
        if self.completed_full_turns not in (10, 20):
            return
        for side in self.sides.values():
            for unit in side.alive_units():
                if (unit.team_id, unit.uid) in self._entry_crit_growth_units:
                    unit.crit_rate += 0.20
                    self.log.events.append(f"溯灵暴击: T{unit.team_id} uid={unit.uid} 完整回合={self.completed_full_turns} +20%")

    def _try_trigger_resonance_chain(self) -> None:
        """
        R48 & R49:
          - 完整回合全部结算完毕后才检查通灵之魂；
          - 双方同时满魂时，由上一个完整回合的对方先通灵（交替优先）；
          - 通灵时解除自身所有疗愈衰减与无法回血，按纯背包基础血量 30% 加灵盾或 20% 向下取整复活。
        """
        guard = 0
        while guard < 12:
            guard += 1
            if self._check_winner() is not None:
                break
            s0 = self.souls.get(0)
            s1 = self.souls.get(1)
            r0 = s0.can_trigger(self.last_full_turn_team == 0) if s0 else False
            r1 = s1.can_trigger(self.last_full_turn_team == 1) if s1 else False
            if not r0 and not r1:
                break
            # 若敌我双方已有一方彻底团灭且团灭方无法靠通灵复活，则结束
            if len(self.sides[0].alive_units()) == 0 and not r0:
                break
            if len(self.sides[1].alive_units()) == 0 and not r1:
                break

            if r0 and r1:
                chosen_tid = 1 if self.last_full_turn_team == 0 else 0
            else:
                chosen_tid = 0 if r0 else 1

            soul = self.souls[chosen_tid]
            assert soul is not None
            self._last_soul_spent = soul.consume_for_trigger()

            owner = None
            if soul.owner_uid is not None:
                for u in self.sides[chosen_tid].units:
                    if u.uid == soul.owner_uid:
                        owner = u
                        break
            if owner is not None:
                owner.statuses = [s for s in owner.statuses if s.name != "命运骤临"]
                # R05: 通灵时立即解除自身所有疗愈衰减与无法回血
                owner.cleanse_by_tier(("疗愈衰减", "无法回血"), max_tier=EffectTier.LINGCHU)
                if owner.hp <= 0:
                    healed_amt = owner.apply_heal(
                        owner.base_hp_max * soul.rule.death_revive_pct,
                        is_revive=True,
                        revive_tier=EffectTier.LINGCHU,
                        cleanses_no_heal=True,
                        floor_mode=True,  # R51: 战报实锤 20% 向下取整
                    )
                    hero_fx.on_heal(self, owner, healed_amt)
                else:
                    owner.shield_att += float(round(owner.base_hp_max * soul.rule.shield_pct))
                get_handler_for_unit(owner.race_id, owner.name).on_resonance(self, owner)
                for ally in self.sides[chosen_tid].units:
                    get_handler_for_unit(ally.race_id, ally.name).on_ally_resonance(self, ally, owner)

            if soul.rule.extra_action and owner is not None and owner.alive:
                self._run_full_turn(chosen_tid, owner, is_resonance=True)
            else:
                self.last_full_turn_team = chosen_tid

    def run(self) -> BattleLog:
        self._phase_battle_enter()
        first_team = 0 if self.speeds[0] >= self.speeds[1] else 1
        second_team = 1 - first_team
        self.log.first_team = first_team

        for br_idx in range(1, self.max_big_rounds + 1):
            self.log.big_rounds_played = br_idx
            self._phase_big_round_start(br_idx)
            if self._check_winner() is not None:
                break

            seqs = {
                first_team: self.sides[first_team].action_sequence(include_dead=True),
                second_team: self.sides[second_team].action_sequence(include_dead=True),
            }
            idxs = {first_team: 0, second_team: 0}
            acted_uids: set[tuple[int, int]] = set()
            next_team = first_team

            def _pop_next(tid: int) -> Optional[Unit]:
                seq = seqs[tid]
                while idxs[tid] < len(seq):
                    cand = seq[idxs[tid]]
                    idxs[tid] += 1
                    if (cand.team_id, cand.uid) not in acted_uids and cand.alive:
                        acted_uids.add((cand.team_id, cand.uid))
                        return cand
                return None

            while self._check_winner() is None:
                active_team = next_team
                actor = _pop_next(active_team)
                if actor is None:
                    active_team = 1 - next_team
                    actor = _pop_next(active_team)
                if actor is None:
                    break
                self._run_full_turn(active_team, actor)
                self._try_trigger_resonance_chain()
                if self._check_winner() is not None:
                    break
                while getattr(self, "_battle_frenzy_team", None) is not None and self._check_winner() is None:
                    ft = self._battle_frenzy_team
                    self._battle_frenzy_team = None
                    next_u = next((ux for ux in seqs[ft] if (ux.team_id, ux.uid) not in acted_uids and ux.alive), None)
                    if next_u is not None:
                        acted_uids.add((next_u.team_id, next_u.uid))
                        self._run_full_turn(ft, next_u)
                        self._try_trigger_resonance_chain()
                if self._check_winner() is not None:
                    break
                next_team = (
                    1 - self.last_full_turn_team
                    if self.last_full_turn_team is not None
                    else (1 - active_team)
                )

            # 挑战关卡：大回合末精英额外末位完整回合
            if self._check_winner() is None and self.challenge and self.challenge.elite_profile:
                extra_turns = self.challenge.elite_profile.end_of_round_extra_turns
                for _ in range(extra_turns):
                    elite = next((u for u in self.sides[1].alive_units() if u.is_elite), None)
                    if elite is None or self._check_winner() is not None:
                        break
                    self._run_full_turn(1, elite)
                    self._try_trigger_resonance_chain()
                    if self._check_winner() is not None:
                        break

            if self._check_winner() is not None:
                break

            # R07: 大回合末对存活单位扣减 big_round 状态计数（死亡暂停不扣）
            for tid in (0, 1):
                for u in self.sides[tid].alive_units():
                    kept_br: List[StatusInstance] = []
                    for s in u.statuses:
                        if s.timing_unit == "big_round" and s.remaining_turns is not None:
                            s.remaining_turns -= 1
                            if s.remaining_turns > 0:
                                kept_br.append(s)
                            elif s.name == "秩序灵力·属性变化":
                                u.attr = s.meta["original_attr"]
                        else:
                            kept_br.append(s)
                    u.statuses = kept_br

        winner = self._check_winner()
        if winner is None:
            self.log.events.append(f"达到最大大回合上限({self.max_big_rounds})，判防守方(T1)胜")
            winner = 1
        self.log.winner = winner
        return self.log

"""Team hero-skill technical effects (战报 players[].hs).

Only effects with a cached client description are implemented. The +50000
stat / 25% / 20% attribute part of lingchu hero skills is handled elsewhere
(data_loader hero flags and trial_stats auras); this module adds the
conditional "技能效果" part.

307517 时轮溯宇 (SkillConfigSimple9999.as):
  己阵使用神光、神暗、神灵、神无极精灵大于等于4位且包含神属性种类大于等于3种时触发：
  大回合开始时，灵初王者诺亚获得[抢占先机]，且下1次出手前，令攻击目标获得
  [凰临印记]（持续1个大回合）
[凰临印记] (BWIKI 词条百科):
  受到攻击后，防暴率降低30%（可叠加3次；移除时恢复）；死亡时，令自身同纵列的
  其他精灵获得防暴率降低60%（持续2次受击）

307616 碧穹王誓 (skill_text.json):
  己阵使用神草、神水、神火、神无极精灵大于等于4位且包含神属性种类大于等于3种时触发：
  己阵精灵在大回合内合计受到2000%倍率的攻击伤害与毁灭伤害后，令己阵所有精灵获得
  [伤害提升·60%]（持续6个己阵完整回合；每个大回合仅触发1次）

306553 裂空炎狱 (skill_text.json):
  己阵使用神平衡精灵大于等于5位时触发：大回合开始时，站位最前的3位存活神平衡精灵
  获得1次[裂空炎狱]
[裂空炎狱] (BWIKI 词条百科):
  完整出手后，令敌阵生命值最少的1位精灵受到自身100%双攻最大值的毁灭伤害（若自身
  同横排所有精灵都存活，则强化至200%）
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Iterable, List, Optional

from .models import DamageKind, EffectTier, ReviveCharge, StatusInstance, Unit, normalize_attr

if TYPE_CHECKING:
    from .runner import BattleEngine

NOAH_HERO_SKILL = 307517
NOAH_RACE_IDS = frozenset({7517, 7518, 7519, 7520, 7521, 7522})
NOAH_ATTRS = frozenset({"神光", "神暗", "神灵", "神无极"})
MARK = "凰临印记"
MARK_SPREAD = "凰临印记·扩散"
PENDING_KEY = "hero_307517_mark_pending"

BIQIONG_HERO_SKILL = 307616
BIQIONG_ATTRS = frozenset({"神草", "神水", "神火", "神无极"})
BIQIONG_THRESHOLD_PCT = 2000.0
BIQIONG_BOOST = 0.60
BIQIONG_TURNS = 6

LIEKONG_HERO_SKILL = 306553
LIEKONG = "裂空炎狱"
LIEKONG_ROLE = "神平衡"

SHENGMO_HERO_SKILL = 306853
SHENGMO_ATTRS = frozenset({"神光", "神无极"})

LONGSHEN_HERO_SKILL = 307434
LONGSHEN_RACE_ID = 7434

YISA_HERO_SKILL = 307006
YISA_ATTRS = frozenset({"神灵", "神无极"})


def yisa_condition_met(units: Iterable[Unit]) -> bool:
    return sum(1 for u in _used_units(units) if normalize_attr(u.attr) in YISA_ATTRS) >= 5


def on_heal(engine: "BattleEngine", healed_unit: Unit, amount: float) -> None:
    if amount <= 0:
        return
    tid = healed_unit.team_id
    if engine.hero_skills.get(tid) != YISA_HERO_SKILL:
        return
    side = engine.sides[tid]
    if not yisa_condition_met(side.units):
        return
    st = _state(engine)
    cnt_map = st.setdefault("yisa_heal_cnt", {})
    key = (tid, engine.current_big_round)
    if cnt_map.get(key, 0) >= 2:
        return
    soul = engine.souls.get(tid)
    owner_uid = soul.owner_uid if soul is not None else None
    target_soul = next((u for u in side.alive_units() if u.uid == owner_uid), None)
    if target_soul is None:
        target_soul = next((u for u in side.alive_units() if "神通灵师" in u.role), None)
    if target_soul is not None:
        cnt_map[key] = cnt_map.get(key, 0) + 1
        target_soul.block_point += 400.0
        engine.log.events.append(f"法则重构: T{tid} uid={target_soul.uid} +400格挡之力")


def shengmo_condition_met(units: Iterable[Unit]) -> bool:
    return sum(1 for u in _used_units(units) if normalize_attr(u.attr) in SHENGMO_ATTRS) >= 4


def grant_shengmo_protection(engine: "BattleEngine", team_id: int, charges: int = 3) -> None:
    st = _state(engine)
    if st.setdefault("shengmo_granted", {}).get(team_id):
        return
    st["shengmo_granted"][team_id] = True
    st.setdefault("shengmo_charges", {})[team_id] = charges
    engine.sides[team_id].team_immunity += charges
    engine.log.events.append(f"圣魔护佑: T{team_id} 获得{charges}次团队免疫")


def consume_shengmo_protection(engine: "BattleEngine", team_id: int) -> bool:
    st = _state(engine)
    charges = st.get("shengmo_charges", {}).get(team_id, 0)
    if charges > 0:
        st["shengmo_charges"][team_id] = charges - 1
        return True
    return False


def _is_noah(u: Unit) -> bool:
    return u.race_id in NOAH_RACE_IDS or "擎穹凰临" in u.name


def _used_units(units: Iterable[Unit]) -> List[Unit]:
    """己阵“使用”的精灵：排除契约兽、使者和7356伴生体。"""
    return [u for u in units if not u.is_contract and not u.is_envoy and u.race_id != 7356]


def _attr_condition(units: Iterable[Unit], allowed: frozenset) -> bool:
    picked = [a for a in (normalize_attr(u.attr) for u in _used_units(units)) if a in allowed]
    return len(picked) >= 4 and len(set(picked)) >= 3


def noah_condition_met(units: Iterable[Unit]) -> bool:
    return _attr_condition(units, NOAH_ATTRS)


def biqiong_condition_met(units: Iterable[Unit]) -> bool:
    return _attr_condition(units, BIQIONG_ATTRS)


def liekong_condition_met(units: Iterable[Unit]) -> bool:
    return sum(1 for u in _used_units(units) if u.base_role() == LIEKONG_ROLE) >= 5


def _state(engine: "BattleEngine") -> dict:
    st = getattr(engine, "_hero_state", None)
    if st is None:
        st = {"biqiong_fired_round": {}}
        engine._hero_state = st
    return st


def on_big_round_start(engine: "BattleEngine", team_id: int) -> None:
    hs = engine.hero_skills.get(team_id)
    side = engine.sides[team_id]
    if hs == NOAH_HERO_SKILL:
        if not noah_condition_met(side.units):
            return
        for u in side.alive_units():
            if _is_noah(u):
                if not u.has_status("抢占先机"):
                    u.add_status(StatusInstance("抢占先机", tier=EffectTier.LINGCHU))
                u.skill_budgets[PENDING_KEY] = 1
    elif hs == BIQIONG_HERO_SKILL:
        for u in side.units:
            u.big_round_mult_taken = 0.0
    elif hs == LIEKONG_HERO_SKILL:
        if not liekong_condition_met(side.units):
            return
        cands = sorted((u for u in side.alive_units() if u.base_role() == LIEKONG_ROLE),
                       key=lambda u: (u.x, u.y, u.uid))
        for u in cands[:3]:
            u.add_status(StatusInstance(LIEKONG, stacks=1, tier=EffectTier.LINGCHU,
                                        polarity="lingchu_pos", independent=False))
    elif hs == SHENGMO_HERO_SKILL and engine.current_big_round <= 1:
        if shengmo_condition_met(side.units):
            grant_shengmo_protection(engine, team_id, 3)
    elif hs == LONGSHEN_HERO_SKILL and engine.current_big_round <= 1:
        st = _state(engine)
        granted = st.setdefault("longshen_granted", {})
        if not granted.get(team_id):
            granted[team_id] = True
            ls = next((u for u in side.alive_units() if u.race_id == LONGSHEN_RACE_ID), None)
            if ls is not None:
                front_ally = next(
                    (u for u in side.alive_units() if u.y == ls.y and u.x == ls.x - 1),
                    None,
                )
                if front_ally is not None:
                    front_ally.death_revives.append(
                        ReviveCharge(
                            name="死亡复生·40%",
                            pct=0.40,
                            source_base_hp=front_ally.base_hp_max,
                            tier=EffectTier.HIGH,
                            cleanses_no_heal=True,
                            is_death_revive=True,
                        )
                    )
                    front_ally.add_status(
                        StatusInstance(
                            name="暴击蓄力",
                            value=1.0,
                            tier=EffectTier.LINGCHU,
                            polarity="lingchu_pos",
                            remaining_turns=1,
                            timing_unit="casts",
                        )
                    )
                    engine.log.events.append(f"剑纵星澜: T{team_id} uid={front_ally.uid} 获得死亡复生40%+暴击蓄力100%")


def on_before_cast(engine: "BattleEngine", unit: Unit, targets: Iterable[Unit]) -> None:
    if not unit.skill_budgets.pop(PENDING_KEY, 0):
        return
    for t in {id(t): t for t in targets}.values():
        if t.alive and t.team_id != unit.team_id and not t.has_status(MARK):
            # value 记录已叠加的防暴降低次数（0..3）
            t.add_status(StatusInstance(MARK, value=0.0, tier=EffectTier.LINGCHU,
                                        polarity="lingchu_neg", source_unit_id=unit.uid,
                                        remaining_turns=1, timing_unit="big_round"))
            engine.log.events.append(f"凰临印记: T{t.team_id} uid={t.uid}")


def on_after_hit(engine: "BattleEngine", tgt: Unit, hit: bool) -> None:
    check_biqiong(engine, tgt.team_id)
    if not hit:
        return
    for s in tgt.statuses:
        if s.name == MARK and s.value < 3:
            s.value += 1
    kept = []
    for s in tgt.statuses:
        if s.name == MARK_SPREAD and s.remaining_turns is not None:
            s.remaining_turns -= 1
            if s.remaining_turns <= 0:
                continue
        kept.append(s)
    tgt.statuses = kept


def on_death(engine: "BattleEngine", dead: Unit) -> None:
    if not dead.has_status(MARK):
        return
    for u in engine.sides[dead.team_id].alive_units():
        if u is not dead and u.x == dead.x:
            u.add_status(StatusInstance(MARK_SPREAD, value=0.60, tier=EffectTier.LINGCHU,
                                        polarity="lingchu_neg", remaining_turns=2,
                                        timing_unit="hits"))


def anti_crit_penalty(tgt: Unit) -> float:
    pen = sum(0.30 * min(3, int(s.value)) for s in tgt.statuses if s.name == MARK)
    pen += sum(s.value for s in tgt.statuses if s.name == MARK_SPREAD)
    return pen


def record_mult_taken(tgt: Unit, kind: DamageKind, mult_pct: float, dodged: bool) -> None:
    """由 damage.strike / 溅射调用：累计本大回合受到的攻击/毁灭伤害倍率（闪避不计）。"""
    if not dodged and kind in (DamageKind.ATTACK, DamageKind.DESTROY) and mult_pct > 0:
        tgt.big_round_mult_taken += mult_pct


def check_biqiong(engine: "BattleEngine", team_id: int) -> bool:
    """307616：己阵本大回合合计受到 >=2000% 倍率后全队[伤害提升·60%]，每大回合1次。"""
    if engine.hero_skills.get(team_id) != BIQIONG_HERO_SKILL:
        return False
    side = engine.sides[team_id]
    fired = _state(engine)["biqiong_fired_round"]
    if fired.get(team_id) == engine.current_big_round or not biqiong_condition_met(side.units):
        return False
    if sum(u.big_round_mult_taken for u in side.units) < BIQIONG_THRESHOLD_PCT:
        return False
    fired[team_id] = engine.current_big_round
    for u in side.alive_units():
        s = StatusInstance("伤害提升", value=BIQIONG_BOOST, tier=EffectTier.LINGCHU, polarity="lingchu_pos",
                           remaining_turns=BIQIONG_TURNS, timing_unit="own_full_turn",
                           meta={"source": "hero_307616"})
        # 若在己阵完整回合中获得，本回合末不计入持续回合
        s.just_applied_this_turn = True
        u.add_status(s)
    engine.log.events.append(f"碧穹王誓: T{team_id} 全队伤害提升60%（大回合{engine.current_big_round}）")
    return True


def _row_all_alive(engine: "BattleEngine", unit: Unit) -> bool:
    row = [u for u in engine.sides[unit.team_id].units
           if u.y == unit.y and u.summoned_entered and not u.is_phantom and u.race_id != 7356]
    return all(u.alive for u in row)


def on_full_turn_end(engine: "BattleEngine", team_id: int, actor: Optional[Unit]) -> None:
    """完整回合（出手+连击+连携）结算后、状态计时前调用。"""
    if (actor is not None and actor.team_id == team_id and actor.alive and actor.full_turn_casts > 0
            and engine.hero_skills.get(team_id) == LIEKONG_HERO_SKILL):
        st = next((s for s in actor.statuses if s.name == LIEKONG), None)
        if st is not None:
            st.stacks -= 1
            if st.stacks <= 0:
                actor.statuses.remove(st)
            pool = engine.sides[1 - team_id].min_hp_targets(1)
            if pool and engine._check_winner() is None:
                from .damage import strike
                tgt = pool[0]
                pct = 200.0 if _row_all_alive(engine, actor) else 100.0
                hr = strike(actor, tgt, pct, kind=DamageKind.DESTROY, rng=engine.rng)
                engine.log.events.append(f"裂空炎狱: T{team_id} uid={actor.uid} -> uid={tgt.uid} {pct:.0f}% {hr.to_hp:.0f}")
                if hr.died:
                    engine._handle_true_deaths([tgt])
    for tid in (0, 1):
        check_biqiong(engine, tid)

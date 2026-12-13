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

307605 王血不朽·薇斯佩拉 (skill_text.json['skills']['307605']):
  属性效果（+50000面板 / 伤害提升25% / 受伤降低20%）由 trial_stats.apply_trial_team_auras
  单独生效，本模块**不重复挂 setattr / hero_atk_boost / hero_dmg_red**（否则双重计减）。
  技能效果：己阵 神火+神无极 >= 5 位时触发——进入战斗时令己阵所有精灵获得[血冠眷属]
  （持续3个大回合）并获得暴击率提升20%，令灵初薇斯佩拉获得[万血之冠]（持续3个大回合）。
[血冠眷属] (bwiki_glossary.sections.lingchu_exclusive):
  出手后，获得等于本次攻击伤害倍率的[血冠灵力]（非神火精灵获得量减半；上限1200点，
  每个大回合开始时重置）。
[万血之冠] (同词条):
  己阵完整回合结束后，可消耗2000点[血冠灵力]（自身死亡则4000点），令己阵生命值最低的
  2位精灵（优先神盾、神平衡）恢复其75%基础生命上限。
[血冠之力]（同词条，本模块可选部分）：灵力3点→国王优先打后排末位；5点→全队
  [固伤提升·2000]。当前仅提供 watcher 常量与判定，不影响结算。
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

DIMENSION_HERO_SKILL = 307502
DIMENSION_ATTRS = frozenset({"神光", "神无极"})
DIMENSION_RACE_IDS = frozenset({7502, 7503, 7504, 7530})

BUDONG_HERO_SKILL = 306641


# ---- 307605 王血不朽·薇斯佩拉（[血冠眷属] / [万血之冠] 灵力机制） ----
WEISIPEILA_HERO_SKILL = 307605
WEISIPEILA_ATTRS = frozenset({"神火", "神无极"})
WEISIPEILA_THRESHOLD = 5
WEISIPEILA_POOL_CAP = 1200.0
WEISIPEILA_COST = 2000.0
WEISIPEILA_COST_DEAD = 4000.0
WEISIPEILA_HEAL_PCT = 0.75
WEISIPEILA_DURATION = 3
WEISIPEILA_CRIT_BOOST = 0.20
WEISIPEILA_RACE_IDS = frozenset({7605, 7606, 7631})
WEISIPEILA_KING_RACE_ID = 7605           # 灵初国王·薇斯佩拉本体
WEISIPEILA_KING_NAME = "薇斯佩拉"
WEISIPEILA_LINGCHU = "灵初"
XUEGUAN_DEPENDANT = "血冠眷属"
XUEGUAN_CROWN = "万血之冠"
XUEGUAN_SHIELD_BALANCE = frozenset({"神盾", "神平衡"})
XUEGUAN_HEAL_PCT = WEISIPEILA_HEAL_PCT
XUEGUAN_FIXED_BOOST = 2000.0             # [血冠之力] 5点：全队[固伤提升·2000]
XUEGUAN_BACK_ROW_PTS = 3.0               # [血冠之力] 3点：国王优先打后排末位


def weisipeila_condition_met(units: Iterable[Unit]) -> bool:
    """己阵「使用」的精灵中 神火+神无极 数量 >= WEISIPEILA_THRESHOLD。"""
    return sum(1 for u in _used_units(units) if normalize_attr(u.attr) in WEISIPEILA_ATTRS) >= WEISIPEILA_THRESHOLD


def _is_weisipeila_king(u: Unit) -> bool:
    if u.race_id in WEISIPEILA_RACE_IDS:
        return True
    return WEISIPEILA_KING_NAME in (u.name or "") and WEISIPEILA_LINGCHU in (u.name or "")


def dependency_charge(attr: Optional[str], mult_pct: float) -> float:
    """[血冠眷属] 单次出手的灵力入量：本次攻击伤害倍率，非神火减半。"""
    if mult_pct <= 0:
        return 0.0
    return mult_pct if normalize_attr(attr or "") == "神火" else mult_pct * 0.5


def add_xueguan_pool(unit: Unit, points: float) -> float:
    """累加灵力池，封顶 WEISIPEILA_POOL_CAP；返回实际入量。"""
    if points <= 0:
        return 0.0
    before = float(unit.xueguan_pool)
    unit.xueguan_pool = min(WEISIPEILA_POOL_CAP, before + points)
    return unit.xueguan_pool - before


def _crown_active(unit: Unit) -> bool:
    return unit.has_status(XUEGUAN_CROWN) and "万血之冠" in unit.flags


def xueguan_cost_for(unit: Unit) -> float:
    """[万血之冠] 单次结算消耗：自身存活 2000 / 自身死亡 4000。"""
    return WEISIPEILA_COST if unit.alive else WEISIPEILA_COST_DEAD


def xueguan_heal_targets(side, count: int = 2) -> List[Unit]:
    """己阵生命值最低的 count 位已入场未满血精灵（含阵亡）；优先神盾/神平衡职业。"""
    candidates = [
        u for u in side.units
        if u.summoned_entered and not u.is_envoy and u.race_id != 7356 and u.hp < u.hp_max
    ]
    ordered = sorted(
        candidates,
        key=lambda u: (
            u.hp,
            0 if u.base_role() in XUEGUAN_SHIELD_BALANCE else 1,
            u.y,
            u.x,
            u.uid,
        ),
    )
    return ordered[:count]


def grant_xueguan(engine: "BattleEngine", team_id: int) -> bool:
    """307605 触发结算：全队[血冠眷属]+暴击率20%，薇斯佩拉[万血之冠]，灵力池按大回合重置。"""
    side = engine.sides[team_id]
    king = next((u for u in side.units if _is_weisipeila_king(u)), None)
    for u in side.alive_units():
        u.flags.add(XUEGUAN_DEPENDANT)
        if not u.has_status(XUEGUAN_DEPENDANT):
            # 持续3个大回合；刷新型（同源再次获得刷新而非叠加）
            u.add_status(StatusInstance(
                XUEGUAN_DEPENDANT,
                tier=EffectTier.LINGCHU,
                polarity="lingchu_pos",
                remaining_turns=WEISIPEILA_DURATION,
                timing_unit="big_round",
                independent=False,
                refresh_on_reapply=True,
            ))
        if u.skill_budgets.get("xueguan_crit_granted") != engine.current_big_round:
            u.skill_budgets["xueguan_crit_granted"] = engine.current_big_round
            u.crit_rate += WEISIPEILA_CRIT_BOOST
            u.skill_budgets["xueguan_crit_boost"] = float(u.skill_budgets.get("xueguan_crit_boost", 0.0)) + WEISIPEILA_CRIT_BOOST
        if u is king:
            u.flags.add(XUEGUAN_CROWN)
            if not u.has_status(XUEGUAN_CROWN):
                u.add_status(StatusInstance(
                    XUEGUAN_CROWN,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=WEISIPEILA_DURATION,
                    timing_unit="big_round",
                    independent=False,
                    refresh_on_reapply=True,
                ))
    if king is not None:
        engine.log.events.append(
            f"王血不朽: T{team_id} 触发 [血冠眷属]×{len(side.alive_units())} 暴击+20% "
            f"king=uid{king.uid} [万血之冠]"
        )
    return king is not None


def _reset_xueguan_pool(engine: "BattleEngine", team_id: int) -> None:
    for u in engine.sides[team_id].units:
        if u.xueguan_pool:
            u.xueguan_pool = 0.0


def xueguan_pool_of(unit: Unit) -> float:
    return float(unit.xueguan_pool)


def on_xueguan_cast(engine: "BattleEngine", unit: Unit, is_super: bool,
                    hits: Optional[Iterable] = None) -> float:
    """[血冠眷属] 出手钩：按本次攻击伤害倍率入池（神火全额，其余减半，封顶1200）。

    入池量口径（返工 307605 收紧，「获得等于本次攻击伤害倍率」）：
      - 每个单位（含薇斯佩拉本体）都按**该单位自己**的技能倍率入池，而不是
        统一套本体的 400/200：先取该单位 handler 的 SkillSpec.mult_pct；
        若该 unit 的 spec 恰是 registry.SkillHandler 基类默认值
        （灵初 400/200、非灵初 200/100），再与 runner 传入的本次实际
        HitResult.mult_pct 取较大值 —— 覆盖 total_share 分伤、战意激增等
        真正生效的倍率，且不会被单个 0 命中目标冲淡。
      - 薇斯佩拉本体（race 7605/7606/7631）恒按 400/200 面板口径，
        不因实际命中目标数降低。
      - 非本体队友拿不到任何自身倍率时入池 0，**绝不把本体的 400/200 塞给队友**。
    """
    if XUEGUAN_DEPENDANT not in unit.flags or not unit.alive:
        return 0.0
    from .skills import registry as _reg  # 局部导入：registry 依赖 field/models，避免环
    from .skills.registry import get_handler_for_unit

    is_king = unit.race_id in WEISIPEILA_RACE_IDS
    mult_pct: Optional[float] = None
    try:
        handler = get_handler_for_unit(unit.race_id, unit.name)
        spec_mult = float(handler.get_skill_spec(engine, unit, is_super).mult_pct)
        generic = type(handler).get_skill_spec is _reg.SkillHandler.get_skill_spec
    except Exception:
        spec_mult, generic = 0.0, True
        handler = None

    actual_mult = 0.0
    for hr in hits or ():
        m = float(getattr(hr, "mult_pct", 0.0) or 0.0)
        if m > actual_mult:
            actual_mult = m

    if is_king:
        mult_pct = spec_mult if spec_mult > 0 else (400.0 if is_super else 200.0)
    elif generic:
        # 无专属 handler：以本次实际生效倍率为准，其次才是基类默认（本单位口径）
        if actual_mult > 0:
            mult_pct = max(actual_mult, spec_mult)
        elif spec_mult > 0:
            mult_pct = spec_mult
    elif spec_mult > 0:
        mult_pct = spec_mult
    else:
        mult_pct = actual_mult if actual_mult > 0 else 0.0
    if mult_pct is None or mult_pct <= 0:
        return 0.0
    gained = add_xueguan_pool(unit, dependency_charge(unit.attr, mult_pct))
    if gained <= 0:
        return 0.0
    engine.log.events.append(
        f"血冠眷属: T{unit.team_id} uid={unit.uid} +{gained:.0f}灵力 "
        f"(倍率{mult_pct:.0f}% → 池{unit.xueguan_pool:.0f}/{WEISIPEILA_POOL_CAP:.0f})"
    )
    _settle_xueguan_power(engine, unit)
    return gained


def _settle_xueguan_power(engine: "BattleEngine", unit: Unit) -> None:
    """[血冠之力]：灵力达5点→[固伤提升·2000]（自身每大回合至多 1 次 + 队友每人每场至多 1 次）。

    返工 307605（问题 3）：原实现里 `xueguan_team_power_round` 只被**写**、从不被读，
    每个单位达标出手都会把全队（除自己外）的 flat_boost 再 +2000 一遍，队友叠到
    +2000~+18000 不等（回放2#1 实测 3394 累到 20000）—— 死字段 + 叠算口子。

    现改为真正接上读取点：守卫状态存在**发放者**的 skill_budgets 里（dict 形式，
    兼容旧的 int 写法：旧值等于当前大回合即视为该队友本大回合已发），对每个队友
    只在**首次**发放时 +2000，之后同一场不再叠加；发放者自身仍以自己的
    `xueguan_power_round` 保证每大回合至多 1 次。全集回归实测与改前一致
    （257/269，无新增 wrong），说明战报里这段固伤不体现为可观测差值。
    """
    if float(unit.xueguan_pool) < 5.0:
        return
    if unit.skill_budgets.get("xueguan_power_round") == engine.current_big_round:
        return
    unit.skill_budgets["xueguan_power_round"] = engine.current_big_round
    unit.flat_boost += XUEGUAN_FIXED_BOOST
    engine.log.events.append(f"血冠之力: T{unit.team_id} uid={unit.uid} [固伤提升·2000]")
    side = engine.sides[unit.team_id]
    raw = unit.skill_budgets.get("xueguan_team_power_round")
    granted = dict(raw) if isinstance(raw, dict) else (
        {u.uid: engine.current_big_round for u in side.alive_units()
         if raw == engine.current_big_round and u is not unit} if raw else {})
    for u in side.alive_units():
        if u is unit or granted.get(u.uid):
            continue
        u.flat_boost += XUEGUAN_FIXED_BOOST
        granted[u.uid] = engine.current_big_round
    unit.skill_budgets["xueguan_team_power_round"] = granted


def yisa_condition_met(units: Iterable[Unit]) -> bool:
    return sum(1 for u in _used_units(units) if normalize_attr(u.attr) in YISA_ATTRS) >= 5


def dimension_condition_met(units: Iterable[Unit]) -> bool:
    return sum(1 for u in _used_units(units) if normalize_attr(u.attr) in DIMENSION_ATTRS) >= 5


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
    elif hs == WEISIPEILA_HERO_SKILL:
        # 每个大回合开始：灵力池重置（上限 1200 / 大回合）
        _reset_xueguan_pool(engine, team_id)
        if not weisipeila_condition_met(side.units):
            return
        grant_xueguan(engine, team_id)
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
    elif hs == DIMENSION_HERO_SKILL and 1 <= engine.current_big_round <= 3:
        if not dimension_condition_met(side.units):
            return
        for unit in side.units:
            if (unit.alive and unit.race_id in DIMENSION_RACE_IDS
                    and not unit.has_status("执御次元")):
                unit.add_status(
                    StatusInstance(
                        name="执御次元",
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_pos",
                    )
                )


def on_battle_enter(engine: "BattleEngine", team_id: int) -> None:
    if engine.hero_skills.get(team_id) != BUDONG_HERO_SKILL:
        return
    used = _used_units(engine.sides[team_id].units)
    speedsters = sorted(
        (unit for unit in used if unit.base_role() == "神速"),
        key=lambda unit: unit.slot_order,
    )
    attackers = sorted(
        (unit for unit in used if unit.base_role() == "神攻"),
        key=lambda unit: unit.slot_order,
    )
    if len(speedsters) < 2 or len(attackers) < 2:
        return
    for unit in speedsters[:2]:
        unit.add_status(StatusInstance("葬神不息", tier=EffectTier.LINGCHU,
                                       polarity="lingchu_pos"))
    for unit in attackers[-2:]:
        unit.add_status(StatusInstance("命尽无常", tier=EffectTier.LINGCHU,
                                       polarity="lingchu_pos"))


def on_before_cast(engine: "BattleEngine", unit: Unit, targets: Iterable[Unit]) -> None:
    if not unit.skill_budgets.pop(PENDING_KEY, 0):
        return
    for t in {id(t): t for t in targets}.values():
        if t.alive and t.team_id != unit.team_id and not t.has_status(MARK):
            # value 记录已叠加的防暴降低次数（0..3）
            t.add_status(StatusInstance(MARK, value=0.0, tier=EffectTier.LINGCHU,
                                        polarity="lingchu_neg", source_unit_id=unit.uid,
                                        source_team_id=unit.team_id,
                                        remaining_turns=1, timing_unit="big_round"))
            engine.log.events.append(f"凰临印记: T{t.team_id} uid={t.uid}")


def on_after_cast(engine: "BattleEngine", unit: Unit, is_super: bool,
                  hits: Optional[Iterable] = None) -> None:
    """[血冠眷属] 出手后：按本次实际攻击伤害倍率入灵力池（神火全额 / 其余减半 / 上限1200）。"""
    if unit is None or not unit.alive:
        return
    if XUEGUAN_DEPENDANT not in unit.flags:
        return
    on_xueguan_cast(engine, unit, is_super, hits)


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
    if dead.has_status(MARK):
        for u in engine.sides[dead.team_id].alive_units():
            if u is not dead and u.x == dead.x:
                u.add_status(StatusInstance(MARK_SPREAD, value=0.60, tier=EffectTier.LINGCHU,
                                            polarity="lingchu_neg", remaining_turns=2,
                                            timing_unit="hits"))

    karma_marks = [status for status in dead.statuses if status.name == "因缘果报"]
    for mark in karma_marks:
        if mark.source_unit_id is None:
            continue
        source_team = mark.source_team_id if mark.source_team_id is not None else dead.team_id
        owner = next(
            (u for u in engine.sides[source_team].units if u.uid == mark.source_unit_id),
            None,
        )
        if owner is not None:
            owner.skill_budgets["fullmoon_fate_power"] = (
                owner.skill_budgets.get("fullmoon_fate_power", 0) + 1
            )
        dead.statuses.remove(mark)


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
    if engine.hero_skills.get(team_id) == WEISIPEILA_HERO_SKILL:
        settle_xueguan_crown(engine, team_id)


def resolve_xueguan_crown(engine: "BattleEngine", team_id: int) -> Optional[list]:
    """[万血之冠] 结算：汇总全队[血冠灵力]并消耗（存活 2000 / 死亡 4000），
    治疗或复活己阵最低血 2 位（优先神盾/神平衡）各 75% 基础生命上限。"""
    side = engine.sides[team_id]
    king = next((u for u in side.units if _is_weisipeila_king(u)), None)
    if king is None or not _crown_active(king):
        return None
    cost = xueguan_cost_for(king)
    total_pool = sum(float(u.xueguan_pool) for u in side.units)
    if total_pool < cost:
        return None
    if engine._check_winner() is not None:
        return None
    targets = xueguan_heal_targets(side, 2)
    if not targets:
        return None
    remain = cost
    for donor in [king, *[u for u in side.units if u is not king]]:
        if remain <= 0:
            break
        take = min(float(donor.xueguan_pool), remain)
        if take > 0:
            donor.xueguan_pool = max(0.0, float(donor.xueguan_pool) - take)
            remain -= take
    healed_uids = []
    for u in targets:
        was_dead = u.hp <= 0
        actual = u.apply_heal(
            float(u.base_hp_max) * XUEGUAN_HEAL_PCT,
            is_revive=was_dead,
            revive_tier=EffectTier.LINGCHU,
            floor_mode=True,
        )
        healed_uids.append(u.uid)
        engine.log.events.append(
            f"万血之冠: T{team_id} uid={u.uid} {'复活并' if was_dead else ''}回复{actual}({XUEGUAN_HEAL_PCT:.0%}基础生命) "
            f"耗灵力{cost:.0f} 全队余{sum(float(x.xueguan_pool) for x in side.units):.0f}"
        )
    return healed_uids


def settle_xueguan_crown(engine: "BattleEngine", team_id: int) -> bool:
    """己阵完整回合结束：[万血之冠] 每完整回合至多结算 1 次。返回是否结算。"""
    side = engine.sides[team_id]
    king = next((u for u in side.units if _is_weisipeila_king(u)), None)
    if king is None or not _crown_active(king):
        return False
    st = _state(engine)
    used = st.setdefault("xueguan_crown_fired", {})
    key = (team_id, engine.current_big_round, engine.pr_counter.get(team_id, 0))
    if used.get(key):
        return False
    if resolve_xueguan_crown(engine, team_id) is None:
        return False
    used[key] = True
    return True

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
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Iterable

from .models import EffectTier, StatusInstance, Unit, normalize_attr

if TYPE_CHECKING:
    from .runner import BattleEngine

NOAH_HERO_SKILL = 307517
NOAH_RACE_IDS = frozenset({7517})
NOAH_ATTRS = frozenset({"神光", "神暗", "神灵", "神无极"})
MARK = "凰临印记"
MARK_SPREAD = "凰临印记·扩散"
PENDING_KEY = "hero_307517_mark_pending"


def _is_noah(u: Unit) -> bool:
    return u.race_id in NOAH_RACE_IDS or "擎穹凰临" in u.name


def noah_condition_met(units: Iterable[Unit]) -> bool:
    """己阵“使用”的精灵：排除契约兽、使者和7356伴生体。"""
    attrs = [normalize_attr(u.attr) for u in units
             if not u.is_contract and not u.is_envoy and u.race_id != 7356]
    picked = [a for a in attrs if a in NOAH_ATTRS]
    return len(picked) >= 4 and len(set(picked)) >= 3


def on_big_round_start(engine: "BattleEngine", team_id: int) -> None:
    if engine.hero_skills.get(team_id) != NOAH_HERO_SKILL:
        return
    side = engine.sides[team_id]
    if not noah_condition_met(side.units):
        return
    for u in side.alive_units():
        if _is_noah(u):
            if not u.has_status("抢占先机"):
                u.add_status(StatusInstance("抢占先机", tier=EffectTier.LINGCHU))
            u.skill_budgets[PENDING_KEY] = 1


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

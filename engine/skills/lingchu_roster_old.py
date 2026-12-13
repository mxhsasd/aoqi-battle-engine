"""灵初早期常规批次（18 只）专属 SkillHandler。

本模块承载下列 18 只早期常规灵初精灵的专属机制，全部继承自
:class:`engine.skills.bwiki_auto.BwikiAutoHandler`，复用其官方文本解析出的
入场面板（灵初被动、受伤降低、伤害提升、灵盾、免疫、限次超杀资源等），
仅对其专属词条（条件面板、目标选择、限次资源、通灵之魂结算、克隆体等）做补充。

注册：通过 ``register_race(race_id)`` 无参实例化（类自带 CNAME，构造时按名读取
官方技能文本）。核心公共文件（runner/damage/registry/core_pets）不在此改动。

覆盖清单：
  6481 岩风荒原·泰德   6547 千金铸运·金玉   6612 殛魔御厄·安
  6639 兔兔星辉·天兔座 6643 云娲霞身·女娲   6694 玄黑生暗·伊西多
  6718 寂暗神终·尤列尔 6777 造物铸生·以撒   6780 十字幻梦·妮卡
  6782 魅影惑心·曼陀罗 6802 诛恶神雷·星格   6868 无尽轮回·正理
  6916 大漠沙海·洛萨   6917 幽忆凝愁·弥梦离 6933 拾光闲庭·伊丽莎白
  6940 永夜迷魇·维蕾塔 6963 成仁烛烬·坎德尔 6995 长生济世·药郎
"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from ..models import EffectTier, StatusInstance, Unit
from .bwiki_auto import BwikiAutoHandler, _load_bwiki, own_contract_units
from .registry import SkillSpec, register_race

if TYPE_CHECKING:  # pragma: no cover
    from ..damage import HitResult
    from ..runner import BattleEngine


# --------------------------------------------------------------------------- #
# 通用工具
# --------------------------------------------------------------------------- #
def _add(
    unit: Unit,
    name: str,
    *,
    value: float = 0.0,
    stacks: int = 1,
    turns: Optional[int] = None,
    timing: str = "own_full_turn",
    polarity: str = "lingchu_pos",
    tier: EffectTier = EffectTier.LINGCHU,
    source: Optional[Unit] = None,
    meta: Optional[Dict[str, Any]] = None,
    applied_before_cast: bool = False,
) -> bool:
    """给单位挂一个状态（封装 StatusInstance，统一 tier/polarity/来源）。"""
    return unit.add_status(
        StatusInstance(
            name=name,
            value=value,
            stacks=stacks,
            tier=tier,
            polarity=polarity,
            source_unit_id=source.uid if source is not None else None,
            source_team_id=source.team_id if source is not None else None,
            remaining_turns=turns,
            timing_unit=timing,
            meta=meta or {},
            applied_before_cast=applied_before_cast,
        )
    )


def _alive_side(engine: "BattleEngine", team_id: int) -> List[Unit]:
    return list(engine.sides[team_id].alive_units())


def _front_most(units: List[Unit]) -> Optional[Unit]:
    """同横排最前（x 最小）的存活单位。"""
    if not units:
        return None
    return min(units, key=lambda u: (u.x, *u.slot_order))


def _distinct_targets(targets: List[Unit]) -> List[Unit]:
    seen, out = set(), []
    for t in targets:
        if t.uid not in seen:
            seen.add(t.uid)
            out.append(t)
    return out


def _lowest_hp_allies(engine: "BattleEngine", unit: Unit, count: int) -> List[Unit]:
    allies = [a for a in engine.sides[unit.team_id].alive_units() if a.hp > 0]
    allies.sort(key=lambda a: (a.hp, *a.slot_order))
    return allies[:count]


class _OldHandler(BwikiAutoHandler):
    """统一构造：从官方技能库按 CNAME 读取词条文本。"""

    CNAME: str = ""

    def __init__(self) -> None:
        entry = _load_bwiki().get(self.CNAME, {})
        super().__init__(self.CNAME, entry)

    # 便捷访问
    def _allies(self, engine: "BattleEngine", unit: Unit) -> List[Unit]:
        return _alive_side(engine, unit.team_id)

    def _enemies(self, engine: "BattleEngine", unit: Unit) -> List[Unit]:
        return _alive_side(engine, 1 - unit.team_id)

    def _clone_units(self, engine: "BattleEngine", unit: Unit) -> List[Unit]:
        """以撒克隆体：带 owner uid 标记的己方单位。"""
        owner = unit.uid
        return [
            u
            for u in engine.sides[unit.team_id].units
            if u.alive and u.skill_budgets.get("clone_owner_uid") == owner
        ]


def _spawn_clone(engine: "BattleEngine", unit: Unit, template: Unit) -> Optional[Unit]:
    """在己方最靠前的空位生成一个 template 的克隆体（参考 core_pets 克隆实现）。"""
    side = engine.sides[unit.team_id]
    occupied = {
        (u.x, u.y)
        for u in side.units
        if u.alive and not u.is_envoy and not u.is_phantom
    }
    cand_slots = [(x, y) for x in (2, 1, 0) for y in (0, 1, 2) if (x, y) not in occupied]
    if not cand_slots:
        return None
    all_units = list(engine.sides[0].units) + list(engine.sides[1].units)
    next_uid = max((u.uid for u in all_units), default=100) + 1
    cx, cy = cand_slots[0]
    clone = copy.copy(template)
    clone.uid = next_uid
    clone.x = cx
    clone.y = cy
    clone.team_id = unit.team_id
    clone.statuses = []
    clone.skill_budgets = {"clone_owner_uid": unit.uid}
    clone.combo_ready = []
    clone.shield_att = 0.0
    clone.flags = set(template.flags) | {"clone_unit"}
    clone.skill_ids = dict(template.skill_ids)
    clone.from_replay = False
    clone.is_contract = False
    side.units.append(clone)
    return clone


# --------------------------------------------------------------------------- #
# 6481 岩风荒原·泰德
#   超杀 200% 1 位，出手后[连击]。神运：入场 60% 生命灵盾；
#   若与神运/灵初终湮神同阵→自身[斗志昂扬]（3 己阵完整回合，死亡失效）；
#   第 2 大回合开始令终湮神获得与自身相同强度的[受伤降低]/[伤害提升]。
# --------------------------------------------------------------------------- #
@register_race(6481)
class TaideAutoHandler(_OldHandler):
    CNAME = "岩风荒原·泰德"

    def __init__(self) -> None:
        super().__init__()
        self.super_extra_hit = True

    def on_battle_enter(self, engine, unit):
        super().on_battle_enter(engine, unit)
        if any("终湮" in a.name for a in self._allies(engine, unit)):
            _add(unit, "斗志昂扬", turns=3, timing="own_full_turn")
            unit.skill_budgets["taide_morale"] = 1

    def on_big_round_start(self, engine, unit, big_round):
        super().on_big_round_start(engine, unit, big_round)
        if not unit.alive or big_round != 2 or not unit.skill_budgets.get("taide_morale"):
            return
        target = next(
            (a for a in self._allies(engine, unit) if "终湮" in a.name), None
        )
        if target is None:
            return
        if self.dmg_red > 0:
            _add(target, "受伤降低", value=self.dmg_red)
        if self.atk_boost > 0:
            _add(target, "伤害提升", value=self.atk_boost)


# --------------------------------------------------------------------------- #
# 6547 千金铸运·金玉
#   超杀 3 位 220%，出手后[连击]+4 次[金玉团子]。
#   神运：入场若基础暴击率≥140%→2 次[暴击蓄力·100%]；
#         己阵精灵触发暴击后自身[伤害提升·30%]并获 40% 基础生命灵盾（每位 1 次）。
# --------------------------------------------------------------------------- #
@register_race(6547)
class JinyuAutoHandler(_OldHandler):
    CNAME = "千金铸运·金玉"

    def __init__(self) -> None:
        super().__init__()
        self.super_extra_hit = True

    def on_battle_enter(self, engine, unit):
        super().on_battle_enter(engine, unit)
        crit = unit.base_crit_rate if unit.base_crit_rate is not None else unit.crit_rate
        if crit >= 1.4:
            for _ in range(2):
                _add(
                    unit,
                    "暴击蓄力",
                    value=1.0,
                    turns=1,
                    timing="casts",
                    applied_before_cast=True,
                )

    def _on_ally_crit(self, engine, unit, attacker_uid):
        key = "jinyu_crit_seen"
        seen = unit.skill_budgets.get(key)
        if seen is None:
            seen = []
            unit.skill_budgets[key] = seen
        if attacker_uid in seen:
            return
        seen.append(attacker_uid)
        _add(unit, "伤害提升", value=0.30, turns=1, timing="casts", applied_before_cast=True)
        unit.shield_att += float(round(unit.base_hp_max * 0.40))

    def on_after_hit(self, engine, unit, target, hit_res, is_super):
        super().on_after_hit(engine, unit, target, hit_res, is_super)
        if getattr(hit_res, "is_crit", False):
            self._on_ally_crit(engine, unit, unit.uid)


# --------------------------------------------------------------------------- #
# 6612 殛魔御厄·安
#   超杀 400% 1 位，出手后[二段连击]。神运：受伤后永久[固伤提升·1200]（3 次）；
#   前 3 大回合开始献祭自身 50 万生命，令敌阵存活且极限战力最低 1 位获得
#   [灵力枷锁]（1 次出手，抵抗≥200 时消耗 200，否则降级为[超杀封印]）。
# --------------------------------------------------------------------------- #
@register_race(6612)
class AnAutoHandler(_OldHandler):
    CNAME = "殛魔御厄·安"

    def __init__(self) -> None:
        super().__init__()
        self.flat_boost = 0.0  # 受伤后条件触发，入场不加

    def on_being_hit(self, engine, unit, attacker, hit_res, is_super):
        super().on_being_hit(engine, unit, attacker, hit_res, is_super)
        if hit_res.to_hp <= 0:
            return
        used = unit.skill_budgets.get("an_flat_uses", 0)
        if used >= 3:
            return
        unit.skill_budgets["an_flat_uses"] = used + 1
        unit.flat_boost += 1200.0

    def on_big_round_start(self, engine, unit, big_round):
        super().on_big_round_start(engine, unit, big_round)
        if not unit.alive or big_round > 3:
            return
        before = unit.hp
        unit.hp = max(1.0, unit.hp - 500000.0)
        enemies = self._enemies(engine, unit)
        if not enemies:
            return
        target = min(enemies, key=lambda u: (u.fight_power, *u.slot_order))
        if target.resist_point >= 200:
            target.resist_point -= 200
            _add(target, "灵力枷锁", turns=1, timing="casts", polarity="lingchu_neg")
        else:
            _add(target, "超杀封印", turns=1, timing="casts", polarity="lingchu_neg")
        if unit.hp > before:  # 安全兜底
            unit.hp = before


# --------------------------------------------------------------------------- #
# 6639 兔兔星辉·天兔座
#   超杀 200% 1 位，出手后[二段连击]。神运：入场[受伤降低·40%]；
#   若拥有[狩猎专精]→获得[天兔猎鹰]。
# --------------------------------------------------------------------------- #
@register_race(6639)
class TiantuzuoAutoHandler(_OldHandler):
    CNAME = "兔兔星辉·天兔座"

    def __init__(self) -> None:
        super().__init__()
        self.super_double_hit = True

    def on_battle_enter(self, engine, unit):
        super().on_battle_enter(engine, unit)
        has = unit.has_status("狩猎专精") or any(
            "狩猎专精" in (s.name or "") for s in unit.statuses
        ) or "狩猎专精" in unit.flags
        if has:
            _add(unit, "天兔猎鹰", turns=None)


# --------------------------------------------------------------------------- #
# 6643 云娲霞身·女娲
#   超杀 200% 1 位，出手后 2 次[连携]。神运：优先攻击隐身；攻击神速/神攻前
#   [固伤提升·800]（1 次出手）；己阵触发[生灵赐福]后自身获[隐身]（2 完整回合
#   可叠加），累计 3 次后获 2 次[连携]。
# --------------------------------------------------------------------------- #
@register_race(6643)
class NvwaAutoHandler(_OldHandler):
    CNAME = "云娲霞身·女娲"

    def __init__(self) -> None:
        super().__init__()
        self.flat_boost = 0.0  # 出手前条件触发
        self.super_combo = False  # 自身实现 2 次连携

    def get_skill_spec(self, engine, unit, is_super):
        spec = super().get_skill_spec(engine, unit, is_super)
        if is_super:
            spec = copy.copy(spec)
            spec.prefer_stealth = True
        return spec

    def on_before_cast(self, engine, unit, is_super, targets):
        super().on_before_cast(engine, unit, is_super, targets)
        if not is_super:
            return
        if unit.skill_budgets.get("nvwa_flat_cast") == engine.current_big_round:
            return
        for t in targets:
            if t.base_role() in ("神速", "神攻"):
                unit.skill_budgets["nvwa_flat_cast"] = engine.current_big_round
                _add(
                    unit,
                    "固伤提升",
                    value=800.0,
                    turns=1,
                    timing="casts",
                    applied_before_cast=True,
                )
                break

    def on_after_cast(self, engine, unit, is_super, results):
        super().on_after_cast(engine, unit, is_super, results)
        if is_super and unit.alive:
            engine.grant_combo(unit, source_id=unit.uid)
            engine.grant_combo(unit, source_id=unit.uid)

    def on_ally_after_cast(self, engine, unit, actor, is_super):
        super().on_ally_after_cast(engine, unit, actor, is_super)
        if not unit.alive or actor.uid == unit.uid:
            return
        if not any("生灵赐福" in (s.name or "") for s in actor.statuses):
            return
        seen = unit.skill_budgets.setdefault("nvwa_lingfu_uids", [])
        if actor.uid in seen:
            return
        seen.append(actor.uid)
        _add(unit, "隐身", turns=2, timing="own_full_turn")
        if len(seen) >= 3 and not unit.skill_budgets.get("nvwa_combo_granted"):
            unit.skill_budgets["nvwa_combo_granted"] = 1
            engine.grant_combo(unit, source_id=unit.uid)
            engine.grant_combo(unit, source_id=unit.uid)


# --------------------------------------------------------------------------- #
# 6694 玄黑生暗·伊西多
#   超杀 200% 1 位，出手后自身[二段连击]+[免疫]（1 次受击，可 3 次），
#   并令契约精灵[连携]。神运：携带契约→入场召唤（引擎自动）；
#   前 3 大回合开始自身与存活契约获[免疫]（1 次攻击）。
# --------------------------------------------------------------------------- #
@register_race(6694)
class YixiduoAutoHandler(_OldHandler):
    CNAME = "玄黑生暗·伊西多"

    def __init__(self) -> None:
        super().__init__()
        self.super_double_hit = True
        self.super_immunity = 1
        self.super_limit = 3

    def on_after_cast(self, engine, unit, is_super, results):
        super().on_after_cast(engine, unit, is_super, results)
        if is_super and unit.alive:
            for c in own_contract_units(engine, unit):
                engine.grant_combo(c, source_id=unit.uid)

    def on_big_round_start(self, engine, unit, big_round):
        super().on_big_round_start(engine, unit, big_round)
        if not unit.alive or big_round > 3:
            return
        unit.immunity += 1
        for c in own_contract_units(engine, unit):
            if c.alive:
                c.immunity += 1


# --------------------------------------------------------------------------- #
# 6718 寂暗神终·尤列尔
#   超杀 600% 1 位，出手后[连击]。神运：入场若基础暴击≥140%→2 次[暴击蓄力·100%]；
#   己阵完整回合结束暴击率永久 +10%（6 次）；首次出手前若暴击率>200%→
#   [暴伤提升·200%]（1 次出手）。
# --------------------------------------------------------------------------- #
@register_race(6718)
class YoulieerAutoHandler(_OldHandler):
    CNAME = "寂暗神终·尤列尔"

    def __init__(self) -> None:
        super().__init__()
        self.super_extra_hit = True
        self.enter_crit_mult = 0.0  # 条件触发，入场不加

    def on_battle_enter(self, engine, unit):
        super().on_battle_enter(engine, unit)
        crit = unit.base_crit_rate if unit.base_crit_rate is not None else unit.crit_rate
        if crit >= 1.4:
            for _ in range(2):
                _add(
                    unit,
                    "暴击蓄力",
                    value=1.0,
                    turns=1,
                    timing="casts",
                    applied_before_cast=True,
                )

    def on_full_turn_end(self, engine, unit, ended_team_id):
        super().on_full_turn_end(engine, unit, ended_team_id)
        if ended_team_id != unit.team_id or not unit.alive:
            return
        used = unit.skill_budgets.get("you_crit_growth", 0)
        if used >= 6:
            return
        unit.skill_budgets["you_crit_growth"] = used + 1
        if unit.base_crit_rate is None:
            unit.base_crit_rate = unit.crit_rate
        unit.base_crit_rate += 0.10
        unit.crit_rate += 0.10

    def on_before_cast(self, engine, unit, is_super, targets):
        super().on_before_cast(engine, unit, is_super, targets)
        if not is_super or unit.skill_budgets.get("you_crit_mult_used"):
            return
        if unit.crit_rate > 2.0:
            unit.skill_budgets["you_crit_mult_used"] = 1
            _add(
                unit,
                "暴伤提升",
                value=2.0,
                turns=1,
                timing="casts",
                applied_before_cast=True,
            )


# --------------------------------------------------------------------------- #
# 6777 造物铸生·以撒
#   超杀 200% 1 位，出手后克隆体获自身 60% 基础生命灵盾（克隆体死亡则给自身，
#   可 3 次）、克隆体 400[格挡之力]（1 次）、克隆体[集中·全体]（1 次）。
#   神运：免疫气势降低 +[受伤降低·30%]；入场克隆敌阵与自身同横排最前 1 位
#   （多位以撒仅极限战力最高者可克隆），克隆体获[造物之力]（1 大回合）。
# --------------------------------------------------------------------------- #
@register_race(6777)
class YisaAutoHandler(_OldHandler):
    CNAME = "造物铸生·以撒"

    def on_battle_enter(self, engine, unit):
        super().on_battle_enter(engine, unit)
        # 多位以撒仅极限战力最高者可克隆
        if any(
            a is not unit
            and a.race_id == unit.race_id
            and a.fight_power > unit.fight_power
            for a in self._allies(engine, unit)
        ):
            return
        enemies_row = [
            e for e in engine.sides[1 - unit.team_id].units if e.alive and e.y == unit.y
        ]
        template = _front_most(enemies_row)
        if template is None:
            return
        clone = _spawn_clone(engine, unit, template)
        if clone is not None:
            _add(clone, "造物之力", turns=1, timing="big_round")

    def on_after_cast(self, engine, unit, is_super, results):
        super().on_after_cast(engine, unit, is_super, results)
        if not is_super:
            return
        used = unit.skill_budgets.get("yisa_clone_buff", 0)
        if used >= 3:
            return
        unit.skill_budgets["yisa_clone_buff"] = used + 1
        clones = self._clone_units(engine, unit)
        target = clones[0] if clones else unit
        if target is unit:
            if unit.skill_budgets.get("yisa_self_shield", 0) >= 3:
                return
            unit.skill_budgets["yisa_self_shield"] = (
                unit.skill_budgets.get("yisa_self_shield", 0) + 1
            )
        target.shield_att += float(round(unit.base_hp_max * 0.60))
        if clones:
            target.block_point += 400.0
            if not target.skill_budgets.get("yisa_focus_used"):
                target.skill_budgets["yisa_focus_used"] = 1
                engine.set_focus(target, "集中·全体", enemy_pr_turns=1)


# --------------------------------------------------------------------------- #
# 6780 十字幻梦·妮卡
#   超杀 300% 1 位，出手后 1 次[连携]。神运：[固伤提升·1200]（永久）；
#   大回合开始令己阵各横排首位（除自身）获[守护骑士]（1 大回合）；
#   每次出手前每有 1 位[守护骑士]存活获[固伤提升·2000]（1 次出手）。
# --------------------------------------------------------------------------- #
@register_race(6780)
class NikaAutoHandler(_OldHandler):
    CNAME = "十字幻梦·妮卡"

    def __init__(self) -> None:
        super().__init__()
        self.flat_boost = 1200.0  # 永久基础固伤，覆盖基类把 2000 也累加进来的误解析
        self.super_combo = True

    def on_big_round_start(self, engine, unit, big_round):
        super().on_big_round_start(engine, unit, big_round)
        if not unit.alive:
            return
        for y in (0, 1, 2):
            row = [a for a in self._allies(engine, unit) if a.y == y and a.uid != unit.uid]
            front = _front_most(row)
            if front is not None:
                _add(front, "守护骑士", turns=1, timing="big_round")

    def on_before_cast(self, engine, unit, is_super, targets):
        super().on_before_cast(engine, unit, is_super, targets)
        count = sum(
            1
            for a in self._allies(engine, unit)
            if a.uid != unit.uid and a.has_status("守护骑士")
        )
        if count <= 0:
            return
        _add(
            unit,
            "固伤提升",
            value=2000.0 * count,
            turns=1,
            timing="casts",
            applied_before_cast=True,
        )


# --------------------------------------------------------------------------- #
# 6782 魅影惑心·曼陀罗
#   超杀 2 位 300%，出手后[连击]。神运：入场获得 x 点[格挡之力]（x=暴击率×366）；
#   受到攻击后获[曼陀罗尖啸]（1 次攻击，可 3 次）。
# --------------------------------------------------------------------------- #
@register_race(6782)
class MantouluoAutoHandler(_OldHandler):
    CNAME = "魅影惑心·曼陀罗"

    def __init__(self) -> None:
        super().__init__()
        self.super_extra_hit = True

    def on_battle_enter(self, engine, unit):
        super().on_battle_enter(engine, unit)
        unit.block_point += float(round(unit.crit_rate * 366.0))

    def on_being_hit(self, engine, unit, attacker, hit_res, is_super):
        super().on_being_hit(engine, unit, attacker, hit_res, is_super)
        if hit_res.to_hp <= 0:
            return
        used = unit.skill_budgets.get("mantu_howl_uses", 0)
        if used >= 3:
            return
        unit.skill_budgets["mantu_howl_uses"] = used + 1
        _add(unit, "曼陀罗尖啸", turns=1, timing="hits")


# --------------------------------------------------------------------------- #
# 6802 诛恶神雷·星格
#   普攻 1 横排 2 位 100%。超杀：出手前若攻击 3 位不同目标→第 3 位前
#   [伤害提升·100%]（1 次出手）；攻击 1 横排合计 600%。
#   神运：攻击逆克制不减伤；暴击率 +10%；敌阵同横排全死亡时获 1 次[连携]
#   +1 次[回气储备]（仅 1 次）。
# --------------------------------------------------------------------------- #
@register_race(6802)
class XinggeAutoHandler(_OldHandler):
    CNAME = "诛恶神雷·星格"

    def on_battle_enter(self, engine, unit):
        super().on_battle_enter(engine, unit)
        unit.crit_rate += 0.10
        unit.flags.add("逆克制不减伤")

    def on_before_cast(self, engine, unit, is_super, targets):
        super().on_before_cast(engine, unit, is_super, targets)
        if not is_super:
            return
        if len(_distinct_targets(targets)) >= 3:
            _add(
                unit,
                "伤害提升",
                value=1.0,
                turns=1,
                timing="casts",
                applied_before_cast=True,
            )

    def on_after_cast(self, engine, unit, is_super, results):
        super().on_after_cast(engine, unit, is_super, results)
        if not is_super or not unit.alive or unit.skill_budgets.get("xing_combo_used"):
            return
        rows = {t.y for t in _distinct_targets(
            [u for u in engine.sides[1 - unit.team_id].units if u.uid == r.target_uid]
            for r in results
        )}
        for y in rows:
            same_row = [
                u
                for u in engine.sides[1 - unit.team_id].units
                if u.y == y and u.alive
            ]
            if not same_row:
                unit.skill_budgets["xing_combo_used"] = 1
                engine.grant_combo(unit, source_id=unit.uid)
                unit.vigour_reserve += 100
                break


# --------------------------------------------------------------------------- #
# 6868 无尽轮回·正理
#   超杀：出手前按[轮回灵力]层数≥2 获[广域打击·1]（1 次出手），≥4 再获 1 次；
#   攻击 2 位 220%；出手后降敌阵 4 魂。
#   神运：免疫初级负面/控制；非直接伤害降为 0；免疫气势降低；
#   大回合开始恢复满气势（第 1 大回合除外）；任一精灵死亡后获 1 点[轮回灵力]
#   （每位 1 次）；入场令敌阵所有精灵获[轮回跃境]。
# --------------------------------------------------------------------------- #
@register_race(6868)
class ZhengliAutoHandler(_OldHandler):
    CNAME = "无尽轮回·正理"

    def __init__(self) -> None:
        super().__init__()
        self.super_drop_soul = 4
        self.immune_vigour_down = True

    def on_battle_enter(self, engine, unit):
        super().on_battle_enter(engine, unit)
        unit.flags.add("免疫初级负面")
        unit.flags.add("非直接伤害归零")
        for e in self._enemies(engine, unit):
            _add(e, "轮回跃境", turns=None)

    def on_big_round_start(self, engine, unit, big_round):
        super().on_big_round_start(engine, unit, big_round)
        if unit.alive and big_round >= 2:
            unit.vigour = unit.vigour_max

    def _ling_layers(self, unit: Unit) -> int:
        return sum(
            s.stacks for s in unit.statuses if s.name == "轮回灵力"
        )

    def on_before_cast(self, engine, unit, is_super, targets):
        super().on_before_cast(engine, unit, is_super, targets)
        if not is_super:
            return
        layers = self._ling_layers(unit)
        if layers >= 2:
            _add(
                unit,
                "广域打击",
                value=1.0,
                turns=1,
                timing="casts",
                applied_before_cast=True,
            )
        if layers >= 4:
            _add(
                unit,
                "广域打击",
                value=1.0,
                turns=1,
                timing="casts",
                applied_before_cast=True,
            )

    def on_full_turn_end(self, engine, unit, ended_team_id):
        super().on_full_turn_end(engine, unit, ended_team_id)
        if not unit.alive:
            return
        seen = unit.skill_budgets.setdefault("zhenglu_dead_uids", [])
        for side in (0, 1):
            for u in engine.sides[side].units:
                if not u.alive and u.uid not in seen:
                    seen.append(u.uid)
                    _add(unit, "轮回灵力", stacks=1, turns=None)


# --------------------------------------------------------------------------- #
# 6916 大漠沙海·洛萨
#   超杀：出手前若攻击 3 位不同目标→令所有攻击目标永久[受伤提升·40%]
#   （自身不耗抵抗，目标可耗 88 抵抗无效）；攻击 1 纵列合计 600%。
#   神运：入场[战略闪避]；受到攻击后若触发闪避获 4 点通灵之魂（仅 1 次）。
# --------------------------------------------------------------------------- #
@register_race(6916)
class LuosaAutoHandler(_OldHandler):
    CNAME = "大漠沙海·洛萨"

    def __init__(self) -> None:
        super().__init__()
        self.super_dmg_taken_up = 0.0  # 条件触发，出手前按目标数判定
        self.super_dmg_taken_up_resist = 88.0

    def on_battle_enter(self, engine, unit):
        super().on_battle_enter(engine, unit)
        _add(unit, "战略闪避", turns=None)

    def on_before_cast(self, engine, unit, is_super, targets):
        super().on_before_cast(engine, unit, is_super, targets)
        if not is_super:
            return
        tgts = _distinct_targets(targets)
        if len(tgts) < 3:
            return
        for t in tgts:
            if t.resist_point >= 88:
                t.resist_point -= 88
                continue
            _add(t, "受伤提升", value=0.40, turns=None, polarity="lingchu_neg")

    def on_being_hit(self, engine, unit, attacker, hit_res, is_super):
        super().on_being_hit(engine, unit, attacker, hit_res, is_super)
        if hit_res.dodged and not unit.skill_budgets.get("luosa_dodge_soul"):
            unit.skill_budgets["luosa_dodge_soul"] = 1
            engine.add_soul(unit.team_id, 4, f"{unit.name}闪避加魂")


# --------------------------------------------------------------------------- #
# 6917 幽忆凝愁·弥梦离
#   超杀：出手前若己阵[闪避灵力]≥400 获[暴击蓄力·100%]；攻击 1 位 600%；
#   出手后降敌阵 2 魂。神运：入场[战略闪避]；受击触发闪避获 2 点通灵之魂
#   （每大回合 1 次）。
# --------------------------------------------------------------------------- #
@register_race(6917)
class MimengliOldAutoHandler(_OldHandler):
    CNAME = "幽忆凝愁·弥梦离"

    def __init__(self) -> None:
        super().__init__()
        self.super_crit_charge = 0.0  # 条件触发，出手前按闪避灵力判定
        self.super_drop_soul = 2

    def on_battle_enter(self, engine, unit):
        super().on_battle_enter(engine, unit)
        _add(unit, "战略闪避", turns=None)

    def on_before_cast(self, engine, unit, is_super, targets):
        super().on_before_cast(engine, unit, is_super, targets)
        if not is_super:
            return
        if engine.sides[unit.team_id].dodge_spirit >= 400:
            _add(
                unit,
                "暴击蓄力",
                value=1.0,
                turns=1,
                timing="casts",
                applied_before_cast=True,
            )

    def on_being_hit(self, engine, unit, attacker, hit_res, is_super):
        super().on_being_hit(engine, unit, attacker, hit_res, is_super)
        if not hit_res.dodged:
            return
        key = f"mimengli_dodge_soul_r{engine.current_big_round}"
        if unit.skill_budgets.get(key):
            return
        unit.skill_budgets[key] = 1
        engine.add_soul(unit.team_id, 2, f"{unit.name}闪避加魂")


# --------------------------------------------------------------------------- #
# 6933 拾光闲庭·伊丽莎白
#   超杀：出手前令目标[疗愈衰减·60%]，75% 概率自身[瞬杀]（1 次出手）；
#   攻击 1 位 200%。神运：入场[战略闪避]；若己阵使用灵初王者修尔→双方获
#   [女仆助力·伊丽莎白]（1 大回合）。
# --------------------------------------------------------------------------- #
@register_race(6933)
class YilishabaiAutoHandler(_OldHandler):
    CNAME = "拾光闲庭·伊丽莎白"

    def __init__(self) -> None:
        super().__init__()
        self.super_decay = 0.60
        # 官方文本为「75%概率令自身获得[瞬杀]」，基类正则只认「概率获得」，此处补上
        self.super_instant_kill_chance = 0.75

    def on_battle_enter(self, engine, unit):
        super().on_battle_enter(engine, unit)
        _add(unit, "战略闪避", turns=None)
        xiuer = next(
            (a for a in self._allies(engine, unit) if "修尔" in a.name), None
        )
        if xiuer is not None:
            _add(unit, "女仆助力·伊丽莎白", turns=1, timing="big_round")
            _add(xiuer, "女仆助力·伊丽莎白", turns=1, timing="big_round")


# --------------------------------------------------------------------------- #
# 6940 永夜迷魇·维蕾塔
#   超杀 200% 1 位，出手后获 1 次[迷魇缚茧]+300 点[闪避灵力]。
#   神运：入场获 x 点[全伤提升]（x=暴击率×388）；前 3 大回合开始获[联袂闪避]；
#   受到攻击每受 100% 攻击伤害获 35 点气势。
# --------------------------------------------------------------------------- #
@register_race(6940)
class WeileitaAutoHandler(_OldHandler):
    CNAME = "永夜迷魇·维蕾塔"

    def on_battle_enter(self, engine, unit):
        super().on_battle_enter(engine, unit)
        unit.full_boost += float(round(unit.crit_rate * 388.0))

    def on_big_round_start(self, engine, unit, big_round):
        super().on_big_round_start(engine, unit, big_round)
        if not unit.alive or big_round > 3:
            return
        _add(unit, "联袂闪避", turns=1, timing="big_round")

    def on_after_cast(self, engine, unit, is_super, results):
        super().on_after_cast(engine, unit, is_super, results)
        if not is_super or not unit.alive:
            return
        _add(unit, "迷魇缚茧", turns=None)
        engine.sides[unit.team_id].dodge_spirit += 300

    def on_being_hit(self, engine, unit, attacker, hit_res, is_super):
        super().on_being_hit(engine, unit, attacker, hit_res, is_super)
        base = unit.base_hp_max or 0.0
        dmg = getattr(hit_res, "to_hp", 0.0)
        if base <= 0 or dmg <= 0:
            return
        stacks = int(dmg / base)
        if stacks <= 0:
            return
        unit.vigour = min(unit.vigour_max, unit.vigour + 35 * stacks)


# --------------------------------------------------------------------------- #
# 6963 成仁烛烬·坎德尔
#   超杀 200% 1 位，出手后令己阵生命最低 2 位恢复其 30% 基础生命上限生命
#   （可 3 次）。神运：生命值与上限 +60%；受到伤害后获 2 点通灵之魂（3 次）。
#   特殊技[异族审判]（团队标记）：以自身标记体现，供后续联动查询。
# --------------------------------------------------------------------------- #
@register_race(6963)
class KandeerAutoHandler(_OldHandler):
    CNAME = "成仁烛烬·坎德尔"

    def on_battle_enter(self, engine, unit):
        super().on_battle_enter(engine, unit)
        unit.flags.add("异族审判")

    def on_after_cast(self, engine, unit, is_super, results):
        super().on_after_cast(engine, unit, is_super, results)
        if not is_super:
            return
        used = unit.skill_budgets.get("kande_heal_uses", 0)
        if used >= 3:
            return
        unit.skill_budgets["kande_heal_uses"] = used + 1
        for ally in _lowest_hp_allies(engine, unit, 2):
            ally.apply_heal(ally.base_hp_max * 0.30)

    def on_being_hit(self, engine, unit, attacker, hit_res, is_super):
        super().on_being_hit(engine, unit, attacker, hit_res, is_super)
        if hit_res.to_hp <= 0:
            return
        used = unit.skill_budgets.get("kande_soul_uses", 0)
        if used >= 3:
            return
        unit.skill_budgets["kande_soul_uses"] = used + 1
        engine.add_soul(unit.team_id, 2, f"{unit.name}受伤加魂")


# --------------------------------------------------------------------------- #
# 6995 长生济世·药郎
#   超杀 200% 1 位，出手后获[集中·全体]（3 敌阵完整回合）、2 次[渡劫金丹]
#   （3 敌阵完整回合）、2 次[回春仙丹]（可触发 3 次）。
#   神运：免疫气势降低 +[受伤降低·30%]；前 3 大回合开始获 40% 基础生命灵盾
#   +400[格挡之力]。
# --------------------------------------------------------------------------- #
@register_race(6995)
class YaolangAutoHandler(_OldHandler):
    CNAME = "长生济世·药郎"

    def __init__(self) -> None:
        super().__init__()
        # 40% 灵盾与 400 格挡为「前 3 大回合开始」效果，非入场被动
        self.enter_block_point = 0.0
        self.enter_shield_pct = 0.0

    def on_big_round_start(self, engine, unit, big_round):
        super().on_big_round_start(engine, unit, big_round)
        if not unit.alive or big_round > 3:
            return
        unit.shield_att += float(round(unit.base_hp_max * 0.40))
        unit.block_point += 400.0

    def on_after_cast(self, engine, unit, is_super, results):
        super().on_after_cast(engine, unit, is_super, results)
        if not is_super or not unit.alive:
            return
        engine.set_focus(unit, "集中·全体", enemy_pr_turns=3)
        used = unit.skill_budgets.get("yaolang_super_uses", 0)
        if used >= 2:
            return
        unit.skill_budgets["yaolang_super_uses"] = used + 1
        for _ in range(2):
            _add(unit, "渡劫金丹", turns=3, timing="enemy_full_turn")
            _add(unit, "回春仙丹", turns=3, timing="enemy_full_turn")

"""灵初精灵 P6 批次（19 只）专属 SkillHandler。

本模块只承载下列 19 只精灵的专属机制，全部继承自
:class:`engine.skills.bwiki_auto.BwikiAutoHandler`，复用其官方文本解析出的
入场面板（灵初被动、受伤降低、伤害提升、灵盾、免疫、限次超杀资源等），
仅对其专属词条（横排/纵列目标、限次资源、专属标记、通灵之魂结算等）做补充。

注册：通过 ``register_race(race_id)`` 无参实例化（类自带 CNAME，构造时按名读取
官方技能文本）。核心公共文件（runner/damage/registry/core_pets）不在此改动。

覆盖清单：
  6989 不移之月·影月   6996 继承嫡光·以世   7004 铠甲勇士·炎龙侠
  7012 神昼光冕·拉斐尔 7061 绮梦沉沦·盖西瑞 7090 破晓魔王·莉莉丝
  7096 万象虚允·奈非利塔 7111 芙蓉国色·大乔 7131 赤妖劫火·御神
  7150 残像美神·玻丽娅 7155 彷徨之风·泽非尔 7156 甜心焦点·茜茜
  7217 森域灵汐·卡雅   7225 渊夜无终·超神   7253 幻彩画境·缪斯
  166621 破竹武圣·熊猫 166686 紫宸华绶·菲娜娜 166909 夜影狼主·修尔
  167056 眠月王者·诺雅
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, List, Optional

from ..models import (
    DamageKind,
    EffectTier,
    StatusInstance,
    Unit,
    check_attr_relation,
)
from .bwiki_auto import BwikiAutoHandler, _load_bwiki
from .registry import SkillSpec, register_race

if TYPE_CHECKING:
    from ..damage import HitResult
    from ..field import Side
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


def _attr_kinds(units: List[Unit]) -> int:
    return len({u.attr for u in units if u is not None})


def _has_named_ally(engine: "BattleEngine", team_id: int, keyword: str) -> bool:
    return any(keyword in u.name and u.alive for u in engine.sides[team_id].units)


class _RosterMidHandler(BwikiAutoHandler):
    """统一构造：从官方技能库按 CNAME 读取词条文本。"""

    CNAME: str = ""

    def __init__(self) -> None:
        entry = _load_bwiki().get(self.CNAME, {})
        super().__init__(self.CNAME, entry)

    # 常用便捷访问
    def _allies(self, engine: "BattleEngine", unit: Unit) -> List[Unit]:
        return _alive_side(engine, unit.team_id)

    def _enemies(self, engine: "BattleEngine", unit: Unit) -> List[Unit]:
        return _alive_side(engine, 1 - unit.team_id)


# --------------------------------------------------------------------------- #
# 6989 不移之月·影月
#   超杀：攻击 1 横排合计 600%；出手后降敌 2 魂，己阵每有 1 位带[免疫]/[免疫之力]再降 1 魂。
#   神运：灵初被动；出手前若上个完整回合灵初战神出手→自身[免疫]（每大回合 1 次）；
#         前 3 大回合开始，同横排生命上限最高者获得[影月幽华]（5 己阵完整回合）。
# --------------------------------------------------------------------------- #
@register_race(6989)
class YingyueAutoHandler(_RosterMidHandler):
    CNAME = "不移之月·影月"

    def __init__(self) -> None:
        super().__init__()
        # 官方文本：入场无[免疫]，超杀固定降敌 2 魂（额外按带免疫的己方精灵数再降）。
        self.enter_immunity = 0
        self.super_drop_soul = 2

    def on_team_cast_completed(self, engine, unit, actor, is_super):
        super().on_team_cast_completed(engine, unit, actor, is_super)
        if "灵初战神" in actor.name:
            unit.skill_budgets["yingyue_zs_now"] = 1

    def on_full_turn_end(self, engine, unit, ended_team_id):
        super().on_full_turn_end(engine, unit, ended_team_id)
        if ended_team_id == unit.team_id:
            if unit.skill_budgets.pop("yingyue_zs_now", 0):
                unit.skill_budgets["yingyue_zs_last"] = 1

    def on_before_cast(self, engine, unit, is_super, targets):
        super().on_before_cast(engine, unit, is_super, targets)
        if not is_super:
            return
        key = f"yingyue_immun_r{engine.current_big_round}"
        if unit.skill_budgets.get("yingyue_zs_last") and not unit.skill_budgets.get(key):
            unit.skill_budgets[key] = 1
            unit.immunity += 1

    def on_after_cast(self, engine, unit, is_super, results):
        super().on_after_cast(engine, unit, is_super, results)
        if not is_super:
            return
        count = sum(
            1
            for a in self._allies(engine, unit)
            if a.immunity > 0 or a.has_status("免疫之力")
        )
        if count > 0:
            engine.add_soul(1 - unit.team_id, -count, f"{unit.name}免疫计数降魂")

    def on_big_round_start(self, engine, unit, big_round):
        super().on_big_round_start(engine, unit, big_round)
        if not unit.alive or big_round > 3:
            return
        row = [a for a in self._allies(engine, unit) if a.y == unit.y]
        if not row:
            return
        target = max(row, key=lambda a: (a.hp_max, *a.slot_order))
        _add(target, "影月幽华", turns=5, timing="own_full_turn")


# --------------------------------------------------------------------------- #
# 6996 继承嫡光·以世 —— 通用解析已覆盖超杀（免疫强化 600%、限次获得免疫）与神运
#   （免疫气势降低、入场[免疫]、受击触发免疫回 2 魂×2）。
# --------------------------------------------------------------------------- #
@register_race(6996)
class YishiAutoHandler(_RosterMidHandler):
    CNAME = "继承嫡光·以世"


# --------------------------------------------------------------------------- #
# 7004 铠甲勇士·炎龙侠
#   超杀：出手前自身与己阵下 1 位相同神属性存活者获得[焚烬封魔]（1 次攻击）；
#         攻击 1 位 400%；出手后获得自身 50% 基础生命灵盾（可 3 次）。
#   神运：灵初被动；入场[全伤提升] = 格挡率×288；第 1 大回合按站位给额外效果，
#         另一项在第 2 大回合补齐（1/2 纵列=受伤降低30%+600格挡；第3纵列=超杀倍率永久+300%）。
# --------------------------------------------------------------------------- #
@register_race(7004)
class YanlongAutoHandler(_RosterMidHandler):
    CNAME = "铠甲勇士·炎龙侠"

    def __init__(self) -> None:
        super().__init__()
        # 官方文本的[受伤降低·30%]与 600 格挡之力是「第 1/2 纵列」站位效果，
        # 非无条件入场被动，按大回合结算（见 on_big_round_start）。
        self.dmg_red = 0.0
        self.enter_block_point = 0.0

    def on_battle_enter(self, engine, unit):
        super().on_battle_enter(engine, unit)
        unit.full_boost += float(round(unit.block_rate * 288.0))

    def get_skill_spec(self, engine, unit, is_super):
        spec = super().get_skill_spec(engine, unit, is_super)
        if is_super:
            bonus = float(unit.skill_budgets.get("yanlong_super_bonus", 0.0))
            if bonus:
                spec = SkillSpec(
                    mult_pct=spec.mult_pct + bonus,
                    total_share=spec.total_share,
                    segments=spec.segments,
                    kind=spec.kind,
                    target_mode=spec.target_mode,
                    target_count=spec.target_count,
                    attack_type=spec.attack_type,
                )
        return spec

    def _grant_tank_option(self, unit: Unit) -> None:
        _add(unit, "受伤降低", value=0.30, turns=None)
        unit.block_point += 600.0

    def on_big_round_start(self, engine, unit, big_round):
        super().on_big_round_start(engine, unit, big_round)
        if not unit.alive:
            return
        wants_tank = unit.x in (0, 1)  # 第 1/2 纵列
        if big_round == 1:
            if wants_tank:
                self._grant_tank_option(unit)
                unit.skill_budgets["yanlong_got_tank"] = 1
            else:
                unit.skill_budgets["yanlong_super_bonus"] = 300.0
                unit.skill_budgets["yanlong_got_mult"] = 1
        elif big_round == 2:
            if wants_tank and not unit.skill_budgets.get("yanlong_got_mult"):
                unit.skill_budgets["yanlong_super_bonus"] = 300.0
                unit.skill_budgets["yanlong_got_mult"] = 1
            elif not wants_tank and not unit.skill_budgets.get("yanlong_got_tank"):
                self._grant_tank_option(unit)
                unit.skill_budgets["yanlong_got_tank"] = 1

    def on_before_cast(self, engine, unit, is_super, targets):
        super().on_before_cast(engine, unit, is_super, targets)
        if not is_super:
            return
        _add(unit, "焚烬封魔", turns=1, timing="casts")
        roster = [u for u in engine.sides[unit.team_id].units if u.alive]
        try:
            idx = next(i for i, u in enumerate(roster) if u.uid == unit.uid)
        except StopIteration:
            return
        for cand in roster[idx + 1:]:
            if cand.attr == unit.attr:
                _add(cand, "焚烬封魔", turns=1, timing="casts")
                break


# --------------------------------------------------------------------------- #
# 7012 神昼光冕·拉斐尔
#   超杀：200%；第 1 次令己阵生命上限最高 2 位获得 400 格挡之力（3 次）与
#         x=目标格挡之力×5000（上限 800 万）灵盾（3 次）；第 2 次及以上获得 4 魂。
#   神运：灵初被动；攻击克制目标后降敌 1 魂；受到伤害后令己阵生命最低者回复其 100% 基础生命（2 次）。
# --------------------------------------------------------------------------- #
@register_race(7012)
class RafaelAutoHandler(_RosterMidHandler):
    CNAME = "神昼光冕·拉斐尔"

    def on_after_cast(self, engine, unit, is_super, results):
        super().on_after_cast(engine, unit, is_super, results)
        if not is_super:
            return
        cnt = unit.skill_budgets.get("rafael_super_cnt", 0) + 1
        unit.skill_budgets["rafael_super_cnt"] = cnt
        if cnt <= 3:
            allies = sorted(self._allies(engine, unit), key=lambda a: (-a.hp_max, *a.slot_order))
            for ally in allies[:2]:
                ally.block_point += 400.0
                shield = min(8_000_000.0, ally.block_point * 5000.0)
                ally.shield_att += float(round(shield))
        if cnt >= 2:
            engine.add_soul(unit.team_id, 4, f"{unit.name}第{cnt}次超杀加魂")

    def on_after_hit(self, engine, unit, target, hit_res, is_super):
        super().on_after_hit(engine, unit, target, hit_res, is_super)
        if hit_res.countered and not hit_res.dodged:
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}克制降魂")

    def on_being_hit(self, engine, unit, attacker, hit_res, is_super):
        super().on_being_hit(engine, unit, attacker, hit_res, is_super)
        if hit_res.to_hp <= 0:
            return
        used = unit.skill_budgets.get("rafael_heal_uses", 0)
        if used >= 2:
            return
        allies = self._allies(engine, unit)
        if not allies:
            return
        lowest = min(allies, key=lambda a: (a.hp, *a.slot_order))
        lowest.apply_heal(lowest.base_hp_max)
        unit.skill_budgets["rafael_heal_uses"] = used + 1


# --------------------------------------------------------------------------- #
# 7061 绮梦沉沦·盖西瑞
#   超杀：200%；出手后获得自身 250% 基础生命灵盾 + [集中·纵向] + [沉梦初醒]（可 3 次）。
#   神运：灵初被动；受到伤害后若有灵盾值则得 1 魂；第 1 大回合生命/上限 +40%
#         （每女性 +10%，上限 100%），第 2/3 大回合各回复基础生命 40%（同女性加成）。
# --------------------------------------------------------------------------- #
@register_race(7061)
class GaisiruiAutoHandler(_RosterMidHandler):
    CNAME = "绮梦沉沦·盖西瑞"

    def __init__(self) -> None:
        super().__init__()
        # 超杀资源由本类自行结算（附带集中/沉梦标记），关闭基类无条件护盾分支。
        self.super_shield_pct = 0.0
        self.enter_hp_pct = 0.0  # 生命/上限提升按官方口径放在第 1 大回合开始

    def on_after_cast(self, engine, unit, is_super, results):
        super().on_after_cast(engine, unit, is_super, results)
        if not is_super:
            return
        cnt = unit.skill_budgets.get("gaisirui_super_cnt", 0)
        if cnt >= 3:
            return
        unit.skill_budgets["gaisirui_super_cnt"] = cnt + 1
        unit.shield_att += float(round(unit.base_hp_max * 2.5))
        _add(unit, "集中·纵向", turns=1, timing="own_full_turn")
        _add(unit, "沉梦初醒", turns=None)

    def on_being_hit(self, engine, unit, attacker, hit_res, is_super):
        super().on_being_hit(engine, unit, attacker, hit_res, is_super)
        if hit_res.to_hp > 0 and unit.shield_att > 0:
            engine.add_soul(unit.team_id, 1, f"{unit.name}灵盾受击加魂")

    def on_big_round_start(self, engine, unit, big_round):
        super().on_big_round_start(engine, unit, big_round)
        if not unit.alive:
            return
        pct = 0.40  # 女性精灵数量字段缺失，按基础值结算（见交付报告未闭合项）
        if big_round == 1:
            inc = float(round(unit.base_hp_max * pct))
            unit.hp_max += inc
            unit.hp += inc
        elif big_round in (2, 3):
            unit.apply_heal(unit.base_hp_max * pct)


# --------------------------------------------------------------------------- #
# 7090 破晓魔王·莉莉丝 —— 通用解析覆盖：受伤降低 40%、入场 60% 灵盾、
#   超杀 25% 概率[瞬杀]（无男性则 100% 因缺性别字段降级为 25%）、超杀后 30% 灵盾×3。
# --------------------------------------------------------------------------- #
@register_race(7090)
class LilithAutoHandler(_RosterMidHandler):
    CNAME = "破晓魔王·莉莉丝"


# --------------------------------------------------------------------------- #
# 7096 万象虚允·奈非利塔
#   普攻：优先攻击属性克制的目标。
#   超杀：200%；出手后获得[生命补给·4000000]与自身 50% 基础生命灵盾（可 3 次）。
#   神运：灵初被动；免疫气势降低 + 受伤降低 30%；前 3 大回合获得[暴击蓄力·300%]，
#         灵盾提升至 200 万点。
# --------------------------------------------------------------------------- #
@register_race(7096)
class NefelitaAutoHandler(_RosterMidHandler):
    CNAME = "万象虚允·奈非利塔"

    def __init__(self) -> None:
        super().__init__()
        # 官方文本「获得[生命补给·4000000]和自身50%基础生命上限的灵盾值」——
        # 通用解析因前置[生命补给]数值阻断而漏判，按官方口径补 50%。
        self.super_shield_pct = 0.5

    def select_targets(self, engine, unit, is_super, spec, enemy_side):
        if is_super:
            return super().select_targets(engine, unit, is_super, spec, enemy_side)
        enemies = sorted(enemy_side.alive_units(), key=lambda u: u.slot_order)
        for cand in enemies:
            if check_attr_relation(unit.attr, cand.attr)[0]:
                return [cand]
        return super().select_targets(engine, unit, is_super, spec, enemy_side)

    def on_after_cast(self, engine, unit, is_super, results):
        used = unit.skill_budgets.get("bwiki_super_cnt", 0)
        super().on_after_cast(engine, unit, is_super, results)
        if not is_super:
            return
        if unit.skill_budgets.get("bwiki_super_cnt", 0) == used + 1:
            _add(
                unit,
                "生命补给",
                value=4_000_000.0,
                turns=None,
                timing="big_round",
            )

    def on_big_round_start(self, engine, unit, big_round):
        super().on_big_round_start(engine, unit, big_round)
        if not unit.alive or big_round > 3:
            return
        _add(unit, "暴击蓄力", value=3.0, turns=1, timing="casts")
        unit.shield_att = max(unit.shield_att, 2_000_000.0)


# --------------------------------------------------------------------------- #
# 7111 芙蓉国色·大乔 —— 通用解析覆盖超杀[二段连击]。
#   神运：攻击克制目标后降敌 1 魂（出手前固伤提升/入场免疫依赖性别字段，见未闭合项）。
# --------------------------------------------------------------------------- #
@register_race(7111)
class DaqiaoAutoHandler(_RosterMidHandler):
    CNAME = "芙蓉国色·大乔"

    def __init__(self) -> None:
        super().__init__()
        # 身前的女性精灵条件依赖性别字段（缺失），不无条件授予入场[免疫]。
        self.enter_immunity = 0

    def on_after_hit(self, engine, unit, target, hit_res, is_super):
        super().on_after_hit(engine, unit, target, hit_res, is_super)
        if hit_res.countered and not hit_res.dodged:
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}克制降魂")


# --------------------------------------------------------------------------- #
# 7131 赤妖劫火·御神 —— 通用解析覆盖超杀[灵力枷锁]。
#   神运：入场[全伤提升] = 暴击率×388；敌阵同横排合计 3 次无法行动后吸 3 魂（见未闭合项）。
# --------------------------------------------------------------------------- #
@register_race(7131)
class YushenAutoHandler(_RosterMidHandler):
    CNAME = "赤妖劫火·御神"

    def on_battle_enter(self, engine, unit):
        super().on_battle_enter(engine, unit)
        unit.full_boost += float(round(unit.crit_rate * 388.0))


# --------------------------------------------------------------------------- #
# 7150 残像美神·玻丽娅
#   普攻/超杀：攻击敌阵极限战斗力最低的 1 位；超杀出手后[灵力枷锁]。
#   神运：灵初被动；出手后降敌 2 魂（每大回合 1 次）；累计 3 次超杀令敌阵下一位出手者[灵力迷惑]（1 次）。
# --------------------------------------------------------------------------- #
@register_race(7150)
class BoliyaAutoHandler(_RosterMidHandler):
    CNAME = "残像美神·玻丽娅"

    def select_targets(self, engine, unit, is_super, spec, enemy_side):
        enemies = list(enemy_side.alive_units())
        if not enemies:
            return []
        return [min(enemies, key=lambda u: (u.fight_power, *u.slot_order))]

    def on_after_cast(self, engine, unit, is_super, results):
        super().on_after_cast(engine, unit, is_super, results)
        if not unit.alive:
            return
        rkey = f"boliya_drop_r{engine.current_big_round}"
        if not unit.skill_budgets.get(rkey):
            unit.skill_budgets[rkey] = 1
            engine.add_soul(1 - unit.team_id, -2, f"{unit.name}出手降魂")
        if is_super:
            cnt = unit.skill_budgets.get("boliya_super_cnt", 0) + 1
            unit.skill_budgets["boliya_super_cnt"] = cnt
            if cnt >= 3 and not unit.skill_budgets.get("boliya_mihuo_done"):
                unit.skill_budgets["boliya_mihuo_done"] = 1
                enemies = self._enemies(engine, unit)
                if enemies:
                    nxt = max(enemies, key=lambda u: (u.vigour, u.speed, *u.slot_order))
                    nxt.add_status(
                        StatusInstance(
                            name="灵力迷惑",
                            tier=EffectTier.LINGCHU,
                            polarity="lingchu_neg",
                            remaining_turns=1,
                            timing_unit="enemy_full_turn",
                        ),
                        resist_cost=264.0,
                    )


# --------------------------------------------------------------------------- #
# 7155 彷徨之风·泽非尔
#   超杀：200%；出手后若当前生命 ≥50% 则获得自身 150% 基础生命灵盾与[受伤降低·20%]
#         （1 大回合，可 3 次）。
#   神运：灵初被动；受伤降低 40%；前 3 大回合开始，若灵初风神存活且所在横排双方属性≥4 种，
#         获得 2 点[神风聚灵]。
# --------------------------------------------------------------------------- #
@register_race(7155)
class ZefeierAutoHandler(_RosterMidHandler):
    CNAME = "彷徨之风·泽非尔"

    def __init__(self) -> None:
        super().__init__()
        self.super_shield_pct = 0.0  # 由本类按「生命≥50%」条件结算

    def on_after_cast(self, engine, unit, is_super, results):
        super().on_after_cast(engine, unit, is_super, results)
        if not is_super:
            return
        cnt = unit.skill_budgets.get("zefeier_super_cnt", 0)
        if cnt >= 3:
            return
        if unit.hp * 2 < unit.hp_max:
            return
        unit.skill_budgets["zefeier_super_cnt"] = cnt + 1
        unit.shield_att += float(round(unit.base_hp_max * 1.5))
        _add(unit, "受伤降低", value=0.20, turns=1, timing="big_round")

    def on_big_round_start(self, engine, unit, big_round):
        super().on_big_round_start(engine, unit, big_round)
        if not unit.alive or big_round > 3:
            return
        if not _has_named_ally(engine, unit.team_id, "灵初风神"):
            return
        row_units: List[Unit] = []
        for tid in (0, 1):
            row_units.extend(u for u in engine.sides[tid].units if u.y == unit.y and u.alive)
        if _attr_kinds(row_units) >= 4:
            _add(unit, "神风聚灵", value=2.0, stacks=2, turns=None)


# --------------------------------------------------------------------------- #
# 7156 甜心焦点·茜茜
#   超杀：攻击 1 纵列 150%；出手后令目标受到自身 200% 双攻最大值的毁灭伤害。
#   神运：灵初被动；伤害提升 40%；入场若己阵有灵初王者龙炎，双方获得[女仆助力·茜茜]（1 大回合）。
# --------------------------------------------------------------------------- #
@register_race(7156)
class XixiSweetAutoHandler(_RosterMidHandler):
    CNAME = "甜心焦点·茜茜"

    def on_after_cast(self, engine, unit, is_super, results):
        super().on_after_cast(engine, unit, is_super, results)
        if not is_super:
            return
        from ..damage import strike

        seen = set()
        for hit in results:
            key = (hit.target_team, hit.target_uid)
            if key in seen:
                continue
            seen.add(key)
            target = next(
                (u for u in engine.sides[hit.target_team].units if u.uid == hit.target_uid),
                None,
            )
            if target is None or not target.alive:
                continue
            res = strike(
                unit,
                target,
                200.0,
                kind=DamageKind.DESTROY,
                rng=engine.rng,
                defending_side=engine.sides[target.team_id],
                is_super=True,
            )
            if res.died:
                engine._handle_true_deaths([target])

    def on_battle_enter(self, engine, unit):
        super().on_battle_enter(engine, unit)
        if not _has_named_ally(engine, unit.team_id, "灵初王者龙炎"):
            return
        for tid in (0, 1):
            for u in engine.sides[tid].units:
                if u.alive:
                    _add(u, "女仆助力·茜茜", turns=1, timing="big_round", source=unit)


# --------------------------------------------------------------------------- #
# 7217 森域灵汐·卡雅
#   超杀：出手前令自身所在横排站位最前的神速精灵获得 1 次[圣庭之种]（3 次）；
#         200%；出手后吸收敌阵 2 魂。
#   神运：灵初被动；免疫气势降低 + 伤害提升 20%；受伤后降敌 2 魂（3 次）。
#   英雄技：己阵神速≥4 时己阵极限战斗力最高 2 位各得 1 次[圣庭之种]。
# --------------------------------------------------------------------------- #
@register_race(7217)
class KayaAutoHandler(_RosterMidHandler):
    CNAME = "森域灵汐·卡雅"

    def on_battle_enter(self, engine, unit):
        super().on_battle_enter(engine, unit)
        speed_allies = [a for a in self._allies(engine, unit) if a.base_role() == "神速"]
        if len(speed_allies) >= 4:
            for a in sorted(speed_allies, key=lambda u: (-u.fight_power, *u.slot_order))[:2]:
                _add(a, "圣庭之种", turns=None, source=unit)

    def on_before_cast(self, engine, unit, is_super, targets):
        super().on_before_cast(engine, unit, is_super, targets)
        if not is_super:
            return
        cnt = unit.skill_budgets.get("kaya_seed_cnt", 0)
        if cnt >= 3:
            return
        rows = [
            a
            for a in self._allies(engine, unit)
            if a.y == unit.y and a.base_role() == "神速"
        ]
        if not rows:
            return
        unit.skill_budgets["kaya_seed_cnt"] = cnt + 1
        front = min(rows, key=lambda a: a.slot_order)
        _add(front, "圣庭之种", turns=None, source=unit)

    def on_after_cast(self, engine, unit, is_super, results):
        super().on_after_cast(engine, unit, is_super, results)
        if is_super:
            engine.add_soul(1 - unit.team_id, -2, f"{unit.name}吸收敌阵魂")


# --------------------------------------------------------------------------- #
# 7225 渊夜无终·超神
#   超杀：400%；出手后获得 1 次[群星闪避]，并令自身与相邻 1 位精灵（优先身前）
#         获得[生命补给·30%]（仅 3 次）。
#   神运：灵初被动；免疫气势降低 + 伤害提升 20%。
#   英雄技：己阵神速≥5，前 3 大回合开始令己阵神速精灵获得 1 次[群星闪避]。
# --------------------------------------------------------------------------- #
@register_race(7225)
class ChaoshenAutoHandler(_RosterMidHandler):
    CNAME = "渊夜无终·超神"

    def on_battle_enter(self, engine, unit):
        super().on_battle_enter(engine, unit)
        speed_allies = [a for a in self._allies(engine, unit) if a.base_role() == "神速"]
        unit.skill_budgets["chaoshen_hero_enabled"] = 1 if len(speed_allies) >= 5 else 0

    def on_after_cast(self, engine, unit, is_super, results):
        super().on_after_cast(engine, unit, is_super, results)
        if not is_super:
            return
        cnt = unit.skill_budgets.get("chaoshen_super_cnt", 0)
        if cnt >= 3:
            return
        unit.skill_budgets["chaoshen_super_cnt"] = cnt + 1
        _add(unit, "群星闪避", turns=1, timing="casts")
        receivers = [unit]
        front = engine.sides[unit.team_id].unit_at(unit.x - 1, unit.y)
        if front is not None and front.alive:
            receivers.append(front)
        else:
            nxt = engine.sides[unit.team_id].unit_at(unit.x + 1, unit.y)
            if nxt is not None and nxt.alive:
                receivers.append(nxt)
        for r in receivers:
            _add(
                r,
                "生命补给",
                value=0.30,
                turns=None,
                timing="big_round",
                meta={"mode": "pct"},
                source=unit,
            )

    def on_big_round_start(self, engine, unit, big_round):
        super().on_big_round_start(engine, unit, big_round)
        if not unit.alive or big_round > 3:
            return
        if not unit.skill_budgets.get("chaoshen_hero_enabled"):
            return
        for a in self._allies(engine, unit):
            if a.base_role() == "神速":
                _add(a, "群星闪避", turns=1, timing="casts")


# --------------------------------------------------------------------------- #
# 7253 幻彩画境·缪斯
#   超杀：200%；出手后若己阵神属性种类 ≥6 则令敌阵全体[伤害降低·60%]（8 敌阵完整回合）。
#   神运：灵初被动；受到逆属性克制攻击后降敌 3 魂（3 次）；
#         入场若神属性种类 ≥6，令己阵生命上限最高者获得[色彩同调]。
# --------------------------------------------------------------------------- #
@register_race(7253)
class MuseAutoHandler(_RosterMidHandler):
    CNAME = "幻彩画境·缪斯"

    def on_battle_enter(self, engine, unit):
        super().on_battle_enter(engine, unit)
        if _attr_kinds(self._allies(engine, unit)) >= 6:
            top = max(self._allies(engine, unit), key=lambda a: (a.hp_max, *a.slot_order))
            _add(top, "色彩同调", turns=None, source=unit)

    def on_after_cast(self, engine, unit, is_super, results):
        super().on_after_cast(engine, unit, is_super, results)
        if not is_super:
            return
        if _attr_kinds(self._allies(engine, unit)) < 6:
            return
        for enemy in self._enemies(engine, unit):
            _add(
                enemy,
                "伤害降低",
                value=0.60,
                turns=8,
                timing="enemy_full_turn",
                source=unit,
            )

    def on_being_hit(self, engine, unit, attacker, hit_res, is_super):
        super().on_being_hit(engine, unit, attacker, hit_res, is_super)
        if not hit_res.countered or hit_res.dodged:
            return
        used = unit.skill_budgets.get("muse_counter_uses", 0)
        if used >= 3:
            return
        unit.skill_budgets["muse_counter_uses"] = used + 1
        engine.add_soul(1 - unit.team_id, -3, f"{unit.name}逆属性降魂")


# --------------------------------------------------------------------------- #
# 166621 破竹武圣·熊猫
#   神运 1：免疫初级负面/控制，非直接伤害降 0；攻/被攻不增气势；大回合开始回满气势（第 1 大回合除外）。
#   神运 2：入场 60% 基础生命灵盾（基类已解析）。
#   神运 3：前 6 个己阵完整回合结束后获得自身 25% 基础生命灵盾，若满血额外获得[固伤提升·1250]（1 次完整出手）。
# --------------------------------------------------------------------------- #
@register_race(166621)
class PandaAutoHandler(_RosterMidHandler):
    CNAME = "破竹武圣·熊猫"

    def on_battle_enter(self, engine, unit):
        super().on_battle_enter(engine, unit)
        unit.flags.add("免疫初级负面效果")
        unit.flags.add("免疫控制")

    def on_big_round_start(self, engine, unit, big_round):
        super().on_big_round_start(engine, unit, big_round)
        if unit.alive and big_round >= 2:
            unit.vigour = unit.vigour_max

    def on_full_turn_end(self, engine, unit, ended_team_id):
        super().on_full_turn_end(engine, unit, ended_team_id)
        if ended_team_id != unit.team_id or not unit.alive:
            return
        used = unit.skill_budgets.get("panda_shield_rounds", 0)
        if used >= 6:
            return
        unit.skill_budgets["panda_shield_rounds"] = used + 1
        unit.shield_att += float(round(unit.base_hp_max * 0.25))
        if unit.hp >= unit.hp_max:
            unit.flat_boost += 1250.0
            unit.skill_budgets["panda_flat_pending"] = 1

    def on_after_cast(self, engine, unit, is_super, results):
        super().on_after_cast(engine, unit, is_super, results)
        if unit.skill_budgets.pop("panda_flat_pending", 0):
            unit.flat_boost = max(0.0, unit.flat_boost - 1250.0)


# --------------------------------------------------------------------------- #
# 166686 紫宸华绶·菲娜娜
#   超杀：攻击各横排最靠前的敌人，合计 900%。
#   神运：灵初被动；攻击逆克制不减伤；攻击神平衡/神盾前暴击率 +10%；
#         出手前[全伤提升·4000]（1 次完整出手）；攻击前若目标无灵盾→[疗愈衰减·45%]。
# --------------------------------------------------------------------------- #
@register_race(166686)
class FeinanaAutoHandler(_RosterMidHandler):
    CNAME = "紫宸华绶·菲娜娜"

    def select_targets(self, engine, unit, is_super, spec, enemy_side):
        if not is_super:
            return super().select_targets(engine, unit, is_super, spec, enemy_side)
        enemies = list(enemy_side.alive_units())
        if not enemies:
            return []
        rows = sorted({u.y for u in enemies})
        out: List[Unit] = []
        for y in rows:
            row = [u for u in enemies if u.y == y]
            out.append(min(row, key=lambda u: (u.x, u.uid)))
        return out

    def on_before_cast(self, engine, unit, is_super, targets):
        super().on_before_cast(engine, unit, is_super, targets)
        if is_super:
            unit.full_boost += 4000.0
            unit.skill_budgets["feinana_flat_pending"] = 1
        for t in targets:
            if t.base_role() in ("神平衡", "神盾"):
                unit.crit_rate += 0.10
            if t.shield_att <= 0:
                _add(
                    t,
                    "疗愈衰减",
                    value=0.45,
                    polarity="lingchu_neg",
                    source=unit,
                )

    def on_after_cast(self, engine, unit, is_super, results):
        super().on_after_cast(engine, unit, is_super, results)
        if unit.skill_budgets.pop("feinana_flat_pending", 0):
            unit.full_boost = max(0.0, unit.full_boost - 4000.0)


# --------------------------------------------------------------------------- #
# 166909 夜影狼主·修尔
#   超杀：200%；出手后令目标降气势 100（自身不耗抵抗，目标可消耗 165 抵抗无效），
#         并在己阵下 3 个完整回合结束后获得 200 点[闪避灵力]（可 3 次）。
#   神运：灵初被动；入场[战略闪避]（可强化至 2/3 级）；受到攻击前若己阵闪避灵力 ≤200
#         则令己阵获得 800 点[闪避灵力]（仅 1 次）。
#   英雄技：己阵神暗/神无极 ≥5 时前 3 大回合开始令灵初王者修尔获得 2 次[血月君临]。
# --------------------------------------------------------------------------- #
@register_race(166909)
class XiuerAutoHandler(_RosterMidHandler):
    CNAME = "夜影狼主·修尔"

    def on_battle_enter(self, engine, unit):
        super().on_battle_enter(engine, unit)
        unit.add_status(
            StatusInstance(
                name="战略闪避",
                tier=EffectTier.LINGCHU,
                polarity="lingchu_pos",
                remaining_turns=None,
            ),
            enhance_cost=220.0,
        )
        dark = [
            a
            for a in self._allies(engine, unit)
            if a.attr in ("神暗", "神无极")
        ]
        unit.skill_budgets["xiuer_hero_enabled"] = 1 if len(dark) >= 5 else 0

    def on_big_round_start(self, engine, unit, big_round):
        super().on_big_round_start(engine, unit, big_round)
        if not unit.alive or big_round > 3:
            return
        if not unit.skill_budgets.get("xiuer_hero_enabled"):
            return
        for a in self._allies(engine, unit):
            if "灵初王者修尔" in a.name:
                _add(a, "血月君临", stacks=2, turns=None)

    def on_after_cast(self, engine, unit, is_super, results):
        super().on_after_cast(engine, unit, is_super, results)
        if not is_super:
            return
        cnt = unit.skill_budgets.get("xiuer_super_cnt", 0) + 1
        unit.skill_budgets["xiuer_super_cnt"] = cnt
        for hit in results:
            target = next(
                (u for u in engine.sides[hit.target_team].units if u.uid == hit.target_uid),
                None,
            )
            if target is None or not target.alive:
                continue
            if target.resist_point >= 165:
                target.resist_point -= 165
            else:
                target.vigour = max(0, target.vigour - 100)
        if cnt <= 3:
            due = list(unit.skill_budgets.get("xiuer_dodge_due", []))
            due.append(3)
            unit.skill_budgets["xiuer_dodge_due"] = due

    def on_full_turn_end(self, engine, unit, ended_team_id):
        super().on_full_turn_end(engine, unit, ended_team_id)
        if ended_team_id != unit.team_id:
            return
        due = list(unit.skill_budgets.get("xiuer_dodge_due", []))
        if not due:
            return
        remain = []
        fired = 0
        for n in due:
            n -= 1
            if n <= 0:
                fired += 1
            else:
                remain.append(n)
        unit.skill_budgets["xiuer_dodge_due"] = remain
        if fired:
            engine.sides[unit.team_id].dodge_spirit += 200 * fired

    def on_being_hit(self, engine, unit, attacker, hit_res, is_super):
        super().on_being_hit(engine, unit, attacker, hit_res, is_super)
        if unit.skill_budgets.get("xiuer_spirit_once"):
            return
        side = engine.sides[unit.team_id]
        if side.dodge_spirit <= 200:
            unit.skill_budgets["xiuer_spirit_once"] = 1
            side.dodge_spirit += 800


# --------------------------------------------------------------------------- #
# 167056 眠月王者·诺雅
#   普攻/超杀：攻击敌阵最后 1 位（400%）；超杀出手后令己阵女性精灵获得 1 次[免疫]
#   （全阵共享 1 次；可 3 次）。
#   神运：灵初被动；攻击克制目标后降敌 1 魂；出手后若自身有[连携]则得 2 魂（每大回合 2 次）。
#   英雄技：己阵女性≥5 时前 3 大回合开始己阵各横排最前女性获得 1 次[浮光回响]。
# --------------------------------------------------------------------------- #
@register_race(167056)
class NuoyaAutoHandler(_RosterMidHandler):
    CNAME = "眠月王者·诺雅"

    def __init__(self) -> None:
        super().__init__()
        self.super_immunity = 0  # 超杀免疫是全阵共享，由本类结算

    def select_targets(self, engine, unit, is_super, spec, enemy_side):
        enemies = list(enemy_side.alive_units())
        if not enemies:
            return []
        return [max(enemies, key=lambda u: u.slot_order)]

    def on_after_hit(self, engine, unit, target, hit_res, is_super):
        super().on_after_hit(engine, unit, target, hit_res, is_super)
        if hit_res.countered and not hit_res.dodged:
            engine.add_soul(1 - unit.team_id, -1, f"{unit.name}克制降魂")

    def on_after_cast(self, engine, unit, is_super, results):
        super().on_after_cast(engine, unit, is_super, results)
        if is_super:
            cnt = unit.skill_budgets.get("nuoya_team_immun", 0)
            if cnt < 3:
                unit.skill_budgets["nuoya_team_immun"] = cnt + 1
                engine.sides[unit.team_id].team_immunity += 1
        if not unit.alive:
            return
        rkey = f"nuoya_soul_r{engine.current_big_round}"
        used = unit.skill_budgets.get(rkey, 0)
        if used < 2 and (unit.combo_ready or unit.has_status("连携")):
            unit.skill_budgets[rkey] = used + 1
            engine.add_soul(unit.team_id, 2, f"{unit.name}连携加魂")

"""[灵初] P3 Meta-New 专属技能处理器（16 只）。

本模块严格按 data/bwiki_pets_skills.json 官方技能文本实现，复用现有
``SkillHandler`` / ``StatusInstance`` / ``EffectTier`` / ``ReviveCharge`` 等引擎
接口。所有倍率、概率、阈值、持续回合数均取自官方词条，未做拟合或硬编码数值。

隔离约束：本模块只新增处理器并注册，不修改任何公共核心文件（core_pets.py /
runner.py / damage.py / registry.py）。个别依赖引擎当前缺失的“受击前/释放前”全局
钩子的词条，以近似时点实现并在交付报告“未闭合项”中单列。
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Dict, List, Optional

from ..models import (
    DamageKind,
    EffectTier,
    ReviveCharge,
    StatusInstance,
    Unit,
    normalize_attr,
)
from .registry import SkillHandler, SkillSpec, register_race
from .core_pets import (
    KunwuHandler,
    NuoyaRiyueHandler,
    _add_death_revive,
    _grant_lingdun,
)

if TYPE_CHECKING:  # pragma: no cover
    from ..damage import HitResult
    from ..field import Side
    from ..runner import BattleEngine


# --------------------------------------------------------------------------- #
# 通用小工具
# --------------------------------------------------------------------------- #
def _find_unit(engine: "BattleEngine", uid: int) -> Optional[Unit]:
    for side in engine.sides.values():
        for u in side.units:
            if u.uid == uid:
                return u
    return None


def _top_by(units: List[Unit], key) -> Optional[Unit]:
    pool = list(units)
    return max(pool, key=key) if pool else None


def _highest_vigour_attacker(engine: "BattleEngine", team_id: int) -> Optional[Unit]:
    cands = [u for u in engine.sides[team_id].alive_units() if u.base_role() == "神攻"]
    return _top_by(cands, key=lambda u: (u.vigour, u.fight_power, -u.uid))


def _highest_fp_attacker(engine: "BattleEngine", team_id: int) -> Optional[Unit]:
    cands = [u for u in engine.sides[team_id].alive_units() if u.base_role() == "神攻"]
    return _top_by(cands, key=lambda u: (u.fight_power, u.atk, -u.uid))


def _row_last(enemy_side: "Side", y: int) -> Optional[Unit]:
    row = [u for u in enemy_side.alive_units() if u.y == y]
    return _top_by(row, key=lambda u: (u.x, -u.uid))


def _contract_allies(engine: "BattleEngine", unit: Unit) -> List[Unit]:
    return [u for u in engine.sides[unit.team_id].units if u.is_contract and u.uid != unit.uid]


def _is_full_hp(unit: Unit) -> bool:
    return unit.alive and unit.hp >= unit.hp_max - 1e-6


def _add_lingshu_resistible(target: Unit, *, team_id: int, source_uid: int) -> None:
    """施加[灵力枷锁]（1 次出手，可消耗 264 抵抗之力抵消）。"""
    target.add_status(
        StatusInstance(
            name="灵力枷锁",
            tier=EffectTier.LINGCHU,
            polarity="lingchu_neg",
            remaining_turns=1,
            timing_unit="casts",
            source_unit_id=source_uid,
            source_team_id=team_id,
        ),
        resist_cost=264.0,
    )


# --------------------------------------------------------------------------- #
# 7342 渊尽诡述·薄伽丘（神平衡 / 神幻 / 超魔攻）
# --------------------------------------------------------------------------- #
@register_race(7342)
class BojiaqiuYuanjinHandler(SkillHandler):
    """[灵初]渊尽诡述·薄伽丘：600% 单体 + 50% 灵盾(3 次)+ 吸敌 2 魂，
    免疫气势降低 / 受伤降低 30%，受击前换格挡之力(近似于受击后结算)。"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.flags.add("免疫气势降低")
        unit.dmg_red = min(0.60, unit.dmg_red + 0.30)

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=600.0 if is_super else 200.0, attack_type="magical")

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super or not unit.alive:
            return
        if unit.skill_budgets.get("bojia_shield", 0) < 3:
            unit.skill_budgets["bojia_shield"] = unit.skill_budgets.get("bojia_shield", 0) + 1
            _grant_lingdun(unit, 0.50)
        engine.add_soul(1 - unit.team_id, -2, f"{unit.name}超杀吸魂")

    def on_being_hit(self, engine: "BattleEngine", unit: Unit, attacker: Unit,
                     hit_res: "HitResult", is_super: bool) -> None:
        # 词条为“受到攻击前”，引擎无受击前钩子，此处于受击后结算，从下一次受击起生效（见未闭合项）。
        if hit_res is None or hit_res.to_hp <= 0 or not unit.alive:
            return
        if unit.skill_budgets.get("bojia_block", 0) >= 3:
            return
        unit.skill_budgets["bojia_block"] = unit.skill_budgets.get("bojia_block", 0) + 1
        unit.block_point += 200.0
        if attacker is not None:
            attacker.block_point = max(0.0, attacker.block_point - 200.0)


# --------------------------------------------------------------------------- #
# 7346 万界寻观·塔梨（神盾 / 神灵 / 超魔攻）
# --------------------------------------------------------------------------- #
@register_race(7346)
class TaliWanjieHandler(SkillHandler):
    """[灵初]万界寻观·塔梨：超杀前 75% 得[瞬杀]、优先打隐身、100% 灵盾(3 次)+
    [集中·全体](3 敌回合,3 次)；受伤降低 40%，5 次[危机信号]。"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.dmg_red = min(0.60, unit.dmg_red + 0.40)
        unit.skill_budgets["tali_crisis"] = 5

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        # 超杀前 75% 概率获得[瞬杀]（+3,999,999 固伤，1 次攻击）。
        if is_super and engine.rng.random() < 0.75:
            return SkillSpec(mult_pct=200.0, attack_type="magical",
                             prefer_stealth=True, instant_kill_flat=3_999_999.0)
        return SkillSpec(mult_pct=200.0, attack_type="magical", prefer_stealth=True)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super or not unit.alive:
            return
        if unit.skill_budgets.get("tali_shield", 0) < 3:
            unit.skill_budgets["tali_shield"] = unit.skill_budgets.get("tali_shield", 0) + 1
            _grant_lingdun(unit, 1.0)
        if unit.skill_budgets.get("tali_focus", 0) < 3:
            unit.skill_budgets["tali_focus"] = unit.skill_budgets.get("tali_focus", 0) + 1
            engine.set_focus(unit, "集中·全体", enemy_pr_turns=3)

    def on_being_hit(self, engine: "BattleEngine", unit: Unit, attacker: Unit,
                     hit_res: "HitResult", is_super: bool) -> None:
        if hit_res is None or hit_res.to_hp <= 0:
            return
        if unit.skill_budgets.get("tali_crisis", 0) <= 0:
            return
        enemy_side = engine.sides[1 - unit.team_id]
        same_pos = next((u for u in enemy_side.alive_units() if u.x == unit.x and u.y == unit.y), None)
        if same_pos is None:
            return
        unit.skill_budgets["tali_crisis"] -= 1
        if same_pos.immunity > 0:
            same_pos.immunity -= 1
        elif same_pos.no_damage > 0:
            same_pos.no_damage -= 1
        else:
            same_pos.block_point = max(0.0, same_pos.block_point - 400.0)


# --------------------------------------------------------------------------- #
# 7395 执辉圣骑士·白起（神盾 / 神光 / 超物攻）
# --------------------------------------------------------------------------- #
@register_race(7395)
class BaiqiZhihuiHandler(SkillHandler):
    """[灵初]执辉圣骑士·白起：超杀后[集中·全体]+[执辉圣骑](3 敌回合,3 次)；
    免疫气势降低 / 受伤降低 30% / 生命与上限 +100%。"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.flags.add("免疫气势降低")
        unit.dmg_red = min(0.60, unit.dmg_red + 0.30)
        if not unit.from_replay:
            unit.hp_max += unit.base_hp_max * 1.0
            unit.hp += unit.base_hp_max * 1.0

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0, attack_type="physical")

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super or not unit.alive:
            return
        if unit.skill_budgets.get("baiqi_focus", 0) < 3:
            unit.skill_budgets["baiqi_focus"] = unit.skill_budgets.get("baiqi_focus", 0) + 1
            engine.set_focus(unit, "集中·全体", enemy_pr_turns=3)
        if unit.skill_budgets.get("baiqi_zhihui", 0) < 3:
            unit.skill_budgets["baiqi_zhihui"] = unit.skill_budgets.get("baiqi_zhihui", 0) + 1
            unit.add_status(
                StatusInstance(
                    name="执辉圣骑",
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=3,
                    timing_unit="enemy_full_turn",
                )
            )

    def on_being_hit(self, engine: "BattleEngine", unit: Unit, attacker: Unit,
                     hit_res: "HitResult", is_super: bool) -> None:
        if not unit.has_status("执辉圣骑") or not unit.alive:
            return
        if unit.hp <= unit.hp_max * 0.5:
            unit.apply_heal(unit.base_hp_max * 0.20)
        else:
            _grant_lingdun(unit, 0.50)


# --------------------------------------------------------------------------- #
# 7397 辉金龙皇·阿瑞斯（神盾 / 神光 / 超物攻）
# --------------------------------------------------------------------------- #
@register_race(7397)
class AresHuilongHandler(SkillHandler):
    """[灵初]辉金龙皇·阿瑞斯：超杀后辅助极限战力最高神攻(回血+死复+连携储备,3 次)；
    出手后变身圣盾形态(1 大回合)+[集中·横向]+75% 灵盾+[生命补给·50%]；受伤降低 40%。"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.dmg_red = min(0.60, unit.dmg_red + 0.40)

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0, attack_type="physical")

    def _in_shield_form(self, engine: "BattleEngine", unit: Unit) -> bool:
        return (("圣盾形态" in unit.flags)
                and unit.skill_budgets.get("ares_form_round") == engine.current_big_round)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not unit.alive:
            return
        # 圣盾形态下，普攻/超杀额外辅助己阵气势最高的神攻获得灵盾。
        if self._in_shield_form(engine, unit):
            ally = _highest_vigour_attacker(engine, unit.team_id)
            if ally is not None:
                pct = 1.50 if is_super else 0.50
                ally.shield_att += round(unit.base_hp_max * pct)
        # 超杀后：辅助极限战力最高 1 位神攻，回血 + 死复 + 连携储备（可触发 3 次）。
        if is_super and unit.skill_budgets.get("ares_support", 0) < 3:
            ally = _highest_fp_attacker(engine, unit.team_id)
            if ally is not None:
                unit.skill_budgets["ares_support"] = unit.skill_budgets.get("ares_support", 0) + 1
                ally.apply_heal(unit.base_hp_max * 0.50)
                _add_death_revive(ally, 0.50, "死亡复生·50%")
                engine.grant_combo_reserve(ally)
        # 出手后变身圣盾形态（每大回合 1 次，共 3 次）。
        if (unit.skill_budgets.get("ares_form_cnt", 0) < 3
                and unit.skill_budgets.get("ares_form_last_round") != engine.current_big_round):
            unit.skill_budgets["ares_form_cnt"] = unit.skill_budgets.get("ares_form_cnt", 0) + 1
            unit.skill_budgets["ares_form_last_round"] = engine.current_big_round
            unit.flags.add("圣盾形态")
            unit.skill_budgets["ares_form_round"] = engine.current_big_round
            engine.set_focus(unit, "集中·横向", full_turns=1)
            _grant_lingdun(unit, 0.75)
            unit.add_status(
                StatusInstance(
                    name="生命补给",
                    value=0.50,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="big_round",
                )
            )


# --------------------------------------------------------------------------- #
# 7447 / 7471 昼夜引曙·诺雅 / 日月临曦·诺雅（神平衡 / 神光 / 超魔攻）
# --------------------------------------------------------------------------- #
@register_race(7447, 7471)
class NuoyaRiyueMetaHandler(NuoyaRiyueHandler):
    """[灵初]昼夜引曙·诺雅 / 日月临曦·诺雅：与 7481/7482 同机制，复用父类实现。
    100% 单体 → 通灵后 200% 双目标，[星月同辉]/[星月异彩] 按四属性门槛触发。"""


# --------------------------------------------------------------------------- #
# 7523 夜羽冥黯·洛世琦（神平衡 / 神暗 / 超物攻）
# --------------------------------------------------------------------------- #
@register_race(7523)
class LuoshiqiYeyuHandler(SkillHandler):
    """[灵初]夜羽冥黯·洛世琦：500% + 75% 灵盾(3 次)+ 降敌 3 魂；[免疫之力]+400 格挡；
    若己阵有灵初王者诺亚则获[女仆助力·洛世琦](6 己回合)。"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.add_status(StatusInstance("免疫之力", tier=EffectTier.LINGCHU, polarity="lingchu_pos"))
        unit.block_point += 400.0
        noah = next(
            (u for u in engine.sides[unit.team_id].units
             if u.uid != unit.uid and "诺亚" in u.name and "王者" in u.name),
            None,
        )
        if noah is not None:
            unit.flags.add("nuwa_zhuli_lsq")
            unit.skill_budgets["nuwa_rounds_left"] = 6

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=500.0 if is_super else 200.0, attack_type="physical")

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super or not unit.alive:
            return
        if unit.skill_budgets.get("lsq_shield", 0) < 3:
            unit.skill_budgets["lsq_shield"] = unit.skill_budgets.get("lsq_shield", 0) + 1
            _grant_lingdun(unit, 0.75)
        engine.add_soul(1 - unit.team_id, -3, f"{unit.name}超杀降魂")

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        if "nuwa_zhuli_lsq" not in unit.flags or ended_team_id != unit.team_id:
            return
        if unit.skill_budgets.get("nuwa_rounds_left", 0) <= 0:
            return
        unit.skill_budgets["nuwa_rounds_left"] -= 1
        noah = next(
            (u for u in engine.sides[unit.team_id].alive_units()
             if "诺亚" in u.name and "王者" in u.name),
            None,
        )
        if noah is not None:
            noah.vigour = min(130, noah.vigour + 20)
        if unit.alive:
            unit.block_point += 200.0


# --------------------------------------------------------------------------- #
# 7537 圣空镇世·斗战胜佛（神攻 / 神火 / 超物攻）
# --------------------------------------------------------------------------- #
@register_race(7537)
class DoushengShengkongHandler(SkillHandler):
    """[灵初]圣空镇世·斗战胜佛：300%，超杀后[二段连击]；[固伤提升·8000]；
    攻击神平衡/神盾前[固伤提升·2000]；第 3 次攻击后令目标[灵力枷锁]。"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.flat_boost += 8000.0
        unit.skill_budgets["dou_atk_cnt"] = 0

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=300.0, attack_type="physical")

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if any(t.base_role() in ("神平衡", "神盾") for t in targets):
            unit.add_status(
                StatusInstance(
                    name="固伤提升",
                    value=2000.0,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="casts",
                    applied_before_cast=True,
                )
            )
            unit.skill_budgets["dou_boost2000"] = 1

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not unit.alive:
            return
        # 攻击后移除[固伤提升·2000]（永久 8000 保留）。
        if unit.skill_budgets.pop("dou_boost2000", 0):
            for st in list(unit.statuses):
                if st.name == "固伤提升" and abs(st.value - 2000.0) < 1e-6:
                    unit.statuses.remove(st)
                    break
        # 超杀后获得[二段连击]（额外出手 2 次）。
        if is_super and results:
            engine.enqueue_extra_hit(unit, 2)
        # 第 3 次攻击后令目标[灵力枷锁]。
        if results:
            cnt = unit.skill_budgets.get("dou_atk_cnt", 0) + 1
            unit.skill_budgets["dou_atk_cnt"] = cnt
            if cnt == 3:
                tgt = _find_unit(engine, results[0].target_uid)
                if tgt is not None:
                    _add_lingshu_resistible(tgt, team_id=unit.team_id, source_uid=unit.uid)


# --------------------------------------------------------------------------- #
# 7549 血烬堕天·路西法（神速 / 神火 / 超物攻）
# --------------------------------------------------------------------------- #
@register_race(7549)
class LuciferXuejinHandler(SkillHandler):
    """[灵初]血烬堕天·路西法：200%，超杀后令目标[灵力枷锁]；1 次[死亡复生·50%]；
    攻击前令目标降 400 格挡之力。"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        _add_death_revive(unit, 0.50, "死亡复生·50%")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0, attack_type="physical")

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        for t in targets:
            t.block_point = max(0.0, t.block_point - 400.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super or not results:
            return
        tgt = _find_unit(engine, results[0].target_uid)
        if tgt is not None:
            _add_lingshu_resistible(tgt, team_id=unit.team_id, source_uid=unit.uid)


# --------------------------------------------------------------------------- #
# 7552 创启元煌·昆吾（神平衡 / 神火 / 超物攻）
# --------------------------------------------------------------------------- #
@register_race(7552)
class KunwuChuangqiHandler(KunwuHandler):
    """[灵初]创启元煌·昆吾：官方文本普攻/超杀各 100%（无[连击]）；
    受伤降低 30%，沿用昆吾通灵[创始合一]/[创始开初]判定。"""

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=100.0)

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        # 文本未记载二段连击，不追加额外出手。
        return


# --------------------------------------------------------------------------- #
# 7569 杀神戮魂·死令（神攻 / 神火 / 超物攻）
# --------------------------------------------------------------------------- #
@register_race(7569)
class SilingShashenHandler(SkillHandler):
    """[灵初]杀神戮魂·死令：800% 单体，出手前[暴伤提升·100%]+[无视格挡]；
    己阵回合末暴击率 +5%(叠至 +100%)；敌阵同排有[龙尊权能]则获[杀神戮魂]。"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        # 若敌阵同横排存在[龙尊权能]精灵，获得[杀神戮魂]。
        enemy_side = engine.sides[1 - unit.team_id]
        for e in enemy_side.units:
            if e.y == unit.y and "龙尊权能" in e.flags:
                unit.flags.add("杀神戮魂")
                break

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=800.0 if is_super else 200.0, attack_type="physical")

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if is_super:
            for sname, val in (("暴伤提升", 1.0), ("无视格挡", 0.0)):
                unit.add_status(
                    StatusInstance(
                        name=sname,
                        value=val,
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_pos",
                        remaining_turns=1,
                        timing_unit="casts",
                        applied_before_cast=True,
                    )
                )

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if "杀神戮魂" not in unit.flags or not results:
            return
        from ..damage import apply_splash_damage

        enemy_side = engine.sides[1 - unit.team_id]
        for _ in range(2):
            for hr in results:
                tgt = _find_unit(engine, hr.target_uid)
                if tgt is None:
                    continue
                row_units = [u for u in enemy_side.alive_units() if u.y == tgt.y]
                if not row_units:
                    continue
                victim = _top_by(row_units, key=lambda u: (u.hp_max, -u.uid))
                apply_splash_damage(unit, victim, float(hr.to_hp), hr.mult_pct, 0.50,
                                    rng=engine.rng)

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        if ended_team_id != unit.team_id or not unit.alive:
            return
        ramp = unit.skill_budgets.get("siling_crit_ramp", 0.0)
        if ramp < 1.0:
            step = min(0.05, 1.0 - ramp)
            unit.skill_budgets["siling_crit_ramp"] = ramp + step
            unit.crit_rate += step


# --------------------------------------------------------------------------- #
# 7602 赤曜烈阳·龙君焰（神攻 / 神火 / 超物攻）
# --------------------------------------------------------------------------- #
@register_race(7602)
class LongjunyanChiyaoHandler(SkillHandler):
    """[灵初]赤曜烈阳·龙君焰：800% 单体，出手前[全伤提升·3000](5 己回合)；
    入场常驻[全伤提升·1500]。"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.full_boost += 1500.0

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=800.0 if is_super else 200.0, attack_type="physical")

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if is_super:
            unit.add_status(
                StatusInstance(
                    name="全伤提升",
                    value=3000.0,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=5,
                    timing_unit="own_pr",
                    applied_before_cast=True,
                )
            )


# --------------------------------------------------------------------------- #
# 7632 造化凝光·弥娅（神平衡 / 神幻 / 超魔攻）
# --------------------------------------------------------------------------- #
@register_race(7632)
class MiyaZaohuaHandler(SkillHandler):
    """[灵初]造化凝光·弥娅：受伤降低 30%；通灵按神幻/神光/神火门槛触发
    [造化归一]或[造化万象]。"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.dmg_red = min(0.60, unit.dmg_red + 0.30)
        counts: Dict[str, int] = {}
        for u in engine.sides[unit.team_id].units:
            if u.is_contract or u.is_envoy:
                continue
            na = normalize_attr(u.attr)
            counts[na] = counts.get(na, 0) + 1
        if any(counts.get(a, 0) >= 5 for a in ("神幻", "神光", "神火")):
            unit.flags.add("造化归一")
        elif (all(counts.get(a, 0) >= 1 for a in ("神幻", "神光", "神火", "神无极"))
              and all(counts.get(a, 0) <= 3 for a in ("神幻", "神光", "神火", "神无极"))):
            unit.flags.add("造化万象")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=100.0, attack_type="magical")

    def on_resonance(self, engine: "BattleEngine", unit: Unit) -> None:
        team_units = engine.sides[unit.team_id].alive_units()
        if "造化归一" in unit.flags:
            if unit.skill_budgets.get("zaohua_guiyi_used", 0) == 0:
                unit.skill_budgets["zaohua_guiyi_used"] = 1
                my_attr = normalize_attr(unit.attr)
                for ally in engine.sides[unit.team_id].alive_units():
                    if normalize_attr(ally.attr) == my_attr and ally.enhance_point >= 100.0:
                        ally.enhance_point -= 100.0
                        ally.flags.add("元素共鸣")
            else:
                engine.add_soul(unit.team_id, 6, f"{unit.name}通灵+6魂")
                low = _top_by(team_units, key=lambda u: (u.hp / max(1.0, u.hp_max), -u.uid))
                if low is not None:
                    low.apply_heal(low.base_hp_max * 0.50)
        elif "造化万象" in unit.flags:
            for ally in team_units:
                ally.add_status(
                    StatusInstance(
                        name="伤害提升",
                        value=0.50,
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_pos",
                        remaining_turns=6,
                        timing_unit="own_pr",
                    )
                )
            pool = sorted(team_units, key=lambda u: (u.hp / max(1.0, u.hp_max), -u.uid))[:2]
            for ally in pool:
                ally.apply_heal(ally.base_hp_max * 0.50)


# --------------------------------------------------------------------------- #
# 7664 斩灭诸恶·正义（神攻 / 神幻 / 超物攻）
# --------------------------------------------------------------------------- #
@register_race(7664)
class ZhengyiZhanmieHandler(SkillHandler):
    """[灵初]斩灭诸恶·正义：200%，超杀 3 位 300%；携契约时召唤并给契约 1 次[死亡复生·50%]，
    自身获[死亡复生·50%]+[暴击蓄力·100%]+[断恶之刃]。"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        contracts = _contract_allies(engine, unit)
        if not contracts:
            return
        _add_death_revive(unit, 0.50, "死亡复生·50%")
        for c in contracts:
            _add_death_revive(c, 0.50, "死亡复生·50%")
        unit.add_status(
            StatusInstance(
                name="暴击蓄力",
                value=1.0,
                tier=EffectTier.LINGCHU,
                polarity="lingchu_pos",
                remaining_turns=1,
                timing_unit="casts",
            )
        )
        unit.flags.add("duane_zhiren_ready")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        # [断恶之刃]：释放超杀前若自身与契约精灵都满血，获[广域打击·3]（1 次出手，仅 1 次）。
        if is_super and "duane_zhiren_ready" in unit.flags:
            contracts = _contract_allies(engine, unit)
            if contracts and all(_is_full_hp(c) for c in contracts) and _is_full_hp(unit):
                unit.flags.discard("duane_zhiren_ready")
                unit.add_status(
                    StatusInstance(
                        name="广域打击",
                        value=3.0,
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_pos",
                        remaining_turns=1,
                        timing_unit="casts",
                    )
                )
        if is_super:
            # 战报实证（replay8_luyin / trial_zhengyi_duola）：超杀对 3 位各结算 300%，
            # 采用逐目标 300%（total_share=False），与现有 BwikiAuto 及真实战报数值一致。
            return SkillSpec(mult_pct=300.0, target_mode="multi",
                             target_count=3, attack_type="physical")
        return SkillSpec(mult_pct=200.0, attack_type="physical")


# --------------------------------------------------------------------------- #
# 7684 天秤之冕·正义（神盾 / 神幻 / 超物攻）
# --------------------------------------------------------------------------- #
@register_race(7684)
class ZhengyiTianchengHandler(SkillHandler):
    """[灵初]天秤之冕·正义：[竞技模式]→[竞技专精]；生命与上限 +200%、免疫气势降低；
    超杀后令己阵神幻精灵 +400 格挡之力；有[竞技专精]则获 3 次[正义天平]。"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        unit.flags.add("免疫气势降低")
        if not unit.from_replay:
            unit.hp_max += unit.base_hp_max * 2.0
            unit.hp += unit.base_hp_max * 2.0
        # [竞技模式]：模拟环境按竞技玩法处理，直接授予[竞技专精]。
        unit.flags.add("竞技专精")
        unit.skill_budgets["tiancheng_tianping"] = 3

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=200.0, attack_type="physical")

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not is_super or not unit.alive or "竞技专精" not in unit.flags:
            return
        for ally in engine.sides[unit.team_id].alive_units():
            if normalize_attr(ally.attr) == "神幻":
                ally.block_point += 400.0


# --------------------------------------------------------------------------- #
# 167607 凛冬之心·阿里阿德涅（神速 / 神水 / 超魔攻）
# --------------------------------------------------------------------------- #
@register_race(167607)
class AliadengnieLingdongHandler(SkillHandler):
    """[灵初]凛冬之心·阿里阿德涅：攻击目标横排最后 1 位(200%/400%)；超杀后
    [死亡复生·50%](3 次)+目标[灵力迷惑]；入场给神攻[全伤提升·3000]；
    己阵回合末获[凛冬灵力](每大回合 6 次)，攻击/受击后消耗吸魂。"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        unit.flags.add("灵初被动")
        for ally in engine.sides[unit.team_id].alive_units():
            if ally.base_role() == "神攻" and ally.enhance_point >= 100.0:
                ally.enhance_point -= 100.0
                ally.add_status(
                    StatusInstance(
                        name="全伤提升",
                        value=3000.0,
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_pos",
                        remaining_turns=None,
                        timing_unit="own_pr",
                    )
                )
        unit.skill_budgets["lingdong_lili"] = 0

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        unit.skill_budgets["lingdong_gain_round_cnt"] = 0

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        return SkillSpec(mult_pct=400.0 if is_super else 200.0, attack_type="magical")

    def select_targets(self, engine: "BattleEngine", unit: Unit, is_super: bool,
                       spec: SkillSpec, enemy_side: "Side") -> List[Unit]:
        base = super().select_targets(engine, unit, is_super, spec, enemy_side)
        if not base:
            return []
        primary = base[0]
        last = _row_last(enemy_side, primary.y)
        return [last] if last is not None else [primary]

    def _consume_lingli(self, engine: "BattleEngine", unit: Unit) -> None:
        n = unit.skill_budgets.get("lingdong_lili", 0)
        if n <= 0:
            return
        unit.skill_budgets["lingdong_lili"] = 0
        per = 1 if unit.is_contract else 2
        engine.add_soul(1 - unit.team_id, -per * n, f"{unit.name}凛冬灵力吸魂")

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if not unit.alive:
            return
        # 超杀后：自身[死亡复生·50%](3 次) + 令受击者[灵力迷惑]。
        if is_super:
            if unit.skill_budgets.get("lingdong_revive", 0) < 3:
                unit.skill_budgets["lingdong_revive"] = unit.skill_budgets.get("lingdong_revive", 0) + 1
                _add_death_revive(unit, 0.50, "死亡复生·50%")
            tgt = _find_unit(engine, results[0].target_uid) if results else None
            if tgt is not None and not unit.is_contract:
                tgt.add_status(
                    StatusInstance(
                        name="灵力迷惑",
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_neg",
                        remaining_turns=1,
                        timing_unit="casts",
                        source_unit_id=unit.uid,
                        source_team_id=unit.team_id,
                    ),
                    resist_cost=264.0,
                )
        # 攻击后消耗所有[凛冬灵力]吸魂。
        self._consume_lingli(engine, unit)

    def on_being_hit(self, engine: "BattleEngine", unit: Unit, attacker: Unit,
                     hit_res: "HitResult", is_super: bool) -> None:
        self._consume_lingli(engine, unit)

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        if ended_team_id != unit.team_id or not unit.alive:
            return
        if unit.skill_budgets.get("lingdong_gain_round_cnt", 0) >= 6:
            return
        unit.skill_budgets["lingdong_gain_round_cnt"] = unit.skill_budgets.get("lingdong_gain_round_cnt", 0) + 1
        unit.skill_budgets["lingdong_lili"] = unit.skill_budgets.get("lingdong_lili", 0) + 1

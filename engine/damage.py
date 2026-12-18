from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

from .hero_skills import anti_crit_penalty, record_mult_taken
from .models import DamageKind, EffectTier, ReviveCharge, Unit, normalize_attr

# 伤害三分类矩阵 (R38 / R42 / R44 / R67)
MATRIX: Dict[DamageKind, Dict[str, bool]] = {
    DamageKind.ATTACK:  dict(amplify=True,  reduce=True,  flat=True,  bb=True,  att=True,  immunity=True,  dodge=True,  rate=True,  full_boost=True),
    DamageKind.FIXED:   dict(amplify=False, reduce=False, flat=True,  bb=False, att=False, immunity=False, dodge=False, rate=False, full_boost=False),
    DamageKind.DESTROY: dict(amplify=False, reduce=False, flat=False, bb=False, att=True,  immunity=False, dodge=True,  rate=True,  full_boost=True),
    DamageKind.DOT:     dict(amplify=True,  reduce=True,  flat=True,  bb=True,  att=False, immunity=True,  dodge=False, rate=True,  full_boost=True),
    DamageKind.REFLECT: dict(amplify=True,  reduce=True,  flat=True,  bb=True,  att=True,  immunity=True,  dodge=False, rate=True,  full_boost=True),
}


# atk < def 分支的攻方放大系数（灵初2.0 官方实测）
# 反解来源：回放26 的 7 组「3337 天刑罪裁·龙尊(atk 1,148,162) → 3400 魔霸天王(def 2,052,584)」
#   ① att_hps 残值 + 坚固防御 2,000,000 反推 raw：A = 2.4847 / 2.4890 / 2.4927 / 2.4960
#   ② ab_hps 绝对值 2,120,238（si=207346, 200%）反推 raw：A = 2.526368
#   均值 2.500061，极差 2.4847~2.5264 → 取 2.5
ATK_LOW_BRANCH_A = 2.5


def _roll(prob: float, rng: Optional[random.Random]) -> bool:
    if prob <= 0.0:
        return False
    if prob >= 1.0:
        return True
    return (rng.random() if rng else random.random()) < prob


@dataclass
class HitResult:
    attacker: str
    target: str
    mult_pct: float
    kind: DamageKind = DamageKind.ATTACK
    segments: int = 1
    raw: float = 0.0
    is_crit: bool = False
    is_block: bool = False
    dodged: bool = False
    immune: bool = False
    absorbed_bb: float = 0.0
    absorbed_att: float = 0.0
    to_hp: float = 0.0
    hp_left: float = 0.0
    died: bool = False          # 真正死亡（HP归0且未原地复活）
    revived: bool = False       # 是否触发[死亡复生]原地复活
    revive_heal: int = 0
    undying: bool = False       # 是否触发[不灭]保留1点生命（不是死亡复生/治疗）
    block_cost: float = 0.0
    log: List[str] = field(default_factory=list)
    target_uid: Optional[int] = None
    target_team: Optional[int] = None
    countered: bool = False


# [时朔复生] 复生当步的降气势豁免（`F:\奥奇传说\战斗回放.json` rec0 rl5/rl8 官方帧实锤）：
#   死前 0:3277（race 6874 时朔天神·诺亚）带气贯星河 = 130 气势；
#   rl1 1:3389（race 7356 异灵）当步 -100 把 130 扣成 30；
#   rl5 该异灵再次出手（si=207356），官方帧 0:3277 仍记 `avg=130` —— 这一笔降气势被豁免；
#   rl8 0:3277 自身出手 si=206874（超杀），`cn.avg=0` —— 气势正常消耗到 0。
# 因此不是「复生复位 130」，而是「复生当步免疫该次降气势、保留原值」，且 flag 当步即失效。
REVIVE_VIGOUR_GUARD_RACES: FrozenSet[int] = frozenset({6874, 6877})
REVIVE_VIGOUR_GUARD_FLAG = "revive_vigour_guard"
IMMUNE_VIGOUR_DOWN_FLAG = "immune_vigour_down"


def _on_revived(tgt: "Unit") -> None:
    """死亡复生结算后，给时朔系单位挂「本次受击步免疫降气势」的临时豁免。

    只记录豁免意图，不改动气势值；豁免 flag 由 runner 在本步结算结束前 discard，
    保证复生单位不会被永久保住气势（下一次出手照常按官方规则耗气）。
    """
    if tgt.race_id in REVIVE_VIGOUR_GUARD_RACES:
        tgt.flags.add(REVIVE_VIGOUR_GUARD_FLAG)
        tgt.flags.add(IMMUNE_VIGOUR_DOWN_FLAG)


def strike(
    att: Unit,
    tgt: Unit,
    mult_pct: float,
    *,
    kind: DamageKind = DamageKind.ATTACK,
    segments: int = 1,
    countered: bool = False,
    weak: bool = False,
    rng: Optional[random.Random] = None,
    force_crit: Optional[bool] = None,
    force_block: Optional[bool] = None,
    force_dodge: Optional[bool] = None,
    ignore_att_shield: bool = False,
    instant_kill_flat: float = 0.0,
    super_kill_flat: float = 0.0,
    defending_side: Optional[Any] = None,
    vigour_used: int = 100,
    is_super: bool = False,
    attack_type: Optional[str] = None,
    direct_destroy: bool = False,
) -> HitResult:
    """
    官方六步伤害结算管线（对齐 aoqi_damage.py + BWIKI + 战报实锤）：
      ① 原始伤害：atk * (mult_pct/100) * 增伤 * 暴击 * 克制 + 破击率增量 + 全伤提升(倍率数值*N, 含attack/destroy且不吃暴击/格挡) + 瞬杀
      ② 闪避判定：命中即归零跳过后续（含[战略闪避]与[闪避灵力]）
      ③ 格挡判定：与暴击完全独立（可同次攻击同时触发暴击与格挡），仅对受暴击/格挡部分减半
      ④ 格挡后结算护盾；噬神临时层按目标减伤后的伤害扣除，普通护盾保留既有顺序
      ⑤ attack 扣血前结算固伤降低与[坚固防御]；destroy 穿透普通盾且仅当拥有[强化受伤降低]时吃 dmg_red
      ⑥ 扣血与死亡/死亡复生检查
    """
    M = MATRIX.get(kind, MATRIX[DamageKind.ATTACK])
    # [无视保命] is an explicit one-cast pierce flag used by 神运菲娜娜:
    # it skips shields, [免伤]/[免疫], dodge and block for this attack.
    ignore_all_shields = "无视保命" in att.flags or att.has_status("秒杀")
    if ignore_all_shields:
        ignore_att_shield = True
    seg = max(1, segments)

    # [战意激增·{X}%]: 下1次攻击提升 {X}% 攻击伤害倍率
    if kind == DamageKind.ATTACK:
        bi = att.get_battle_intent_bonus()
        if bi > 0:
            mult_pct += bi
            att.statuses = [s for s in att.statuses if not (s.name == "战意激增" and s.timing_unit == "casts")]

    mult_ratio = mult_pct / 100.0
    res = HitResult(attacker=att.name, target=tgt.name, target_uid=tgt.uid, target_team=tgt.team_id,
                    mult_pct=mult_pct, kind=kind, segments=seg, countered=countered)

    # R55: 未入场隐藏契约兽不吃任何伤害（包括全阵绝毁）
    if tgt.is_contract and not tgt.summoned_entered:
        res.hp_left = tgt.hp
        res.log.append("未入场契约兽不受伤")
        return res

    # [反弹伤害归零] / [非直接伤害归零]：只拦截非攻击直伤，
    # 不改变普通攻击的 shields/免伤/闪避流程。
    if kind == DamageKind.REFLECT and "反弹伤害归零" in tgt.flags:
        res.hp_left = tgt.hp
        res.log.append("反弹伤害归零")
        return res
    # Some skill effects deal direct destruction (e.g. 罪裁灵力). They
    # still use the destruction pipeline, but are not indirect damage.
    if (kind in (DamageKind.FIXED, DamageKind.DESTROY)
            and not (kind == DamageKind.DESTROY and direct_destroy)
            and "非直接伤害归零" in tgt.flags):
        res.hp_left = tgt.hp
        res.log.append("非直接伤害归零")
        return res

    # 暴击判定（独立于格挡；R33/R34 无 100% 封顶，超出防暴 100% 必暴）
    if M["amplify"]:
        if force_crit is not None:
            is_crit = force_crit
        else:
            crit_prob = att.crit_rate + att.get_crit_charge() - att.get_crit_fatigue() - max(0.0, tgt.anti_crit_rate + tgt.get_anti_crit_boost() - anti_crit_penalty(tgt))
            is_crit = _roll(crit_prob, rng)
    else:
        is_crit = False
    res.is_crit = is_crit

    el_atk, _ = att.get_elemental_activation()
    _, el_red = tgt.get_elemental_activation()
    eff_crit_mult = att.crit_mult + att.get_crit_mult_bonus()

    # ① 基础区 / 自身区 / 暴击区 / 属性区 / 固伤区（灵初2.0逐区 floor 取整）
    if kind == DamageKind.ATTACK:
        atk_val, def_val = att.effective_atk_and_def(tgt, attack_type)
        # 攻击力 < 防御力：官方走另一支路，base = atk*ATK_LOW_BRANCH_A - def
        # （从回放26 的 7 组「3337 龙尊 vs 3400 魔霸天王」独立反解得 A 均值 2.500061，
        #   极差 2.4847~2.5264；等价写法 atk - 0.4*def 只在 def/atk 固定时成立，故用 2.5 形态）
        if atk_val < def_val:
            _base = atk_val * ATK_LOW_BRANCH_A - def_val
        else:
            _base = atk_val - def_val
        base_zone = max(1, math.floor(max(1.0, _base) * mult_ratio))

        vig_mult = (vigour_used / 100.0) if is_super else 1.0
        hero_a = 1.25 if att.hero_atk_boost else 1.0
        # Q31: 龙尊觉醒增伤已改为末尾独立乘区（见下方 soul_awake_final），此处不再计入基础区。
        awake_a = 1.0
        res_atk_bonus = 0.40 if ("元素共鸣" in att.flags and not weak) else 0.0
        boost = min(att.get_total_atk_boost() + el_atk + res_atk_bonus, 1.50)
        cut = min(att.get_total_atk_cut(), 0.60)
        self_mult = vig_mult * hero_a * awake_a * (1.0 + boost) * (1.0 - cut)
        d_pre_target = math.floor(base_zone * self_mult)

        if is_crit:
            d_pre_target = math.floor(d_pre_target * eff_crit_mult)
            res.log.append(f"暴击×{eff_crit_mult}")
        if countered:
            d_pre_target = math.floor(d_pre_target * 1.5)
            res.log.append("属性克制×1.5")
        elif weak and "no_reverse_counter_penalty" not in att.flags:
            d_pre_target = math.floor(d_pre_target * 0.5)
            res.log.append("属性弱效×0.5")
        base_d = float(d_pre_target)
    else:
        base_d = att.atk * mult_ratio
        if M["amplify"]:
            res_atk_bonus = 0.40 if ("元素共鸣" in att.flags and not weak) else 0.0
            boost = min(att.get_total_atk_boost() + el_atk + res_atk_bonus, 1.50)
            cut = min(att.get_total_atk_cut(), 0.60)
            base_d *= (1.0 + boost) * (1.0 - cut)
            if is_crit:
                base_d *= eff_crit_mult
                res.log.append(f"暴击×{eff_crit_mult}")
            if countered:
                base_d *= 1.5
                res.log.append("属性克制×1.5")
            elif weak and "no_reverse_counter_penalty" not in att.flags:
                base_d *= 0.5
                res.log.append("属性弱效×0.5")

    extra_no_cg = 0.0
    if M["rate"] and att.pierce_rate > 0:
        # 幕布/V2.0 破击增伤：破击之力(pierce_rate * 1100) * 攻击伤害倍率(mult_pct)
        extra_no_cg += att.pierce_rate * 1100.0 * mult_pct
    if M["full_boost"]:
        fb = att.get_total_full_boost()
        if fb > 0:
            # R40: 倍率数值 * N (如 100% 倍率 × 3000 = 300,000)
            extra_no_cg += mult_pct * fb
            res.log.append(f"全伤提升+{mult_pct * fb:,.0f}")
    if M["amplify"]:
        flat_b = att.get_total_flat_boost()
        if flat_b > 0:
            extra_no_cg += mult_pct * flat_b
        if instant_kill_flat > 0:
            extra_no_cg += instant_kill_flat
    # R1: 7 个 team0 超杀技的「独立固定区伤害」通道（不随 atk/mult 缩放，绕过格挡）。
    # 回放实锤（499 条 ab_hps 含 -500000 的记录全量统计）：
    #   (ab_hps 总段数, 其中含 500000 的段数) = (1,1)=445 / (2,1)=41 / (4,1)=29
    #   => 500000 恒为「每次施放一次」的定值，不是每段一次。
    # 因此绝不能累进 extra_no_cg（第 207 行 `res.raw = (base_d + extra_no_cg) * seg`
    # 会把它乘上 seg，SEG=4 时多打 1,500,000）。正确落点：在 ④⑤ 目标区计算时
    # 只对第 1 段（i == 0）加进 fixed_zone，见下方 seg 循环内的 super_kill_flat 分支。
    # 白名单由 runner 按本次实际施放 si 精确匹配后传入，非白名单恒 0。

    # Experimental SWF star effects. No RNG draws: distribution and sampling scope are unknown.
    if kind == DamageKind.ATTACK and att.star_shilu_boost:
        base_d = float(math.floor(base_d * (1.0 + att.star_shilu_boost)))
        res.log.append(f"实验弑戮: 攻防伤害×{1.0 + att.star_shilu_boost}")
    if (tgt.star_guard_mode == "pre_shield" or (tgt.star_guard_mode == "settled_before_shield" and kind != DamageKind.ATTACK)) and tgt.star_guard_rate:
        factor = 1.0 - tgt.star_guard_rate
        base_d *= factor
        extra_no_cg *= factor
        res.log.append(f"实验守护: 扣盾前主体及固伤×{factor}")
    res.raw = (base_d + extra_no_cg) * seg
    total_to_hp = 0.0
    # BWIKI 词条百科：终湮灵力跳过四种防护，且不消耗其效果。
    # 只作用于自身攻击，不扩展为DOT/反射等间接伤害无视防护。
    terminal_power = kind == DamageKind.ATTACK and (
        "终湮灵力" in att.flags
        or att.has_status("终湮灵力")
        or "无视保命" in att.flags
        or att.has_status("秒杀")
    )

    shishen_triggered = False
    shishen_settled_after_mitigation = False
    shishen_used = 0.0
    shishen_remaining = 0.0
    for i in range(seg):
        if tgt.hp <= 0:
            break

        # ② 闪避判定（含 [战略闪避] 与 [闪避灵力]）
        if M["dodge"] and not terminal_power:
            dodge_bonus = 0.0
            if tgt.has_status("战略闪避") and defending_side is not None and defending_side.dodge_spirit > 0:
                dodge_bonus = 5.0
                for idx_s, st in enumerate(tgt.statuses):
                    if st.name == "战略闪避":
                        tgt.statuses.pop(idx_s)
                        break
            dodged = force_dodge if force_dodge is not None else _roll(max(0.0, tgt.dodge_rate + dodge_bonus - att.hit_rate), rng)
            if dodged:
                if defending_side is not None and defending_side.dodge_spirit > 0:
                    defending_side.dodge_spirit = max(0.0, defending_side.dodge_spirit - mult_pct)
                res.dodged = True
                res.log.append(f"第{i+1}段闪避")
                break

        # 免疫 / 免伤（攻击类；BWIKI: [免伤] 受到的攻击伤害降为0）
        ignore_immunity = terminal_power or "攻击无视免疫" in att.flags
        if M["immunity"] and not ignore_immunity and tgt.immunity > 0:
            tgt.immunity -= 1
            res.immune = True
            res.log.append(f"免疫(剩{tgt.immunity})")
            tgt._notify_battle_engine("immune_triggered", tgt)
            continue
        if M["immunity"] and not ignore_immunity and defending_side is not None and defending_side.team_immunity > 0:
            defending_side.team_immunity -= 1
            res.immune = True
            res.log.append(f"圣魔护佑免疫(剩{defending_side.team_immunity})")
            tgt._notify_battle_engine("immune_triggered", tgt)
            continue
        if M["immunity"] and not ignore_immunity and tgt.has_status("免疫之力"):
            shenming_layers = sum(s.stacks for s in tgt.statuses if s.name == "神命启示")
            cost = max(100.0, mult_pct - shenming_layers * 100.0)
            if tgt.block_point >= cost:
                tgt.block_point -= cost
                res.immune = True
                res.log.append(f"免疫之力(-{cost:.0f}格挡之力,剩{tgt.block_point:.0f})")
                if mult_pct >= 600.0 and shenming_layers > 0:
                    for idx_sm, st_sm in enumerate(tgt.statuses):
                        if st_sm.name == "神命启示":
                            st_sm.stacks -= 1
                            if st_sm.stacks <= 0:
                                tgt.statuses.pop(idx_sm)
                            break
                continue
        if M["immunity"] and not ignore_immunity and tgt.no_damage > 0:
            tgt.no_damage -= 1
            res.immune = True
            res.log.append("免伤")
            # 免伤帧仍需登记格挡判定（官方战报：免伤命中仍可 isbl=True）。
            # 免伤分支在格挡段之前 continue，若不在此补判则 block 恒为 False。
            # 用 tgt.block_rate 原值（不减 pierce_rate，避免概率-倍数量纲错配）。
            if M["dodge"] and not att.has_status("无视格挡"):
                fb = force_block
                blocked = False
                if fb is not None:
                    blocked = fb
                elif tgt.block_point >= min(mult_pct, 300.0) and mult_pct > 0:
                    blocked = True
                    tgt.block_point -= min(mult_pct, 300.0)
                elif tgt.block_point <= 0 and tgt.block_rate > 0:
                    blocked = _roll(tgt.block_rate, rng)
                if blocked:
                    res.is_block = True
                    res.log.append("格挡(免伤帧)")
            continue

        # [噬神灵界]：受到攻击前获得100万点噬神护盾（每大回合限5次），受到攻击后剩余部分转为
        # 1点[吞噬灵力]。噬神护盾只在本次受击内有效、先于灵盾抵扣；官方战报 att_shps 不含它
        # （战斗回放15/18：薄伽丘首次受击 att_hps=0、att_shps=0）。
        shishen_left = 0.0
        if (not shishen_triggered and kind == DamageKind.ATTACK and tgt.has_status("噬神灵界")
                and tgt.skill_budgets.get("shishen_br_cnt", 0) < 5):
            shishen_triggered = True
            tgt.skill_budgets["shishen_br_cnt"] = tgt.skill_budgets.get("shishen_br_cnt", 0) + 1
            shishen_left = 1_000_000.0
            shishen_abs_before = res.absorbed_att
            tgt.shield_att += shishen_left
            shishen_remaining = shishen_left
            res.log.append("触发[噬神灵界]获得100万护盾")

        # ③ 格挡判定（与暴击完全独立，可同次触发）
        blocked = False
        if M["dodge"] and not terminal_power and not att.has_status("无视格挡"):
            # 消耗与倍率解耦：封顶 300/次（超杀 400 倍率线性扣 400 会吃掉 948 池的 42%，
            # 官方同一单位逐击可挡远超 4 次，故超杀不再线性放大消耗）。
            cost = min(mult_pct, 300.0)
            if force_block is not None:
                blocked = force_block
                if blocked and tgt.block_point >= cost:
                    tgt.block_point -= cost
                    res.block_cost += cost
            elif tgt.block_point >= cost and cost > 0:
                blocked = True
                tgt.block_point -= cost
                res.block_cost += cost
            elif tgt.block_point <= 0 and tgt.block_rate > 0:
                # 池空后才退回概率格挡；池尚存时不走概率，避免「多格挡(extra)」。
                block_prob = max(0.0, tgt.block_rate - att.pierce_rate)
                blocked = _roll(block_prob, rng)

            if blocked:
                res.is_block = True
                res.log.append("格挡×0.5")

        # ④ & ⑤ 目标区 + 护盾 + 固伤区
        # Q31: 龙尊觉醒增伤作为「最终总伤害」独立乘区（含破击固伤 extra_no_cg），
        # 在扣盾/扣血前施加，仅当 att.soul_awake_boost>0（目前仅解神龙尊觉醒设置）。
        if kind == DamageKind.ATTACK and att.soul_awake_boost > 0:
            _awake_final = 1.0 + att.soul_awake_boost
            base_d *= _awake_final
            extra_no_cg *= _awake_final
            res.log.append(f"龙尊觉醒增伤×{_awake_final}")
        settled_before_shield = kind == DamageKind.ATTACK and tgt.star_guard_mode == "settled_before_shield"
        if settled_before_shield:
            # Experimental ordering: target multipliers and fixed zone before all shields.
            trial_mode = "trial_damage_pool" in tgt.flags
            block_m = 0.5 if blocked else 1.0
            trial_hero_red = 0.20 if trial_mode and "trial_hero_aura_applied" in tgt.flags and tgt.hero_dmg_red else 0.0
            hero_d = 1.0 if trial_mode else (0.80 if tgt.hero_dmg_red else 1.0)
            res_def_bonus = 0.30 if ("元素共鸣" in tgt.flags and not countered) else 0.0
            non_wuji_bonus = 0.30 if ("non_wuji_dmg_red_60" in tgt.flags and att.attr not in ("27", "神无极")) else 0.0
            red = min(tgt.get_total_dmg_red() + tgt.trial_damage_red + trial_hero_red + el_red + res_def_bonus + non_wuji_bonus, 0.60)
            amp = min(tgt.get_total_dmg_amp(), 1.50)
            badge_body = 1.0
            badge_total = 1.0
            for owner, factor in ((att, 1.0+att.badge_attack_rate), (tgt, 1.0-tgt.badge_defense_rate)):
                if owner.badge_experiment_mode == "body":
                    badge_body *= factor
                elif owner.badge_experiment_mode == "total":
                    badge_total *= factor
            body = math.floor(base_d * block_m * hero_d * (1.0-red) * (1.0+amp) * badge_body)
            fixed_zone = extra_no_cg * (1.0 - red) if trial_mode else extra_no_cg
            fixed = fixed_zone - mult_pct * tgt.get_total_flat_reduce() - tgt.get_solid_defense()
            # R1: 每次施放只加一次，故限第 1 段
            if super_kill_flat > 0 and i == 0:
                fixed += super_kill_flat
                res.log.append(f"超杀固伤+{super_kill_flat:,.0f}")
            d = max(0.0, body + round(fixed)) * badge_total * (1.0-tgt.star_guard_rate)
            if badge_body != 1.0 or badge_total != 1.0:
                res.log.append(f"实验元魂: 攻防区×{badge_body},含破击总区×{badge_total}")
            for field, absorbed, enabled in (("shield_bb", "absorbed_bb", M["bb"] and not ignore_all_shields),
                                             ("shield_att", "absorbed_att", M["att"] and not ignore_att_shield)):
                if enabled and d > 0:
                    got = min(getattr(tgt,field),d)
                    setattr(tgt,field,getattr(tgt,field)-got)
                    setattr(res,absorbed,getattr(res,absorbed)+got)
                    d -= got
            if tgt.shield_att <= 0 and tgt.focus and "focus_ends_on_shield_zero" in tgt.flags:
                tgt.focus = None
            res.log.append("实验: 格挡/英雄减伤/固伤/守护后扣盾")
        elif kind == DamageKind.ATTACK:
            d_body = base_d
            if not shishen_left:
                if M["bb"] and not ignore_all_shields and d_body > 0 and tgt.shield_bb > 0:
                    got_bb = min(tgt.shield_bb, d_body)
                    tgt.shield_bb -= got_bb
                    d_body -= got_bb
                    res.absorbed_bb += got_bb
                if M["att"] and not ignore_att_shield and d_body > 0 and tgt.shield_att > 0:
                    got_att = min(tgt.shield_att, d_body)
                    tgt.shield_att -= got_att
                    d_body -= got_att
                    res.absorbed_att += got_att
                    if tgt.shield_att <= 0 and tgt.focus and "focus_ends_on_shield_zero" in tgt.flags:
                        tgt.focus = None

            trial_mode = "trial_damage_pool" in tgt.flags
            trial_hero_red = 0.20 if trial_mode and "trial_hero_aura_applied" in tgt.flags and tgt.hero_dmg_red else 0.0
            hero_d = 1.0 if trial_mode else (0.80 if tgt.hero_dmg_red else 1.0)
            res_def_bonus = 0.30 if ("元素共鸣" in tgt.flags and not countered) else 0.0
            non_wuji_bonus = 0.30 if ("non_wuji_dmg_red_60" in tgt.flags and att.attr not in ("27", "神无极")) else 0.0
            red = min(tgt.get_total_dmg_red() + tgt.trial_damage_red + trial_hero_red + el_red + res_def_bonus + non_wuji_bonus, 0.60)
            amp = min(tgt.get_total_dmg_amp(), 1.50)
            if d_body > 0:
                block_m = 0.5 if blocked else 1.0
                tgt_mult = block_m * hero_d * (1.0 - red) * (1.0 + amp)
                d_body = float(math.floor(d_body * tgt_mult))

            fixed_zone = extra_no_cg
            if M["flat"]:
                fr = tgt.get_total_flat_reduce()
                if fr > 0:
                    fixed_zone -= mult_pct * fr
                solid_def = tgt.get_solid_defense()
                if solid_def > 0:
                    fixed_zone -= solid_def
            # R1: 7 个 team0 超杀技的独立固定区伤害 —— 每次施放只加一次，故限第 1 段。
            # 回放实锤：ab_hps 含 500000 的段数恒为 1（无论总段数 1/2/4）。
            if super_kill_flat > 0 and i == 0:
                fixed_zone += super_kill_flat
                res.log.append(f"超杀固伤+{super_kill_flat:,.0f}")
            if "trial_damage_pool" in tgt.flags:
                fixed_zone *= 1.0 - red
            d = max(0.0, d_body + float(round(fixed_zone)))
            if shishen_left > 0:
                # Settle this one-hit layer after target modifiers. The report's
                # att_shps excludes its absorption, and any excess reaches regular shields.
                if M["bb"] and not ignore_all_shields and d > 0 and tgt.shield_bb > 0:
                    got_bb = min(tgt.shield_bb, d)
                    tgt.shield_bb -= got_bb
                    d -= got_bb
                    res.absorbed_bb += got_bb
                shishen_used = min(shishen_remaining, d) if not ignore_att_shield else 0.0
                shishen_remaining -= shishen_used
                tgt.shield_att = max(0.0, tgt.shield_att - shishen_used)
                d -= shishen_used
                regular_att_shield = max(0.0, tgt.shield_att - shishen_remaining)
                if M["att"] and not ignore_att_shield and d > 0 and regular_att_shield > 0:
                    got_att = min(regular_att_shield, d)
                    tgt.shield_att -= got_att
                    d -= got_att
                    res.absorbed_att += got_att
                shishen_settled_after_mitigation = True
            else:
                if fixed_zone > 0 and d_body == 0:
                    # If the body is fully shielded, fixed damage continues through the remaining shields.
                    if M["bb"] and not ignore_all_shields and tgt.shield_bb > 0:
                        got_bb = min(tgt.shield_bb, fixed_zone)
                        tgt.shield_bb -= got_bb
                        fixed_zone -= got_bb
                        res.absorbed_bb += got_bb
                    if M["att"] and not ignore_att_shield and fixed_zone > 0 and tgt.shield_att > 0:
                        got_att = min(tgt.shield_att, fixed_zone)
                        tgt.shield_att -= got_att
                        fixed_zone -= got_att
                        res.absorbed_att += got_att
                        if tgt.shield_att <= 0 and tgt.focus and "focus_ends_on_shield_zero" in tgt.flags:
                            tgt.focus = None
                d = max(0.0, d_body + float(round(fixed_zone)))
        else:
            seg_body = base_d * (0.5 if blocked else 1.0)
            d = seg_body + extra_no_cg

            if M["bb"] and not ignore_all_shields and d > 0 and tgt.shield_bb > 0:
                got_bb = min(tgt.shield_bb, d)
                tgt.shield_bb -= got_bb
                d -= got_bb
                res.absorbed_bb += got_bb
            if M["att"] and not ignore_att_shield and d > 0 and tgt.shield_att > 0:
                got_att = min(tgt.shield_att, d)
                tgt.shield_att -= got_att
                d -= got_att
                res.absorbed_att += got_att
                if tgt.shield_att <= 0 and tgt.focus and "focus_ends_on_shield_zero" in tgt.flags:
                    tgt.focus = None

            if d > 0:
                if M["reduce"]:
                    red = min(tgt.get_total_dmg_red() + el_red, 0.60)
                    amp = min(tgt.get_total_dmg_amp(), 1.50)
                    d *= (1.0 - red) * (1.0 + amp)
                elif kind == DamageKind.DESTROY and tgt.enhanced_dmg_red:
                    red = min(tgt.get_total_dmg_red() + el_red, 0.60)
                    d *= (1.0 - red)

                if M["flat"]:
                    fr = tgt.get_total_flat_reduce()
                    if fr > 0:
                        d = max(0.0, d - mult_pct * fr)
                    solid_def = tgt.get_solid_defense()
                    if solid_def > 0:
                        d = max(0.0, d - solid_def)

        if shishen_left > 0:
            used = shishen_left - shishen_remaining if shishen_settled_after_mitigation else min(
                shishen_left, res.absorbed_att - shishen_abs_before
            )
            if not shishen_settled_after_mitigation:
                res.absorbed_att -= used
            remain = shishen_remaining if shishen_settled_after_mitigation else shishen_left - used
            tgt.shield_att = max(0.0, tgt.shield_att - remain)
            if tgt.shield_att <= 0 and tgt.focus and "focus_ends_on_shield_zero" in tgt.flags:
                tgt.focus = None
            res.log.append(f"噬神护盾抵扣{used:,.0f}，剩余{remain:,.0f}转化")

        if tgt.star_guard_mode == "hp_only" and tgt.star_guard_rate:
            d *= 1.0 - tgt.star_guard_rate
            res.log.append(f"实验守护: 扣盾后扣血伤害×{1.0 - tgt.star_guard_rate}")

        # ⑥ 扣血与死亡复生
        d_int = max(0.0, float(round(d)))
        if tgt.pr_damage_cap > 0 and d_int > 0:
            rem_cap = max(0.0, tgt.pr_damage_cap - tgt.pr_damage_taken)
            d_int = min(d_int, rem_cap)
            tgt.pr_damage_taken += d_int
        # [虚构灵力]：受到致命伤害前，获得200万点灵盾值抵消本次伤害
        if d_int >= tgt.hp and tgt.has_status("虚构灵力") and tgt.skill_budgets.get("xugou_br_cnt", 0) < 5:
            tgt.skill_budgets["xugou_br_cnt"] = tgt.skill_budgets.get("xugou_br_cnt", 0) + 1
            got_xg = min(2_000_000.0, d_int)
            d_int -= got_xg
            tgt.shield_att += (2_000_000.0 - got_xg)
            res.absorbed_att += got_xg
            res.log.append("触发[虚构灵力]获得200万灵盾")
        total_to_hp += d_int
        if d_int > 0:
            tgt.hp = max(0.0, tgt.hp - d_int)
            # [不灭]是独立的保命屏障：只响应致命的攻击伤害，直接保留1点生命。
            # 不走 apply_heal / death_revives，因此不吃无法复活、无法回血、疗愈衰减，
            # 也不会触发死亡复生的相关联动；无视保命类攻击（含终湮灵力）可以穿透。
            if (
                tgt.hp <= 0
                and kind == DamageKind.ATTACK
                and tgt.undying_charges > 0
                and not terminal_power
            ):
                tgt.undying_charges -= 1
                tgt.hp = 1.0
                res.undying = True
                res.log.append("触发[不灭]保留1点生命")
            if tgt.hp <= 0:
                revived_ok = False
                while tgt.hp <= 0 and tgt.death_revives:
                    charge: ReviveCharge = tgt.death_revives.pop(0)
                    src_hp = charge.source_base_hp if charge.source_base_hp > 0 else tgt.base_hp_max
                    healed = tgt.apply_heal(
                        src_hp * charge.pct,
                        is_revive=True,
                        revive_tier=charge.tier,
                        cleanses_no_heal=charge.cleanses_no_heal,
                        revive_source=charge.name,
                    )
                    if healed > 0:
                        _on_revived(tgt)
                        tgt.flags.add(f"revived:{charge.name}")
                        res.revived = True
                        res.revive_heal += healed
                        res.log.append(f"触发[{charge.name}]恢复{healed}")
                        revived_ok = True
                        break
                    res.log.append(f"[{charge.name}]被疗愈衰减压制失效")
                if not revived_ok and defending_side is not None:
                    shared = getattr(defending_side, "shared_revive_charge", None)
                    allowed_attrs = getattr(defending_side, "shared_revive_attrs", set())
                    if shared is not None and (
                        not allowed_attrs or normalize_attr(tgt.attr) in allowed_attrs
                    ):
                        src_hp = shared.source_base_hp if shared.source_base_hp > 0 else tgt.base_hp_max
                        healed = tgt.apply_heal(
                            src_hp * shared.pct,
                            is_revive=True,
                            revive_tier=shared.tier,
                            cleanses_no_heal=shared.cleanses_no_heal,
                            revive_source=shared.name,
                        )
                        if healed > 0:
                            defending_side.shared_revive_charge = None
                            _on_revived(tgt)
                            tgt.flags.add(f"revived:{shared.name}")
                            res.revived = True
                            res.revive_heal += healed
                            res.log.append(f"触发共享[{shared.name}]恢复{healed}")
                            revived_ok = True
                if revived_ok:
                    continue
                res.died = True
                tgt.on_true_death()
                break

    # R31: [星辉予愿] 分开计算剩余受击次数，4次受击内真死亡令攻击者获[回气储备]
    if not res.dodged:
        had_xinghui = any(
            s.name == "星辉予愿" and s.timing_unit == "hits" and (s.remaining_turns or 0) > 0
            for s in tgt.statuses
        )
        if had_xinghui:
            kept_statuses = []
            for s in tgt.statuses:
                if s.name == "星辉予愿" and s.timing_unit == "hits":
                    s.remaining_turns = (s.remaining_turns or 0) - 1
                    if s.remaining_turns > 0:
                        kept_statuses.append(s)
                    else:
                        # 4 次受击用尽：恢复被扣掉的防暴率（加法减多少就还多少）
                        delta = s.meta.get("anti_crit_delta", 0.0)
                        restored = tgt.anti_crit_rate + delta
                        if tgt.base_anti_crit_rate is not None:
                            restored = min(restored, tgt.base_anti_crit_rate)
                        tgt.anti_crit_rate = restored
                else:
                    kept_statuses.append(s)
            tgt.statuses = kept_statuses
            if res.died:
                att.vigour_reserve += 100
                res.log.append(f"{att.name}触发[星辉予愿]获得回气储备100%")

    res.to_hp = total_to_hp
    res.hp_left = tgt.hp
    record_mult_taken(tgt, kind, mult_pct, res.dodged)
    return res


def apply_splash_damage(
    att: Unit,
    tgt: Unit,
    attack_damage: float,
    mult_pct: float,
    splash_pct: float,
    *,
    rng: Optional[random.Random] = None,
) -> HitResult:
    """BWIKI [溅射伤害·{X}%]: max(attack_damage * splash_pct, mult_pct * splash_pct * 10000) 毁灭伤"""
    res = HitResult(attacker=att.name, target=tgt.name, target_uid=tgt.uid, target_team=tgt.team_id, mult_pct=mult_pct, kind=DamageKind.DESTROY, segments=1)
    if tgt.is_contract and not tgt.summoned_entered:
        res.hp_left = tgt.hp
        return res
    if "非直接伤害归零" in tgt.flags:
        res.hp_left = tgt.hp
        return res

    raw = max(attack_damage * splash_pct, mult_pct * splash_pct * 10_000.0)
    record_mult_taken(tgt, DamageKind.DESTROY, mult_pct * splash_pct, False)
    res.raw = raw
    d = raw
    if tgt.star_guard_mode in ("pre_shield", "settled_before_shield"):
        d *= 1.0 - tgt.star_guard_rate
    if d > 0 and tgt.shield_att > 0:
        got_att = min(tgt.shield_att, d)
        tgt.shield_att -= got_att
        d -= got_att
        res.absorbed_att += got_att
        if tgt.shield_att <= 0 and tgt.focus and "focus_ends_on_shield_zero" in tgt.flags:
            tgt.focus = None
    if d > 0 and tgt.enhanced_dmg_red:
        _, el_red = tgt.get_elemental_activation()
        red = min(tgt.get_total_dmg_red() + el_red, 0.60)
        d *= (1.0 - red)
    if tgt.star_guard_mode == "hp_only":
        d *= 1.0 - tgt.star_guard_rate
    d_int = max(0.0, float(round(d)))
    if tgt.pr_damage_cap > 0 and d_int > 0:
        rem_cap = max(0.0, tgt.pr_damage_cap - tgt.pr_damage_taken)
        d_int = min(d_int, rem_cap)
        tgt.pr_damage_taken += d_int
    res.to_hp = d_int
    if d_int > 0:
        tgt.hp = max(0.0, tgt.hp - d_int)
        if tgt.hp <= 0:
            revived_ok = False
            while tgt.hp <= 0 and tgt.death_revives:
                charge: ReviveCharge = tgt.death_revives.pop(0)
                src_hp = charge.source_base_hp if charge.source_base_hp > 0 else tgt.base_hp_max
                healed = tgt.apply_heal(
                    src_hp * charge.pct,
                    is_revive=True,
                    revive_tier=charge.tier,
                    cleanses_no_heal=charge.cleanses_no_heal,
                    revive_source=charge.name,
                )
                if healed > 0:
                    _on_revived(tgt)
                    tgt.flags.add(f"revived:{charge.name}")
                    res.revived = True
                    res.revive_heal += healed
                    revived_ok = True
                    break
            if not revived_ok:
                res.died = True
                tgt.on_true_death()
    res.hp_left = tgt.hp
    return res

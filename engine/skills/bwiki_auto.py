from __future__ import annotations

import copy
import json
import os
import re
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

from ..models import DamageKind, EffectTier, ReviveCharge, StatusInstance, Unit
from .registry import SkillHandler, SkillSpec

if TYPE_CHECKING:
    from ..damage import HitResult
    from ..runner import BattleEngine

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_BWIKI_PATH = os.path.join(_ROOT, "data", "bwiki_pets_skills.json")
_CLIENT_OVERRIDES_PATH = os.path.join(_ROOT, "data", "client_skill_overrides.json")

_CONTRACTS_PATH = os.path.join(_ROOT, "data", "bwiki_summon_contracts.json")

_BWIKI_CACHE: Optional[Dict[str, Dict[str, Any]]] = None
_CONTRACTS_CACHE: Optional[Dict[str, set]] = None


def _strip_prefix(name: str) -> str:
    return re.sub(r"^\[[^\]]+\]", "", name or "").strip()


def own_contract_units(engine: "BattleEngine", summoner: Unit) -> List[Unit]:
    """己阵中属于该召唤者的契约精灵（按 bwiki_summon_contracts 的可召唤列表）。
    召唤者不在数据中时退回为己阵全部契约精灵。"""
    global _CONTRACTS_CACHE
    if _CONTRACTS_CACHE is None:
        _CONTRACTS_CACHE = {}
        if os.path.exists(_CONTRACTS_PATH):
            with open(_CONTRACTS_PATH, "r", encoding="utf-8") as f:
                for k, v in json.load(f).get("summoners", {}).items():
                    _CONTRACTS_CACHE[k] = {c["name"] for c in v.get("contracts", [])}
    team = [c for c in engine.sides[summoner.team_id].units if c.is_contract and c.uid != summoner.uid]
    allowed = _CONTRACTS_CACHE.get(_strip_prefix(summoner.name))
    if allowed is None:
        return team
    return [c for c in team if _strip_prefix(c.name) in allowed]
_AUTO_HANDLER_CACHE: Dict[str, "BwikiAutoHandler"] = {}

# 严禁无条件白嫖的条件句关键字（龙尊权能由 _extract_authority_clauses 单独处理）
_CONDITIONAL_GUARD_RE = re.compile(
    r"若己阵使用了|若携带|获得\[幻梦成真\]后|若己阵没有可用|若自身没有|吞噬效果|若自身有\[龙尊权能\]|若自身拥有\[龙尊权能\]"
)


def _load_bwiki() -> Dict[str, Dict[str, Any]]:
    global _BWIKI_CACHE
    if _BWIKI_CACHE is None:
        if os.path.exists(_BWIKI_PATH):
            with open(_BWIKI_PATH, "r", encoding="utf-8") as f:
                _BWIKI_CACHE = json.load(f).get("pets", {})
        else:
            _BWIKI_CACHE = {}
        if os.path.exists(_CLIENT_OVERRIDES_PATH):
            with open(_CLIENT_OVERRIDES_PATH, "r", encoding="utf-8") as f:
                overrides = json.load(f).get("pets", {})
            for cname, ov in overrides.items():
                ov_skills = ov.get("skills", {})
                if not ov_skills:
                    continue
                if cname in _BWIKI_CACHE:
                    sk = _BWIKI_CACHE[cname].setdefault("skills", {})
                    for k, v in ov_skills.items():
                        if v:
                            sk[k] = v
                else:
                    _BWIKI_CACHE[cname] = {
                        "info": {"角色名": cname},
                        "skills": dict(ov_skills),
                    }
    return _BWIKI_CACHE


def _parse_skill_spec(desc: str, default_mult: float) -> SkillSpec:
    if not desc:
        return SkillSpec(mult_pct=default_mult)
    total_share = "合计造成" in desc
    m_mult = re.search(r"(?:合计)?造成(\d+)%攻击伤害", desc)
    mult = float(m_mult.group(1)) if m_mult else default_mult

    target_mode = "front"
    target_count = 1
    if "攻击1横排" in desc or "一横排" in desc:
        target_mode = "row"
    elif "攻击1纵列" in desc or "一纵列" in desc:
        target_mode = "col"
    elif "攻击所有精灵" in desc or "攻击敌阵所有" in desc or "攻击全部" in desc:
        target_mode = "all"
    else:
        m_cnt = re.search(r"攻击(\d+)位", desc)
        if m_cnt:
            cnt = int(m_cnt.group(1))
            if cnt > 1:
                target_mode = "multi"
                target_count = cnt
        elif "极限战斗力最高" in desc:
            target_mode = "max_fp"

    ik_flat = 3_999_999.0 if "[瞬杀]" in desc else 0.0
    if re.search(r"(\d+)%概率获得\[瞬杀\]", desc):
        ik_flat = 0.0
    split_mult = re.search(r"对首位攻击目标造成(\d+)%攻击伤害[，,]对其他攻击目标造成(\d+)%攻击伤害", desc)
    return SkillSpec(
        mult_pct=float(split_mult[1]) if split_mult else mult,
        secondary_mult_pct=float(split_mult[2]) if split_mult else None,
        total_share=total_share,
        target_mode=target_mode,
        target_count=target_count,
        prefer_stealth="优先攻击带有隐身状态的精灵" in desc,
        instant_kill_flat=ik_flat,
    )


def _strip_conditional_clauses(text: str) -> str:
    """过滤掉依赖特定队友/契约/梦之队/龙尊权能条件的分句，防止无条件白嫖"""
    kept: List[str] = []
    for line in text.splitlines():
        for seg in re.split(r"[；;。]", line):
            s = seg.strip()
            if not s or _CONDITIONAL_GUARD_RE.search(s):
                continue
            kept.append(s)
    return "；".join(kept)


def _self_effect_values(text: str, pattern: str) -> List[float]:
    """只取“作用于自身”的面板效果数值。
    BWIKI 文本会把“获得自身X灵盾值，并令身后最前1位神攻精灵获得[全伤提升·4000]”写在同一分句里，
    按分句整体取数会把别人的加成记到自己身上（战斗回放20 的夕因此多 200%×4000=800,000 固伤）。
    判断方式：从效果词往前找最近的“令”，若其后到效果词之间没有“自身”，则这条是给别人的。"""
    out: List[float] = []
    for m in re.finditer(pattern, text):
        start = max(text.rfind(ch, 0, m.start()) for ch in "；;。\n")
        prefix = text[start + 1:m.start()]
        i = prefix.rfind("令")
        if i >= 0 and "自身" not in prefix[i:]:
            continue
        out.append(float(m.group(1)))
    return out


def _extract_authority_clauses(text: str) -> str:
    """提取依赖[龙尊权能]触发的条件分句"""
    kept: List[str] = []
    for line in text.splitlines():
        for seg in re.split(r"[；;。]", line):
            s = seg.strip()
            if s and ("若自身有[龙尊权能]" in s or "若自身拥有[龙尊权能]" in s):
                kept.append(s)
    return "；".join(kept)


class BwikiAutoHandler(SkillHandler):
    """基于 BWIKI《精灵图鉴》文本自动解析的通用灵初精灵 Handler"""

    def __init__(self, cname: str, entry: Dict[str, Any]) -> None:
        self.cname = cname
        skills = entry.get("skills", {})
        self.normal_desc = skills.get("普通技描述", "")
        self.super_desc = skills.get("超杀技描述", "")
        self.passive_raw = "\n".join(
            skills.get(k, "") for k in ("神运技描述", "被动技描述", "觉醒技描述") if skills.get(k)
        )
        self.passive_safe = _strip_conditional_clauses(self.passive_raw)
        self.super_safe = _strip_conditional_clauses(self.super_desc)
        self.passive_auth = _extract_authority_clauses(self.passive_raw)
        self.super_auth = _extract_authority_clauses(self.super_desc)

        self.normal_spec = _parse_skill_spec(self.normal_desc, 200.0)
        self.super_spec = _parse_skill_spec(self.super_desc, 400.0)
        m_immunity_mult = re.search(
            r"若自身有\[免疫\][^；;。]*?强化至造成(\d+)%攻击伤害",
            self.super_safe,
        )
        self.super_immunity_mult = float(m_immunity_mult.group(1)) if m_immunity_mult else 0.0
        m_ik = re.search(r"(\d+)%概率获得\[瞬杀\]", self.super_desc)
        self.super_instant_kill_chance = min(100, int(m_ik.group(1))) / 100.0 if m_ik else 0.0
        m_focus = re.search(
            r"获得\[集中·全体\]（持续(\d+)个敌阵完整回合，可触发(\d+)次）",
            self.super_desc,
        )
        self.super_focus_enemy_turns = int(m_focus.group(1)) if m_focus else 0
        self.super_focus_uses = int(m_focus.group(2)) if m_focus else 0
        m_crisis = re.search(r"拥有(\d+)次\[危机信号\]", self.passive_safe)
        self.crisis_signal_uses = int(m_crisis.group(1)) if m_crisis else 0

        types = {"超物攻": "physical", "超魔攻": "magical", "物攻": "physical", "魔攻": "magical"}
        self.normal_spec.attack_type = types.get(skills.get("普通技属性类型", "").strip())
        self.super_spec.attack_type = types.get(skills.get("超杀技属性类型", "").strip())

        # 预解析无条件入场被动
        self.is_lingchu = "[灵初被动]" in self.passive_raw or "灵初" in self.passive_raw
        self.dmg_red = sum(x / 100.0 for x in _self_effect_values(self.passive_safe, r"\[受伤降低·(\d+)%\]"))
        self.atk_boost = sum(x / 100.0 for x in _self_effect_values(self.passive_safe, r"\[伤害提升·(\d+)%\]"))
        self.flat_boost = sum(_self_effect_values(self.passive_safe, r"\[固伤提升·(\d+)\]"))
        self.flat_reduce = sum(_self_effect_values(self.passive_safe, r"\[固伤降低·(\d+)\]"))
        self.full_boost = sum(_self_effect_values(self.passive_safe, r"\[全伤提升·(\d+)\]"))
        self.solid_def = sum(_self_effect_values(self.passive_safe, r"\[坚固防御·(\d+)\]"))

        self.enter_block_point = sum(float(x) for x in re.findall(r"(\d+)点\[格挡之力\]", self.passive_safe))
        self.enter_immunity = 1 if (
            "拥有[免疫]" in self.passive_safe
            or "获得[免疫]" in self.passive_safe
            or re.search(
                r"拥有免疫气势降低效果[^；;。]*\[免疫\]（持续\d+次受击",
                self.passive_safe,
            )
        ) else 0
        self.enter_no_damage = 1 if ("拥有[免伤]" in self.passive_safe or "获得[免伤]" in self.passive_safe) else 0
        self.enter_elemental_act = "[元素活化]" in self.passive_safe
        self.enter_crit_mult = sum(x / 100.0 for x in _self_effect_values(self.passive_safe, r"\[暴伤提升·(\d+)%\]"))
        m_sup = re.search(r"\[生命补给·(\d+)%\]", self.passive_safe)
        self.enter_hp_supply_pct = float(m_sup.group(1)) / 100.0 if m_sup else 0.0
        m_supply_rounds = re.search(r"前(\d+)个大回合开始时", self.passive_safe)
        self.enter_hp_supply_last_round = int(m_supply_rounds.group(1)) if m_supply_rounds else None

        m_hp = re.search(r"生命值?(?:与|和)生命上限提升(\d+)%", self.passive_safe)
        self.enter_hp_pct = float(m_hp.group(1)) / 100.0 if m_hp else 0.0

        m_sh = re.search(r"进入战斗时[^；。]*?(\d+)%[^；。]*?灵盾", self.passive_safe)
        self.enter_shield_pct = float(m_sh.group(1)) / 100.0 if m_sh else 0.0

        self.enter_revives: List[Tuple[int, float]] = []
        for cnt_s, pct_s in re.findall(r"拥有(\d+)次\[死亡复生·(\d+)%\]", self.passive_safe):
            self.enter_revives.append((int(cnt_s), float(pct_s) / 100.0))

        m_vd = re.search(r"攻击后[^；。]*?令目标降低气势(\d+)点", self.passive_safe)
        self.after_attack_vigour_drop = int(m_vd.group(1)) if m_vd else 0
        m_vdr = re.search(r"降低气势\d+点[^；。]*?消耗(\d+)点\[抵抗之力\]", self.passive_safe)
        self.after_attack_vigour_drop_resist = float(m_vdr.group(1)) if m_vdr else 0.0
        m_vdl = re.search(r"降低气势\d+点[^；。]*?每个大回合仅触发(\d+)次", self.passive_safe)
        self.after_attack_vigour_drop_per_round = int(m_vdl.group(1)) if m_vdl else 0

        # 预解析超杀前/后常用效果
        m_cc = re.search(r"\[暴击蓄力·(\d+)%\]", self.super_safe)
        self.super_crit_charge = float(m_cc.group(1)) / 100.0 if m_cc else 0.0

        m_bi = re.search(r"\[战意激增·(\d+)%\]", self.super_safe)
        self.super_battle_intent = float(m_bi.group(1)) if m_bi else 0.0

        m_cm = re.search(r"\[暴伤提升·(\d+)%\]", self.super_safe)
        self.super_crit_mult = float(m_cm.group(1)) / 100.0 if m_cm else 0.0

        m_cr = re.search(r"出手前[^；。]*?暴击率[^；。]*?提升(\d+)%", self.super_safe)
        self.super_crit_up = float(m_cr.group(1)) / 100.0 if m_cr else 0.0

        m_lim = re.search(r"可触发(\d+)次", self.super_safe)
        self.super_limit = int(m_lim.group(1)) if m_lim else 3

        m_heal = re.search(r"恢复自身(\d+)%基础生命", self.super_safe)
        self.super_heal_pct = float(m_heal.group(1)) / 100.0 if m_heal else 0.0
        # 出手后获得[生命补给·X%]：等价于按基础生命回复 X%（如阿瑞斯 25%）。
        if self.super_heal_pct == 0.0:
            m_sup = re.search(r"出手后[^；。]*?\[生命补给·(\d+)%\]", self.super_safe)
            if m_sup:
                self.super_heal_pct = float(m_sup.group(1)) / 100.0

        m_ssh = re.search(r"出手后[^；。]*?获得(?:自身)?(\d+)%[^；。]*?灵盾", self.super_safe)
        self.super_shield_pct = float(m_ssh.group(1)) / 100.0 if m_ssh else 0.0
        # 出手后令「己阵生命上限最高的1位…精灵」获得自身X%基础生命值上限的灵盾值（如阿瑞斯 100%）。
        if self.super_shield_pct == 0.0:
            m_ssh2 = re.search(r"获得自身(\d+)%基础生命值?上限的灵盾值", self.super_safe)
            if m_ssh2:
                self.super_shield_pct = float(m_ssh2.group(1)) / 100.0

        m_srev = re.search(r"出手后[^；。]*?获得1次\[死亡复生·(\d+)%\]", self.super_safe)
        self.super_revive_pct = float(m_srev.group(1)) / 100.0 if m_srev else 0.0

        m_soul = re.search(r"降低敌阵(\d+)点通灵之魂", self.super_safe)
        self.super_drop_soul = int(m_soul.group(1)) if m_soul else 0
        m_gsoul = re.search(r"获得(\d+)点通灵之魂", self.super_safe)
        self.super_gain_soul = int(m_gsoul.group(1)) if m_gsoul else 0
        m_sbp = re.search(r"(\d+)点\[格挡之力\]", self.super_safe)
        self.super_block_point = float(m_sbp.group(1)) if m_sbp else 0.0

        m_received_soul = re.search(
            r"受到伤害后[，,]降低敌阵(\d+)点通灵之魂（可触发(\d+)次）",
            self.passive_safe,
        )
        self.received_drop_soul = int(m_received_soul.group(1)) if m_received_soul else 0
        self.received_drop_soul_uses = (
            int(m_received_soul.group(2))
            if m_received_soul
            else None
        )

        self.super_hide = "获得[隐身]" in self.super_safe
        self.super_immunity = 1 if "获得[免疫]" in self.super_safe else 0
        self.super_no_damage = 1 if "获得[免伤]" in self.super_safe else 0
        self.immune_vigour_down = "免疫气势降低效果" in self.passive_safe
        self.super_seal = "[超杀封印]" in self.super_safe
        self.super_double_hit = "[二段连击]" in self.super_safe
        self.super_extra_hit = (not self.super_double_hit) and ("获得1次[连击]" in self.super_safe or "获得[连击]" in self.super_safe)
        self.super_combo = "获得1次[连携]" in self.super_safe or "获得[连携]" in self.super_safe
        # 煌耀璨金·龙尊：若携带契约精灵，则在前3个大回合开始时，令自身获得1次[连携]
        m_crc = re.search(r"若携带契约精灵，则在前(\d+)个大回合开始时，令自身获得1次\[连携\]", self.passive_raw)
        self.contract_round_combo = int(m_crc.group(1)) if m_crc else 0
        self.super_vigour_res = "[回气储备]" in self.super_safe
        self.super_lock = "[灵力枷锁]" in self.super_safe

        m_dec = re.search(r"\[疗愈衰减·(\d+)%\]", self.super_safe)
        self.super_decay = float(m_dec.group(1)) / 100.0 if m_dec else 0.0

        m_dt = re.search(r"\[受伤提升·(\d+)%\]", self.super_safe)
        self.super_dmg_taken_up = float(m_dt.group(1)) / 100.0 if m_dt else 0.0
        m_dt_resist = re.search(
            r"受伤提升·\d+%[^；;。]*?目标可消耗(\d+)点\[抵抗之力\]",
            self.super_safe,
        )
        self.super_dmg_taken_up_resist = float(m_dt_resist.group(1)) if m_dt_resist else 88.0

        # [龙尊权能] 条件句专属解析
        self.auth_enter_immunity = 1 if ("拥有[免疫]" in self.passive_auth or "获得[免疫]" in self.passive_auth) else 0
        self.auth_enter_no_damage = 1 if ("拥有[免伤]" in self.passive_auth or "获得[免伤]" in self.passive_auth) else 0
        self.dragon_preempt = "获得[抢占先机]" in self.passive_auth
        m_acm = re.search(r"\[暴伤提升·(\d+)%\]", self.super_auth)
        self.auth_super_crit_mult = float(m_acm.group(1)) / 100.0 if m_acm else 0.0
        self.auth_super_double_hit = "[二段连击]" in self.super_auth
        self.auth_super_extra_hit = (not self.auth_super_double_hit) and ("[连击]" in self.super_auth)
        self.auth_super_immunity = 1 if "获得[免疫]" in self.super_auth else 0
        self.auth_super_no_damage = 1 if "获得[免伤]" in self.super_auth else 0
        m_ads = re.search(r"降低敌阵(\d+)点通灵之魂", self.super_auth)
        self.auth_super_drop_soul = int(m_ads.group(1)) if m_ads else 0
        m_ags = re.search(r"获得(\d+)点通灵之魂", self.super_auth)
        self.auth_super_gain_soul = int(m_ags.group(1)) if m_ags else 0
        m_immune_soul = re.search(
            r"受到攻击后[^；;。]*?若触发免疫[^；;。]*?获得(\d+)点通灵之魂"
            r"[^；;。]*?可触发(\d+)次",
            self.passive_safe,
        )
        self.passive_immune_soul_gain = int(m_immune_soul.group(1)) if m_immune_soul else 0
        self.passive_immune_soul_uses = int(m_immune_soul.group(2)) if m_immune_soul else 0

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        if self.is_lingchu:
            unit.flags.add("灵初被动")
        if self.dmg_red > 0:
            unit.dmg_red = min(0.60, unit.dmg_red + self.dmg_red)
        if self.atk_boost > 0:
            unit.atk_boost = min(1.50, unit.atk_boost + self.atk_boost)
        unit.flat_boost += self.flat_boost
        unit.flat_reduce += self.flat_reduce
        unit.full_boost += self.full_boost
        unit.block_point += self.enter_block_point
        unit.immunity += self.enter_immunity
        unit.no_damage += self.enter_no_damage
        if self.immune_vigour_down:
            unit.flags.add("免疫气势降低")
        if self.enter_elemental_act:
            unit.add_status(
                StatusInstance(
                    name="元素活化",
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=None,
                )
            )
        if self.enter_crit_mult > 0:
            unit.add_status(
                StatusInstance(
                    name="暴伤提升",
                    value=self.enter_crit_mult,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=None,
                )
            )
        if self.solid_def > 0:
            unit.add_status(
                StatusInstance(
                    name="坚固防御",
                    value=self.solid_def,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=None,
                )
            )
        if self.enter_hp_pct > 0:
            inc = float(round(unit.base_hp_max * self.enter_hp_pct))
            unit.hp_max += inc
            unit.hp += inc
        if self.enter_shield_pct > 0:
            unit.shield_att += float(round(unit.base_hp_max * self.enter_shield_pct))
        for cnt, pct in self.enter_revives:
            for _ in range(cnt):
                unit.death_revives.append(
                    ReviveCharge(
                        name=f"死亡复生·{int(pct * 100)}%",
                        pct=pct,
                        source_base_hp=unit.base_hp_max,
                        tier=EffectTier.HIGH,
                        cleanses_no_heal=True,
                        is_death_revive=True,
                    )
                )
        if "龙尊权能" in unit.flags:
            unit.immunity += self.auth_enter_immunity
            unit.no_damage += self.auth_enter_no_damage

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        unit.skill_budgets["bwiki_auth_br_cm"] = 0
        if self._longzun_aux_enabled(unit) and unit.alive and "龙尊权能" in unit.flags:
            key = "longzun_aux_crime_points"
            unit.skill_budgets[key] = unit.skill_budgets.get(key, 0) + 3
        if self.dragon_preempt and unit.alive and "龙尊权能" in unit.flags and not unit.has_status("抢占先机"):
            unit.add_status(StatusInstance("抢占先机", tier=EffectTier.LINGCHU))
        if (unit.alive and big_round <= self.contract_round_combo
                and own_contract_units(engine, unit)):
            # _run_full_turn 开头会清空连携队列，先挂起，到己阵下个完整回合开始时再入队
            unit.skill_budgets["round_start_combo_pending"] = 1
        if (unit.alive and big_round >= 2 and self.enter_hp_supply_pct > 0
                and (self.enter_hp_supply_last_round is None
                     or big_round <= self.enter_hp_supply_last_round)):
            unit.apply_heal(unit.base_hp_max * self.enter_hp_supply_pct)

    @staticmethod
    def _longzun_aux_enabled(unit: Unit) -> bool:
        return unit.race_id == 7238 and "longzun_aux_experiment" in unit.flags

    @staticmethod
    def _longzun_aux_strike(engine: "BattleEngine", unit: Unit, target: Unit,
                            mult_pct: float, source: str) -> None:
        from ..damage import strike
        hit = strike(unit, target, mult_pct, kind=DamageKind.DESTROY,
                     force_block=False, rng=engine.rng,
                     defending_side=engine.sides[target.team_id],
                     direct_destroy=source == "罪裁")
        # Independent effects must not become direct attack targets or attack damage.
        engine.log.events.append(
            f"龙尊附伤实验[{source}] T{unit.team_id}:{unit.uid}->T{target.team_id}:{target.uid} "
            f"{mult_pct:g}% hp_damage={hit.to_hp:.0f} shield_damage={hit.absorbed_att:.0f} hp={target.hp:.0f}"
        )
        if hit.died:
            engine._handle_true_deaths([target])

    def on_after_hit(self, engine: "BattleEngine", unit: Unit, target: Unit,
                     hit_res: "HitResult", is_super: bool) -> None:
        # Misses are outside the verified replay sample; keep that branch inactive.
        if (not self._longzun_aux_enabled(unit) or hit_res.kind != DamageKind.ATTACK
                or hit_res.dodged or not target.alive):
            return
        key = "longzun_aux_crime_points"
        points = unit.skill_budgets.get(key, 0)
        if points > 0:
            unit.skill_budgets[key] = points - 1
            self._longzun_aux_strike(engine, unit, target, 200.0, "罪裁")

    def on_being_hit(self, engine: "BattleEngine", unit: Unit, attacker: Unit,
                     hit_res: "HitResult", is_super: bool) -> None:
        if self.passive_immune_soul_gain > 0 and hit_res.immune:
            key = "bwiki_passive_immune_soul_uses"
            used = unit.skill_budgets.get(key, 0)
            if used < self.passive_immune_soul_uses:
                engine.add_soul(unit.team_id, self.passive_immune_soul_gain,
                                f"{unit.name}免疫触发加魂")
                unit.skill_budgets[key] = used + 1

        if self.received_drop_soul > 0 and not hit_res.dodged and hit_res.to_hp > 0:
            key = "bwiki_received_drop_soul_uses"
            used = unit.skill_budgets.get(key, 0)
            if self.received_drop_soul_uses is None or used < self.received_drop_soul_uses:
                engine.add_soul(1 - unit.team_id, -self.received_drop_soul,
                                f"{unit.name}受伤降魂")
                unit.skill_budgets[key] = used + 1

        if (self.crisis_signal_uses <= 0
                or (hit_res.to_hp <= 0 and hit_res.absorbed_att <= 0)):
            return
        key = "bwiki_crisis_signal_uses"
        used = unit.skill_budgets.get(key, 0)
        if used >= self.crisis_signal_uses:
            return
        target = engine.sides[1 - unit.team_id].unit_at(unit.x, unit.y)
        if target is None:
            return
        unit.skill_budgets[key] = used + 1
        if target.immunity > 0:
            target.immunity -= 1
        elif target.no_damage > 0:
            target.no_damage -= 1
        else:
            target.block_point = max(0.0, target.block_point - 400.0)

    def _longzun_aux_after_super(self, engine: "BattleEngine", unit: Unit) -> None:
        enemies = engine.sides[1 - unit.team_id].alive_units()
        if enemies:
            # Tied vigour uses the existing slot order as a diagnostic assumption.
            target = min(enemies, key=lambda u: (-u.vigour, *u.slot_order))
            self._longzun_aux_strike(engine, unit, target, 300.0, "权能")
        # The three-use clause limits immunity, not the independently verified damage.
        self._grant_authority_super_no_damage(unit)

    def _grant_authority_super_no_damage(self, unit: Unit) -> None:
        if self.auth_super_no_damage <= 0:
            return
        if unit.race_id == 7238:
            key = "longzun_aux_immunity_uses"
            used = unit.skill_budgets.get(key, 0)
            if used >= 3:
                return
            unit.skill_budgets[key] = used + 1
        unit.no_damage += self.auth_super_no_damage

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        spec = self.super_spec if is_super else self.normal_spec
        if is_super and (self.super_instant_kill_chance > 0 or self.super_immunity_mult > 0):
            spec = copy.copy(spec)
            if self.super_instant_kill_chance > 0:
                spec.instant_kill_flat = (
                    3_999_999.0
                    if engine.rng.random() < self.super_instant_kill_chance
                    else 0.0
                )
            if self.super_immunity_mult > 0 and unit.immunity > 0:
                spec.mult_pct = self.super_immunity_mult
        return spec

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        if not is_super:
            return
        if self.cname == "煌耀璨金·龙尊" and targets:
            targets[0].block_point = max(0.0, targets[0].block_point - 400.0)
        if self.super_crit_up > 0:
            unit.crit_rate += self.super_crit_up
        if self.super_battle_intent > 0:
            unit.add_status(
                StatusInstance(
                    name="战意激增",
                    value=self.super_battle_intent,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="casts",
                    applied_before_cast=True,
                )
            )
        if self.super_crit_mult > 0:
            unit.add_status(
                StatusInstance(
                    name="暴伤提升",
                    value=self.super_crit_mult,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=2,
                    timing_unit="own_pr",
                    applied_before_cast=True,
                )
            )
        if "龙尊权能" in unit.flags and self.auth_super_crit_mult > 0 and unit.skill_budgets.get("bwiki_auth_br_cm", 0) == 0:
            unit.skill_budgets["bwiki_auth_br_cm"] = 1
            unit.add_status(
                StatusInstance(
                    name="暴伤提升",
                    value=self.auth_super_crit_mult,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=None,
                )
            )
        if self.super_crit_charge > 0:
            unit.add_status(
                StatusInstance(
                    name="暴击蓄力",
                    value=self.super_crit_charge,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="casts",
                    applied_before_cast=True,
                )
            )
        for t in targets:
            if self.super_lock:
                t.add_status(
                    StatusInstance(
                        name="灵力枷锁",
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_neg",
                        remaining_turns=1,
                        timing_unit="casts",
                    ),
                    resist_cost=264.0,
                )
            if self.super_seal:
                t.add_status(
                    StatusInstance(
                        name="超杀封印",
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_neg",
                        remaining_turns=1,
                        timing_unit="casts",
                    ),
                    resist_cost=88.0,
                )
            if self.super_decay > 0:
                t.add_status(
                    StatusInstance(
                        name="疗愈衰减",
                        value=self.super_decay,
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_neg",
                        source_unit_id=unit.uid,
                        source_team_id=unit.team_id,
                        source_base_hp=unit.base_hp_max,
                    )
                )
            if self.super_dmg_taken_up > 0:
                t.add_status(
                    StatusInstance(
                        name="受伤提升",
                        value=self.super_dmg_taken_up,
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_neg",
                    ),
                    resist_cost=self.super_dmg_taken_up_resist,
                )

    def on_after_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, results: List["HitResult"]) -> None:
        if self.after_attack_vigour_drop > 0 and results:
            rkey = f"bwiki_vdrop_r{engine.current_big_round}"
            used_r = unit.skill_budgets.get(rkey, 0)
            if self.after_attack_vigour_drop_per_round == 0 or used_r < self.after_attack_vigour_drop_per_round:
                enemy_map = {(u.team_id, u.uid): u for u in engine.sides[1 - unit.team_id].units}
                seen_uids = set()
                applied = False
                for hit in results:
                    target_key = (hit.target_team, hit.target_uid)
                    if target_key in seen_uids:
                        continue
                    seen_uids.add(target_key)
                    t = enemy_map.get(target_key)
                    if t is None or not t.alive or t.team_id == unit.team_id:
                        continue
                    applied = True
                    if {"免疫气势降低", "immune_vigour_down"} & t.flags:
                        continue
                    if self.after_attack_vigour_drop_resist > 0 and t.resist_point >= self.after_attack_vigour_drop_resist:
                        t.resist_point -= self.after_attack_vigour_drop_resist
                    else:
                        t.vigour = max(0, t.vigour - self.after_attack_vigour_drop)
                if applied:
                    unit.skill_budgets[rkey] = used_r + 1

        if not is_super:
            return
        used = unit.skill_budgets.get("bwiki_super_cnt", 0)
        if used < self.super_limit:
            unit.skill_budgets["bwiki_super_cnt"] = used + 1
            if self.super_heal_pct > 0:
                unit.apply_heal(unit.base_hp_max * self.super_heal_pct)
            if self.super_shield_pct > 0:
                unit.shield_att += float(round(unit.base_hp_max * self.super_shield_pct))
            if self.super_block_point > 0:
                unit.block_point += self.super_block_point
            unit.immunity += self.super_immunity
            unit.no_damage += self.super_no_damage
            if self.super_revive_pct > 0:
                unit.death_revives.append(
                    ReviveCharge(
                        name=f"死亡复生·{int(self.super_revive_pct * 100)}%",
                        pct=self.super_revive_pct,
                        source_base_hp=unit.base_hp_max,
                        tier=EffectTier.HIGH,
                        cleanses_no_heal=True,
                        is_death_revive=True,
                    )
                )
            if self.super_hide:
                unit.add_status(
                    StatusInstance(
                        name="隐身",
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_pos",
                        remaining_turns=2,
                        timing_unit="own_full_turn",
                        applied_before_cast=False,
                    )
                )
        if self.super_focus_enemy_turns > 0 and self.super_focus_uses > 0:
            key = "bwiki_focus_all_uses"
            focus_uses = unit.skill_budgets.get(key, 0)
            if focus_uses < self.super_focus_uses:
                unit.skill_budgets[key] = focus_uses + 1
                engine.set_focus(
                    unit,
                    "集中·全体",
                    enemy_pr_turns=self.super_focus_enemy_turns,
                )
        if self.super_drop_soul > 0:
            engine.add_soul(1 - unit.team_id, -self.super_drop_soul, f"{unit.name}降魂")
        if self.super_gain_soul > 0:
            engine.add_soul(unit.team_id, self.super_gain_soul, f"{unit.name}加魂")
        if self.super_vigour_res:
            unit.vigour_reserve += 100

        if "龙尊权能" in unit.flags:
            unit.immunity += self.auth_super_immunity
            if self._longzun_aux_enabled(unit):
                self._longzun_aux_after_super(engine, unit)
            else:
                self._grant_authority_super_no_damage(unit)
            if self.auth_super_drop_soul > 0:
                engine.add_soul(1 - unit.team_id, -self.auth_super_drop_soul, f"{unit.name}权能降魂")
            if self.auth_super_gain_soul > 0:
                engine.add_soul(unit.team_id, self.auth_super_gain_soul, f"{unit.name}权能加魂")

        if self.super_double_hit and unit.alive and unit.full_turn_casts == 1:
            engine.enqueue_extra_hit(unit, count=2)
        elif self.super_extra_hit and unit.alive and unit.full_turn_casts == 1:
            engine.enqueue_extra_hit(unit)
        elif "龙尊权能" in unit.flags and self.auth_super_double_hit and unit.alive and unit.full_turn_casts == 1:
            engine.enqueue_extra_hit(unit, count=2)
        elif "龙尊权能" in unit.flags and self.auth_super_extra_hit and unit.alive and unit.full_turn_casts == 1:
            engine.enqueue_extra_hit(unit)
        elif self.super_combo and unit.alive:
            engine.grant_combo(unit, source_id=unit.uid)

        if (self.cname == "煌耀璨金·龙尊" and results
                and results[0].target_team == 1 - unit.team_id):
            target = next(
                (u for u in engine.sides[results[0].target_team].units if u.uid == results[0].target_uid),
                None,
            )
            if target is not None:
                row = [u for u in engine.sides[1 - unit.team_id].alive_units() if u.y == target.y]
                if row:
                    from ..damage import strike
                    per_target_mult = 300.0 / len(row)
                    for row_target in row:
                        hit = strike(unit, row_target, per_target_mult, kind=DamageKind.DESTROY, rng=engine.rng)
                        if hit.died:
                            engine._handle_true_deaths([row_target])


class MimengliAutoHandler(BwikiAutoHandler):
    """Shared 926531/926532 every-three-own-turn passive clause."""

    def __init__(self, cname: str, entry: Dict[str, Any]) -> None:
        super().__init__(cname, entry)
        # The generic entry parser must not treat the periodic 15% clause as
        # part of the permanent 30% reduction granted at battle entry.
        passive_without_cycle = re.sub(
            r"每3个己阵完整回合结束后[^；;。]*[；;。]?", "", self.passive_safe
        )
        self.dmg_red = sum(
            x / 100.0
            for x in _self_effect_values(passive_without_cycle, r"\[受伤降低·(\d+)%\]")
        )
        self.atk_boost = sum(
            x / 100.0
            for x in _self_effect_values(passive_without_cycle, r"\[伤害提升·(\d+)%\]")
        )

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        if ended_team_id != unit.team_id or not unit.alive:
            return

        key = "mimengli_periodic_turns"
        turns = unit.skill_budgets.get(key, 0) + 1
        if turns < 3:
            unit.skill_budgets[key] = turns
            return
        unit.skill_budgets[key] = 0

        if unit.get_total_dmg_red() >= 0.60:
            unit.add_status(
                StatusInstance(
                    name="伤害提升",
                    value=0.30,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                )
            )
        else:
            unit.add_status(
                StatusInstance(
                    name="受伤降低",
                    value=0.15,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                )
            )


class YinzhiAutoHandler(BwikiAutoHandler):
    """音织的已配置前三大回合灵盾与格挡之力。"""

    def __init__(self, cname: str, entry: Dict[str, Any]) -> None:
        super().__init__(cname, entry)
        m_round = re.search(
            r"前(\d+)个大回合开始时[^；;。]*?(\d+)%基础生命值上限的灵盾值"
            r"[^；;。]*?(\d+)点\[格挡之力\]",
            self.passive_safe,
        )
        self.round_resource_uses = int(m_round.group(1)) if m_round else 0
        self.round_shield_pct = float(m_round.group(2)) / 100.0 if m_round else 0.0
        self.round_block_power = int(m_round.group(3)) if m_round else 0
        self.enter_block_point = 0.0

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        super().on_big_round_start(engine, unit, big_round)
        if (not unit.alive or big_round > self.round_resource_uses
                or self.round_shield_pct <= 0 or self.round_block_power <= 0):
            return
        unit.shield_att += int(unit.base_hp_max * self.round_shield_pct)
        unit.block_point += self.round_block_power


class AloisAutoHandler(BwikiAutoHandler):
    """堕王残冕·阿洛伊斯的付费入场增伤和超杀前状态。"""

    ENTRY_BOOST_SOURCE = "native-926618-entry"

    def __init__(self, cname: str, entry: Dict[str, Any]) -> None:
        super().__init__(cname, entry)
        m_super = re.search(
            r"出手前[^；;。]*?\[伤害提升·(\d+)%\]与\[受伤降低·(\d+)%\]"
            r"（持续(\d+)个己阵完整回合）",
            self.super_safe,
        )
        self.super_pre_atk_boost = float(m_super.group(1)) / 100.0 if m_super else 0.0
        self.super_pre_dmg_red = float(m_super.group(2)) / 100.0 if m_super else 0.0
        self.super_pre_turns = int(m_super.group(3)) if m_super else 0
        m_entry_buff = re.search(
            r"最后的?4位神平衡[^；;。]*?获得\[伤害提升·(\d+)%\]"
            r"[^；;。]*?消耗(\d+)点\[强化之力\]",
            self.passive_safe,
        )
        self.entry_ally_boost = float(m_entry_buff.group(1)) / 100.0 if m_entry_buff else 0.0
        self.entry_strengthen_cost = float(m_entry_buff.group(2)) if m_entry_buff else 0.0

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        super().on_battle_enter(engine, unit)
        if unit.skill_budgets.get("alois_entry_boost_done", 0):
            return
        unit.skill_budgets["alois_entry_boost_done"] = 1
        candidates = [
            ally for ally in engine.sides[unit.team_id].units
            if ally.uid != unit.uid
            and not ally.is_phantom
            and ally.base_role() == "神平衡"
        ]
        if len(candidates) > 4:
            return
        for ally in candidates:
            ally.add_status(
                StatusInstance(
                    name="伤害提升",
                    value=self.entry_ally_boost,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    source_unit_id=unit.uid,
                    source_team_id=unit.team_id,
                    meta={"source": self.ENTRY_BOOST_SOURCE},
                ),
                enhance_cost=self.entry_strengthen_cost,
                allow_while_dead=True,
            )

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool,
                       targets: List[Unit]) -> None:
        super().on_before_cast(engine, unit, is_super, targets)
        if not is_super or self.super_pre_turns <= 0:
            return
        for name, value in (
            ("伤害提升", self.super_pre_atk_boost),
            ("受伤降低", self.super_pre_dmg_red),
        ):
            if value > 0:
                unit.add_status(
                    StatusInstance(
                        name=name,
                        value=value,
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_pos",
                        remaining_turns=self.super_pre_turns,
                        timing_unit="own_full_turn",
                        applied_before_cast=True,
                    )
                )

    def on_being_hit(self, engine: "BattleEngine", unit: Unit, attacker: Unit,
                     hit_res: "HitResult", is_super: bool) -> None:
        super().on_being_hit(engine, unit, attacker, hit_res, is_super)
        if (unit.skill_budgets.get("alois_entry_boost_removed", 0)
                or hit_res.to_hp <= 0
                or unit.hp >= unit.hp_max * 0.30):
            return
        unit.skill_budgets["alois_entry_boost_removed"] = 1
        for ally in engine.sides[unit.team_id].units:
            ally.statuses = [
                status for status in ally.statuses
                if not (
                    status.name == "伤害提升"
                    and status.source_unit_id == unit.uid
                    and status.meta.get("source") == self.ENTRY_BOOST_SOURCE
                )
            ]


class TianquanAutoHandler(BwikiAutoHandler):
    """御鼎龙尊·圣主: contract effects and the delayed Tianquan clause."""

    _SHIELD_ROLES = {"神平衡", "神盾"}
    _ATTACK_ROLES = {"神速", "神攻"}

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        super().on_battle_enter(engine, unit)
        if unit.skill_budgets.get("tianquan_contract_entry", 0):
            return

        contracts = own_contract_units(engine, unit)
        shield_contracts = [c for c in contracts if c.base_role() in self._SHIELD_ROLES]
        attack_contracts = [c for c in contracts if c.base_role() in self._ATTACK_ROLES]
        if not shield_contracts and not attack_contracts:
            return

        if shield_contracts:
            unit.flat_reduce += 2000.0
            for contract in shield_contracts:
                contract.flat_reduce += 2000.0
        if attack_contracts:
            unit.full_boost += 2000.0
            for contract in attack_contracts:
                contract.full_boost += 2000.0
        unit.skill_budgets["tianquan_contract_entry"] = 1

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        super().on_big_round_start(engine, unit, big_round)
        if unit.alive and big_round == 1 and self.enter_hp_supply_pct > 0:
            unit.apply_heal(unit.base_hp_max * self.enter_hp_supply_pct)

    def on_after_cast(
        self,
        engine: "BattleEngine",
        unit: Unit,
        is_super: bool,
        results: List["HitResult"],
    ) -> None:
        super().on_after_cast(engine, unit, is_super, results)
        if not is_super or not unit.alive:
            return

        engine.set_focus(unit, "集中·全体", enemy_pr_turns=2)
        if unit.skill_budgets.get("tianquan_ready", 0) == 0:
            unit.skill_budgets["tianquan_ready"] = 1
            unit.add_status(
                StatusInstance(
                    name="天权圣令",
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=2,
                    timing_unit="enemy_full_turn",
                )
            )

    def on_full_turn_end(self, engine: "BattleEngine", unit: Unit, ended_team_id: int) -> None:
        if ended_team_id == unit.team_id or not unit.alive or unit.shield_att <= 0:
            return
        status = next((s for s in unit.statuses if s.name == "天权圣令"), None)
        if status is None or status.remaining_turns != 1:
            return

        unit.statuses.remove(status)
        contracts = own_contract_units(engine, unit)
        shield_contracts = [c for c in contracts if c.base_role() in self._SHIELD_ROLES]
        attack_contracts = [c for c in contracts if c.base_role() in self._ATTACK_ROLES]
        if shield_contracts:
            shield_contracts[0].shield_att += float(round(unit.base_hp_max * 0.50))
        if attack_contracts:
            engine.grant_combo(attack_contracts[0], source_id=unit.uid)


class FullmoonAutoHandler(BwikiAutoHandler):
    """因缘标记、因缘之力及满月自身的入场/超杀条件。"""

    _MARK_TARGET_ROLES = {"神召唤师", "超级英雄"}
    _MARK_TARGET_NAMES = ("金玉", "药郎", "青云")

    @classmethod
    def _is_mark_target(cls, unit: Unit) -> bool:
        if not unit.alive or unit.is_contract or unit.is_envoy or unit.race_id == 7356:
            return False

        from ..data_loader import lookup_pet_stats

        stats = lookup_pet_stats(unit.race_id, unit.name) or {}
        canonical = str(stats.get("canonical_name") or _strip_prefix(unit.name))
        entry = _load_bwiki().get(canonical, {})
        secondary_role = str((entry.get("info") or {}).get("职业2", ""))
        if secondary_role in cls._MARK_TARGET_ROLES:
            return True
        return "灵初" in unit.name and any(name in canonical for name in cls._MARK_TARGET_NAMES)

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        if unit.skill_budgets.get("fullmoon_entry_done", 0):
            return
        super().on_battle_enter(engine, unit)

        base_crit = unit.base_crit_rate if unit.base_crit_rate is not None else unit.crit_rate
        if base_crit >= 1.40:
            unit.skill_budgets["fullmoon_entry_crit_charges"] = 2
        unit.add_status(
            StatusInstance(
                name="隐身",
                tier=EffectTier.LINGCHU,
                polarity="lingchu_pos",
                remaining_turns=1,
                timing_unit="big_round",
            )
        )

        marked = []
        for ally in engine.sides[unit.team_id].units:
            if self._is_mark_target(ally):
                marked.append(ally.uid)
                if not ally.has_status("因缘果报"):
                    ally.add_status(
                        StatusInstance(
                            name="因缘果报",
                            tier=EffectTier.LINGCHU,
                            polarity="lingchu_pos",
                            source_unit_id=unit.uid,
                            source_team_id=unit.team_id,
                        )
                    )
        unit.entry_snapshot["fullmoon_marked_uids"] = marked
        unit.skill_budgets["fullmoon_entry_done"] = 1

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        spec = super().get_skill_spec(engine, unit, is_super)
        if not is_super or unit.skill_budgets.get("fullmoon_fate_power", 0) <= 0:
            return spec

        unit.skill_budgets["fullmoon_fate_power"] -= 1
        spec = copy.copy(spec)
        if engine.rng.random() < 0.40:
            spec.instant_kill_flat = max(spec.instant_kill_flat, 3_999_999.0)
        else:
            unit.skill_budgets["fullmoon_fate_crit_pending"] = (
                unit.skill_budgets.get("fullmoon_fate_crit_pending", 0) + 1
            )
        return spec

    def on_before_cast(self, engine: "BattleEngine", unit: Unit, is_super: bool, targets: List[Unit]) -> None:
        super().on_before_cast(engine, unit, is_super, targets)

        if unit.skill_budgets.get("fullmoon_entry_crit_charges", 0) > 0:
            unit.skill_budgets["fullmoon_entry_crit_charges"] -= 1
            unit.add_status(
                StatusInstance(
                    name="暴击蓄力",
                    value=1.0,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="casts",
                    applied_before_cast=True,
                )
            )

        fate_crit = unit.skill_budgets.get("fullmoon_fate_crit_pending", 0)
        if fate_crit > 0:
            unit.skill_budgets["fullmoon_fate_crit_pending"] = fate_crit - 1
            unit.add_status(
                StatusInstance(
                    name="暴击蓄力",
                    value=0.5,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="casts",
                    applied_before_cast=True,
                )
            )

        if not is_super:
            return
        marked_uids = unit.entry_snapshot.get("fullmoon_marked_uids", [])
        if not marked_uids:
            return
        own_units = {ally.uid: ally for ally in engine.sides[unit.team_id].units}
        if all(uid not in own_units or not own_units[uid].alive for uid in marked_uids):
            unit.add_status(
                StatusInstance(
                    name="暴击蓄力",
                    value=1.0,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="casts",
                    applied_before_cast=True,
                )
            )


class DimensionAutoHandler(BwikiAutoHandler):
    """执御次元·龙尊's super, no-HP-loss soul drain and resonance effect."""

    _RACE_IDS = {7502, 7503, 7504, 7530}

    def on_after_cast(
        self,
        engine: "BattleEngine",
        unit: Unit,
        is_super: bool,
        results: List["HitResult"],
    ) -> None:
        super().on_after_cast(engine, unit, is_super, results)
        if is_super and unit.alive:
            key = "dimension_super_immunity_uses"
            used = unit.skill_budgets.get(key, 0)
            if used < 3:
                unit.skill_budgets[key] = used + 1
                unit.no_damage += 1
            engine.set_focus(unit, "集中·全体", enemy_pr_turns=3)

    def on_being_hit(
        self,
        engine: "BattleEngine",
        unit: Unit,
        attacker: Unit,
        hit_res: "HitResult",
        is_super: bool,
    ) -> None:
        if (hit_res.kind != DamageKind.ATTACK or hit_res.dodged or hit_res.immune
                or hit_res.to_hp > 0 or not unit.alive or attacker.is_envoy
                or getattr(engine, "_in_order_assist", False)):
            return

        key = f"dimension_zero_hit_soul_r{engine.current_big_round}"
        used = unit.skill_budgets.get(key, 0)
        if used >= 2:
            return
        unit.skill_budgets[key] = used + 1
        engine.add_soul(1 - unit.team_id, -4, f"{unit.name}免伤命中降魂")

    def on_ally_resonance(self, engine: "BattleEngine", unit: Unit, owner: Unit) -> None:
        if unit.race_id not in self._RACE_IDS or not unit.has_status("执御次元"):
            return
        soul = engine.souls.get(unit.team_id)
        if soul is None or soul.triggered != 3:
            return

        unit.statuses = [s for s in unit.statuses if s.name != "执御次元"]
        engine.set_focus(unit, "集中·全体", enemy_pr_turns=2)
        unit.no_damage += 2


class XiAutoHandler(BwikiAutoHandler):
    """圣翎启世·夕 gains focus only when no living ally already has it."""

    def __init__(self, cname: str, entry: Dict[str, Any]) -> None:
        super().__init__(cname, entry)
        self.super_focus_enemy_turns = 0

    def on_after_cast(
        self,
        engine: "BattleEngine",
        unit: Unit,
        is_super: bool,
        results: List["HitResult"],
    ) -> None:
        super().on_after_cast(engine, unit, is_super, results)
        if not is_super or not unit.alive:
            return
        allies = engine.sides[unit.team_id].alive_units()
        if any(ally.focus and "集中" in ally.focus for ally in allies):
            return
        engine.set_focus(unit, "集中·全体", enemy_pr_turns=2)


class WhiteKnightAutoHandler(BwikiAutoHandler):
    """圣冕白骑士的条件入场效果与全阵六次出手联动。"""

    def __init__(self, cname: str, entry: Dict[str, Any]) -> None:
        super().__init__(cname, entry)
        self.atk_boost = 0.0

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        super().on_battle_enter(engine, unit)
        if not unit.skill_budgets.get("white_knight_damage_entry", 0):
            unit.atk_boost = min(1.50, unit.atk_boost + 0.40)
            unit.skill_budgets["white_knight_damage_entry"] = 1
        if unit.skill_budgets.get("white_knight_passive_entry", 0):
            return
        unit.skill_budgets["white_knight_passive_entry"] = 1
        attackers = sum(
            ally.base_role() == "神攻"
            for ally in engine.sides[unit.team_id].all_roster()
        )
        if attackers <= 1:
            unit.add_status(
                StatusInstance(
                    name="净邪断魄",
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                )
            )
            unit.add_status(
                StatusInstance(
                    name="隐身",
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="big_round",
                )
            )

    def on_team_cast_completed(
        self,
        engine: "BattleEngine",
        unit: Unit,
        actor: Unit,
        is_super: bool,
    ) -> None:
        if not unit.alive or not unit.has_status("净邪断魄"):
            return
        key = "white_knight_team_casts"
        count = unit.skill_budgets.get(key, 0)
        if count >= 6:
            return
        count += 1
        unit.skill_budgets[key] = count
        if count == 6:
            engine.grant_combo(unit, source_id=unit.uid, mode="direct")
            unit.vigour_reserve += 100


class SupergodDragonAutoHandler(BwikiAutoHandler):
    """星宙超神·龙尊的回合资源与超星龙息充能。"""

    def on_big_round_start(self, engine: "BattleEngine", unit: Unit, big_round: int) -> None:
        super().on_big_round_start(engine, unit, big_round)
        if unit.alive:
            engine.add_soul(unit.team_id, 2, f"{unit.name}大回合加魂")

    def on_after_cast(
        self,
        engine: "BattleEngine",
        unit: Unit,
        is_super: bool,
        results: List["HitResult"],
    ) -> None:
        super().on_after_cast(engine, unit, is_super, results)
        if is_super and "龙尊权能" in unit.flags:
            key = "superdragon_breath_charges"
            unit.skill_budgets[key] = unit.skill_budgets.get(key, 0) + 1


class MoonShadowAutoHandler(BwikiAutoHandler):
    """寂夜御影·月影王的契约入场与闪避灵力资源。"""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        super().on_battle_enter(engine, unit)
        if unit.skill_budgets.get("moon_shadow_entry_done", 0):
            return
        unit.skill_budgets["moon_shadow_entry_done"] = 1
        unit.add_status(
            StatusInstance(
                name="战略闪避",
                tier=EffectTier.LINGCHU,
                polarity="lingchu_pos",
                remaining_turns=1,
                timing_unit="big_round",
            )
        )
        contracts = own_contract_units(engine, unit)
        if not contracts:
            return
        for contract in contracts:
            contract.flat_boost += 1200
        engine.set_focus(unit, "集中·全体", full_turns=2)
        engine.sides[unit.team_id].dodge_spirit += 600

    def on_after_cast(
        self,
        engine: "BattleEngine",
        unit: Unit,
        is_super: bool,
        results: List["HitResult"],
    ) -> None:
        super().on_after_cast(engine, unit, is_super, results)
        if not is_super:
            return
        key = "moon_shadow_super_resource_uses"
        used = unit.skill_budgets.get(key, 0)
        if used >= 3:
            return
        unit.skill_budgets[key] = used + 1
        engine.set_focus(unit, "集中·全体", full_turns=2,
                         skip_current_full_turn=True)
        engine.sides[unit.team_id].dodge_spirit += 800


class MagicianAutoHandler(BwikiAutoHandler):
    """惊魂幻戏·魔术师的同排入场条件与竞技变幻次数。"""

    def __init__(self, cname: str, entry: Dict[str, Any]) -> None:
        super().__init__(cname, entry)
        # Both boosts are behind a same-row condition and are granted in battle
        # entry, so they must not flow through the unconditional auto parser.
        self.atk_boost = 0.0
        self.dmg_red = 0.0

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        super().on_battle_enter(engine, unit)
        if unit.skill_budgets.get("magician_entry_done", 0):
            return
        unit.skill_budgets["magician_entry_done"] = 1
        enemies = engine.sides[1 - unit.team_id].alive_units()
        if any(sum(enemy.y == y for enemy in enemies) >= 3 for y in (0, 1, 2)):
            unit.add_status(
                StatusInstance(
                    name="伤害提升",
                    value=0.25,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                )
            )
            unit.add_status(
                StatusInstance(
                    name="受伤降低",
                    value=0.20,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                )
            )
        if unit.has_status("竞技专精"):
            for _ in range(7):
                unit.add_status(
                    StatusInstance(
                        name="魔术变幻",
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_pos",
                    )
                )


class BuxiuDescentAutoHandler(BwikiAutoHandler):
    """6586's configured 降 form; intentionally separate from 6582/6583."""

    def on_battle_enter(self, engine: "BattleEngine", unit: Unit) -> None:
        super().on_battle_enter(engine, unit)
        unit.flags.add("气运纵横")
        if "龙尊权能" in unit.flags:
            unit.flags.add("命运领域·降")

    def get_skill_spec(self, engine: "BattleEngine", unit: Unit, is_super: bool) -> SkillSpec:
        if is_super:
            return SkillSpec(mult_pct=600.0, total_share=True,
                             target_mode="row", target_count=2)
        return self.normal_spec

    def select_targets(
        self,
        engine: "BattleEngine",
        unit: Unit,
        is_super: bool,
        spec: SkillSpec,
        enemy_side: "Side",
    ) -> List[Unit]:
        targets = super().select_targets(engine, unit, is_super, spec, enemy_side)
        return targets[:2] if is_super and spec.target_mode == "row" else targets

    def on_before_cast(
        self,
        engine: "BattleEngine",
        unit: Unit,
        is_super: bool,
        targets: List[Unit],
    ) -> None:
        super().on_before_cast(engine, unit, is_super, targets)
        if "气运纵横" in unit.flags and targets:
            target = targets[0]
            stolen_crit = min(0.10, max(0.0, target.crit_rate))
            stolen_block = min(100.0, max(0.0, target.block_point))
            target.crit_rate -= stolen_crit
            unit.crit_rate += stolen_crit
            target.block_point -= stolen_block
            unit.block_point += stolen_block
        if is_super and "龙尊权能" in unit.flags:
            unit.add_status(
                StatusInstance(
                    name="元素变化·进攻",
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="casts",
                    applied_before_cast=True,
                )
            )

    def on_after_cast(
        self,
        engine: "BattleEngine",
        unit: Unit,
        is_super: bool,
        results: List["HitResult"],
    ) -> None:
        super().on_after_cast(engine, unit, is_super, results)
        if not is_super:
            return

        soul = engine.souls.get(unit.team_id)
        spirit_owner = next(
            (ally for ally in engine.sides[unit.team_id].units
             if soul is not None and ally.uid == soul.owner_uid and ally.alive),
            None,
        )
        if spirit_owner is not None and spirit_owner.base_role() in ("神平衡", "神盾"):
            spirit_owner.shield_att += unit.base_hp_max
        if spirit_owner is not None and spirit_owner.base_role() in ("神攻", "神速"):
            spirit_owner.add_status(
                StatusInstance(
                    name="全伤提升",
                    value=6600,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="casts",
                )
            )

        if "命运领域·降" in unit.flags:
            key = f"buxiu_descent_activated_r{engine.current_big_round}"
            if not unit.skill_budgets.get(key, 0):
                unit.skill_budgets[key] = 1
                unit.skill_budgets["buxiu_descent_pending"] = 1
                unit.skill_budgets["buxiu_descent_skip_uid"] = unit.uid

    def on_team_cast_completed(
        self,
        engine: "BattleEngine",
        unit: Unit,
        actor: Unit,
        is_super: bool,
    ) -> None:
        if not unit.skill_budgets.get("buxiu_descent_pending", 0):
            return
        if unit.skill_budgets.pop("buxiu_descent_skip_uid", None) == actor.uid:
            return
        soul = engine.souls.get(unit.team_id)
        if soul is None or soul.owner_uid != actor.uid or not actor.alive:
            return

        soul_points = soul.points
        engine.add_soul(1 - unit.team_id, -soul_points,
                        f"{unit.name}命运领域·降降低敌魂")
        if soul.sealed_enemy_turns <= 0:
            soul.force_trigger_pending += 1
            actor.add_status(
                StatusInstance(
                    name="命运骤临",
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                )
            )
        unit.skill_budgets["buxiu_descent_pending"] = 0

    def on_owner_death(self, engine: "BattleEngine", unit: Unit) -> None:
        if ("气运纵横" not in unit.flags or unit.alive
                or unit.skill_budgets.get("buxiu_descent_revives", 0) >= 3
                or unit.crit_rate < 0.30):
            return
        unit.skill_budgets["buxiu_descent_revives"] = unit.skill_budgets.get(
            "buxiu_descent_revives", 0
        ) + 1
        unit.crit_rate -= 0.30
        unit.apply_heal(
            unit.base_hp_max * 0.45,
            is_revive=True,
            revive_tier=EffectTier.LINGCHU,
            cleanses_no_heal=True,
            revive_source="气运纵横",
        )


class BudongAutoHandler(BwikiAutoHandler):
    """Evidence-backed life supply and soul effects for 6641."""

    @staticmethod
    def _grant_life_supply(engine: "BattleEngine", team_id: int, amount: int,
                           status_name: str) -> None:
        for ally in engine.sides[team_id].all_roster():
            if ally.has_status(status_name):
                ally.add_status(
                    StatusInstance(
                        name="生命补给",
                        value=amount,
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_pos",
                        meta={"mode": "flat"},
                    ),
                    allow_while_dead=True,
                )

    def on_after_hit(
        self,
        engine: "BattleEngine",
        unit: Unit,
        target: Unit,
        hit_res: "HitResult",
        is_super: bool,
    ) -> None:
        if hit_res.kind == DamageKind.ATTACK and hit_res.countered:
            engine.add_soul(1 - unit.team_id, -1,
                            f"{unit.name}克制攻击降敌1魂")

        if not unit.has_status("命尽无常") or not hit_res.died or hit_res.revived:
            return
        key = f"budong_kill_supply_r{engine.current_big_round}"
        if unit.skill_budgets.get(key, 0):
            return
        unit.skill_budgets[key] = 1
        self._grant_life_supply(engine, unit.team_id, 200_000, "葬神不息")

    def on_after_cast(
        self,
        engine: "BattleEngine",
        unit: Unit,
        is_super: bool,
        results: List["HitResult"],
    ) -> None:
        super().on_after_cast(engine, unit, is_super, results)
        if is_super:
            uses = unit.skill_budgets.get("budong_super_supply_uses", 0)
            if uses < 3:
                unit.skill_budgets["budong_super_supply_uses"] = uses + 1
                unit.add_status(
                    StatusInstance(
                        name="生命补给",
                        value=2_000_000,
                        tier=EffectTier.LINGCHU,
                        polarity="lingchu_pos",
                        meta={"mode": "flat"},
                    )
                )

        key = f"budong_passive_r{engine.current_big_round}"
        if unit.skill_budgets.get(key, 0):
            return
        unit.skill_budgets[key] = 1

        enemy_soul = engine.souls.get(1 - unit.team_id)
        own_soul = engine.souls.get(unit.team_id)
        if enemy_soul is not None and own_soul is not None:
            absorbed = min(3, enemy_soul.points)
            if absorbed:
                engine.add_soul(1 - unit.team_id, -absorbed,
                                f"{unit.name}吸收敌阵通灵之魂")
                engine.add_soul(unit.team_id, absorbed,
                                f"{unit.name}吸收敌阵通灵之魂")
        self._grant_life_supply(engine, unit.team_id, 2_000_000, "葬神不息")

    def on_owner_death(self, engine: "BattleEngine", unit: Unit) -> None:
        if unit.alive or not unit.has_status("葬神不息"):
            return
        key = f"budong_death_reserve_r{engine.current_big_round}"
        if unit.skill_budgets.get(key, 0):
            return
        candidates = [ally for ally in engine.sides[unit.team_id].alive_units()
                     if ally.has_status("命尽无常")]
        if not candidates:
            return
        fewest = min(ally.combo_reserve for ally in candidates)
        recipients = [ally for ally in candidates if ally.combo_reserve == fewest]
        if len(recipients) != 1:
            return
        unit.skill_budgets[key] = 1
        recipients[0].combo_reserve += 1


def get_bwiki_auto_handler(cname: str, *, race_id: Optional[int] = None) -> Optional[SkillHandler]:
    clean = re.sub(r"^\[[^\]]+\]", "", cname).strip()
    cache_key = f"{clean}:race{race_id}" if race_id is not None else clean
    if cache_key in _AUTO_HANDLER_CACHE:
        return _AUTO_HANDLER_CACHE[cache_key]
    pets = _load_bwiki()
    entry = pets.get(clean)
    if not entry:
        return None
    handler_type = {
        "溯游忆梦·弥梦离": MimengliAutoHandler,
        "溯游洄梦·弥梦离": MimengliAutoHandler,
        "乐律神音·音织": YinzhiAutoHandler,
        "堕王残冕·阿洛伊斯": AloisAutoHandler,
        "御鼎龙尊·圣主": TianquanAutoHandler,
        "因缘自渡·满月": FullmoonAutoHandler,
        "执御次元·龙尊": DimensionAutoHandler,
        "圣翎启世·夕": XiAutoHandler,
        "圣冕白骑士·寺": WhiteKnightAutoHandler,
        "星宙超神·龙尊": SupergodDragonAutoHandler,
        "寂夜御影·月影王": MoonShadowAutoHandler,
        "惊魂幻戏·魔术师": MagicianAutoHandler,
        "命尽葬神·我自不动": BudongAutoHandler,
    }.get(clean, BwikiAutoHandler)
    if race_id == 6586:
        handler_type = BuxiuDescentAutoHandler
    h = handler_type(clean, entry)
    _AUTO_HANDLER_CACHE[cache_key] = h
    return h

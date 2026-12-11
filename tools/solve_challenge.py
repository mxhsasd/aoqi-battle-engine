from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys
import time
from typing import Any, Dict, List, Optional, Set, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine.challenge import make_screenshot_transform_challenge
from engine.data_loader import load_pet_stats
from engine.models import EffectTier, StatusInstance, Unit
from engine.runner import BattleEngine, LONGZUN_AWAKENING_FP
from engine.skills.registry import DEFAULT_HANDLER, REGISTRY, get_handler_for_unit
from engine.soul import SoulState, get_resonance_rule
from engine.trial_stats import apply_trial_build, load_trial_builds

SOUL_NAME_TO_PBID: Dict[str, int] = {
    "创始开初·昆吾": 220486,
    "造化凝时·弥娅": 220489,
    "圣佑御魂·暗黑": 220459,
    "无上绝武·无敌": 220471,
    "万灵神冕·究": 220483,
    "蛇心之缚·瑟柏娜": 220469,
    "危情时刻·昆仑": 220467,
    "封魔镇魄·黛安娜": 220480,
    "神预天命·女帝": 220475,
    "日月临曦·诺雅": 220485,
}

_HERO_DESCS_CACHE: Optional[Dict[str, str]] = None
_ALL_RESONATORS_CACHE: Optional[Set[str]] = None
_SWF_TRIAL_BUILDS_CACHE: Optional[Dict[str, Any]] = None


def _get_swf_trial_builds() -> Dict[str, Any]:
    """懒加载 939 条 SWF 超完美面板表（data/trial_all_lingchu_components.json）。"""
    global _SWF_TRIAL_BUILDS_CACHE
    if _SWF_TRIAL_BUILDS_CACHE is None:
        _SWF_TRIAL_BUILDS_CACHE = load_trial_builds(all_lingchu=True)
    return _SWF_TRIAL_BUILDS_CACHE


def _load_bwiki_hero_and_resonator_meta() -> Tuple[Dict[str, str], Set[str]]:
    """懒加载 bwiki_pets_skills.json 中的全量灵初英雄技描述与全 27 位通灵师集合。"""
    global _HERO_DESCS_CACHE, _ALL_RESONATORS_CACHE
    if _HERO_DESCS_CACHE is not None and _ALL_RESONATORS_CACHE is not None:
        return _HERO_DESCS_CACHE, _ALL_RESONATORS_CACHE
    descs: Dict[str, str] = {}
    resos: Set[str] = set(SOUL_NAME_TO_PBID.keys())
    bwiki_path = os.path.join(ROOT, "data", "bwiki_pets_skills.json")
    if os.path.exists(bwiki_path):
        with open(bwiki_path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        pets_raw = raw.get("pets", raw) if isinstance(raw, dict) else {}
        for name, info_wrap in pets_raw.items():
            if not isinstance(info_wrap, dict):
                continue
            info = info_wrap.get("info", {})
            role_all = f"{info.get('职业', '')} {info.get('职业2', '')}"
            if "通灵" in role_all:
                resos.add(name)
            sk = info_wrap.get("skills", {})
            if "英雄技" in sk:
                hdesc = str(sk.get("英雄技描述", "") or "").strip()
                if hdesc:
                    descs[name] = hdesc
    _HERO_DESCS_CACHE = descs
    _ALL_RESONATORS_CACHE = resos
    return descs, resos


ALL_LINGCHU_RESONATORS: Set[str] = _load_bwiki_hero_and_resonator_meta()[1]


def _is_female_pet(cn: str, bwiki_pets: Dict[str, Any]) -> bool:
    """结合 bwiki 角色介绍与常见女性角色名判断是否为女性精灵。"""
    female_kw = (
        "女帝", "弥娅", "尼莫妮", "爱心", "瑟柏娜", "盖西瑞", "夕", "诺雅", "拉斐尔",
        "玻丽娅", "大乔", "洛世琦", "缪斯", "弥梦离", "夏因", "影月", "黛安娜",
        "小亚咪", "女娲", "维纳斯", "潘多拉", "莉莉丝", "薇斯佩拉", "末炎", "洛萨",
        "卡雅", "卡拉", "阿里阿德涅", "奈非利塔", "茜茜", "芙拉", "伊丽莎白",
    )
    if any(k in cn for k in female_kw):
        return True
    intro = str(bwiki_pets.get(cn, {}).get("info", {}).get("角色介绍", "") or "")
    return "她" in intro and "他" not in intro

# 敌阵真实配置（对齐 战斗回放1.json REC 0：x=列, y=横排，(0,2)为精英位）
DEFAULT_ENEMY_SPEC = [
    (0, 0, 1001, "果宝特攻·魔霸天王"),
    (1, 0, 1003, "御命龙皇·梵天"),
    (2, 0, 1005, "造化凝时·弥娅"),
    (0, 1, 1002, "幻月绽星·诺雅"),
    (1, 1, 1004, "殛灭战神·雷"),
    (0, 2, 1,    "纯白伊甸·恩德"),  # 精英位
    (1, 2, 1006, "御命龙皇·梵天"),    # 梵天开局分身
]

EXACT_ENEMY_HP: Dict[int, float] = {
    1001: 15_999_256.0,
    1002: 14_060_836.0,
    1003: 14_167_276.0,
    1004: 14_724_120.0,
    1005: 15_986_436.0,
    1006: 14_167_276.0,
}

# 敌阵低练度覆写/缺失精灵标准满练度灵初面板
SYNTHETIC_ENEMY_STATS: Dict[str, Dict[str, Any]] = {
    "果宝特攻·魔霸天王": {
        "hp": 4_000_000.0,
        "atk": 1_050_000.0,
        "def_val": 450_000.0,
        "patk": 1_050_000.0,
        "pdef": 450_000.0,
        "matk": 1_050_000.0,
        "mdef": 450_000.0,
        "crit_rate": 1.50,
        "anti_crit_rate": 1.20,
        "hit_rate": 1.20,
        "dodge_rate": 0.30,
        "pierce_rate": 0.80,
        "block_rate": 0.80,
        "enhance_point": 220.0,
        "resist_point": 264.0,
        "role": "神攻",
        "attr": "神幻",
        "speed": 1500.0,
    },
    "殛灭战神·雷": {
        "hp": 3_800_000.0,
        "atk": 1_100_000.0,
        "def_val": 450_000.0,
        "patk": 1_100_000.0,
        "pdef": 450_000.0,
        "matk": 1_100_000.0,
        "mdef": 450_000.0,
        "crit_rate": 1.80,
        "anti_crit_rate": 0.80,
        "hit_rate": 1.20,
        "dodge_rate": 0.30,
        "pierce_rate": 0.80,
        "block_rate": 0.60,
        "enhance_point": 220.0,
        "resist_point": 264.0,
        "role": "神攻",
        "attr": "神火",
        "speed": 1600.0,
    },
    "纯白伊甸·恩德": {
        "hp": 3_800_000.0,
        "atk": 1_100_000.0,
        "def_val": 450_000.0,
        "patk": 1_100_000.0,
        "pdef": 450_000.0,
        "matk": 1_100_000.0,
        "mdef": 450_000.0,
        "crit_rate": 1.80,
        "anti_crit_rate": 0.80,
        "hit_rate": 1.20,
        "dodge_rate": 0.30,
        "pierce_rate": 0.80,
        "block_rate": 0.60,
        "enhance_point": 220.0,
        "resist_point": 264.0,
        "role": "神攻",
        "attr": "神幻",
        "speed": 1600.0,
    },
}

SYNTHETIC_RACE_ID: Dict[str, int] = {
    "殛灭战神·雷": 6984,
    "果宝特攻·魔霸天王": 99001,
    "纯白伊甸·恩德": 166196,
}

TANK_GUARD_NAMES = [
    "虚构神权·奈非利塔",
    "终湮魔誓·路因加德",
    "终骸噬神·薄伽丘",
    "极睿知渊·哆啦",
    "奇迹繁森·阿瑞斯",
    "辉金龙皇·阿瑞斯",
    "湮星天翼·碎空",
    "奇迹炽煌·龙炎",
]

FOCUS_GUARD_NAMES = [
    "虚构神权·奈非利塔",
    "终湮魔誓·路因加德",
]

CORE_RESONATORS = [
    "万灵神冕·究",
    "造化凝时·弥娅",
    "创始开初·昆吾",
]

CORE_HEROES = [
    "天鹰守域·阿瑞斯",
    "御命龙皇·梵天",
    "湮星天翼·碎空",
    "极睿知渊·哆啦",
    "玄冕圣璨·无烬",
]

CONTROL_SOUL_NAMES = [
    "恒规秩序·龙尊",
    "终愿希望·夏因",
]

CORE_SYNERGY_NAMES = [
    "万灵神冕·究",
    "恒规秩序·龙尊",
    "终愿希望·夏因",
    "断界终湮·路因加德",
    "终湮魔誓·路因加德",
    "终骸噬神·薄伽丘",
    "虚构神权·奈非利塔",
    "万始归终·极",
    "时朔天神·诺亚",
    "壮志承运·青云",
    "王者龙尊",
    "天鹰守域·阿瑞斯",
    "御命龙皇·梵天",
]

SLOTS_9 = [(x, y) for y in range(3) for x in range(3)]

# 攻略组 7 人破阵阵容（对齐 战斗回放1.json REC 0 玩家 67 步通关站位）
GUIDE_LINEUP_7: List[Tuple[str, Tuple[int, int]]] = [
    ("天鹰守域·阿瑞斯", (0, 0)),
    ("万始归终·极", (1, 0)),
    ("终愿希望·夏因", (2, 0)),
    ("时朔天神·诺亚", (2, 1)),
    ("恒规秩序·龙尊", (0, 2)),
    ("壮志承运·青云", (1, 2)),
    ("万灵神冕·究", (2, 2)),
]


def build_unit(
    cname: str,
    stats: Dict[str, Any],
    *,
    uid: int,
    team_id: int,
    x: int,
    y: int,
    race_id: int = 0,
    hp_mult: float = 1.0,
    override_hp: Optional[float] = None,
    hero_boost: bool = True,
    full_stars: bool = False,
    use_swf_trial: bool = True,
) -> Unit:
    base_hp = float(stats["hp"])
    hp_max = float(override_hp) if override_hp is not None else float(round(base_hp * hp_mult))
    rp = float(stats["resist_point"]) if stats.get("resist_point") is not None else 264.0
    ep = float(stats["enhance_point"]) if stats.get("enhance_point") is not None else 220.0
    u = Unit(
        uid=uid,
        race_id=race_id,
        name=f"[灵初]{cname}",
        team_id=team_id,
        x=x,
        y=y,
        attr=str(stats.get("attr", "神无极")),
        role=str(stats.get("role", "")),
        speed=float(stats.get("speed", 1500.0)),
        fight_power=float(stats.get("hp", 4_000_000)) / 100.0,
        base_hp_max=base_hp,
        hp_max=hp_max,
        hp=hp_max,
        atk=float(stats["atk"]),
        def_val=float(stats["def_val"]),
        patk=float(stats["patk"]),
        pdef=float(stats["pdef"]),
        matk=float(stats["matk"]),
        mdef=float(stats["mdef"]),
        crit_rate=float(stats["crit_rate"]),
        anti_crit_rate=float(stats["anti_crit_rate"]),
        hit_rate=float(stats["hit_rate"]),
        dodge_rate=float(stats["dodge_rate"]),
        pierce_rate=float(stats["pierce_rate"]),
        block_rate=float(stats["block_rate"]),
        base_crit_rate=float(stats["crit_rate"]),
        base_anti_crit_rate=float(stats["anti_crit_rate"]),
        base_block_rate=float(stats["block_rate"]),
        enhance_point=ep,
        resist_point=rp,
        resist_base=rp,
        hero_atk_boost=hero_boost,
        hero_dmg_red=hero_boost,
    )
    if use_swf_trial and race_id > 0:
        swf_builds = _get_swf_trial_builds()
        rec = swf_builds.get(str(race_id))
        if rec is not None:
            s = apply_trial_build(u, rec)
            if override_hp is None:
                u.hp_max = float(round(u.base_hp_max * hp_mult))
                u.hp = u.hp_max
            u.vigour = float(s["气势"])
    if full_stars and team_id == 0:
        if "stats_swf_trial" not in u.flags:
            u.vigour = 130
            u.hp_max = float(round(u.hp_max * 1.15))
            u.hp = u.hp_max
            u.crit_rate += 0.25
            u.pierce_rate += 0.20
            u.atk_boost = min(1.50, u.atk_boost + 0.25)
        if hero_boost:
            u.atk += 50_000.0
            u.patk += 50_000.0
            u.matk += 50_000.0
            u.def_val += 50_000.0
            u.pdef += 50_000.0
            u.mdef += 50_000.0
            u.hp_max += 50_000.0
            u.hp += 50_000.0
    if race_id == 7356:
        u.vigour = 0
    return u


def resolve_race_map(pets: Dict[str, Dict[str, Any]], by_rid: Dict[str, str]) -> Dict[str, int]:
    cname_to_rid: Dict[str, int] = dict(SYNTHETIC_RACE_ID)
    for rid_str, cname in by_rid.items():
        rid = int(rid_str)
        if rid in REGISTRY and cname not in cname_to_rid:
            cname_to_rid[cname] = rid
    for cname in pets:
        if cname not in cname_to_rid:
            for rid in REGISTRY:
                if get_handler_for_unit(rid) is get_handler_for_unit(0, cname):
                    cname_to_rid[cname] = rid
                    break
    for rid_str, cname in by_rid.items():
        if cname not in cname_to_rid:
            cname_to_rid[cname] = int(rid_str)
    return cname_to_rid


def build_enemy_side(
    pets: Dict[str, Dict[str, Any]],
    cname_to_rid: Dict[str, int],
    elite_hp: float,
) -> Tuple[List[Unit], Optional[SoulState]]:
    units: List[Unit] = []
    soul: Optional[SoulState] = None
    for x, y, uid, cname in DEFAULT_ENEMY_SPEC:
        st = SYNTHETIC_ENEMY_STATS.get(cname) or pets[cname]
        rid = cname_to_rid.get(cname, 0)
        is_elite = uid == 1
        ov_hp = elite_hp if is_elite else EXACT_ENEMY_HP.get(uid)
        u = build_unit(
            cname,
            st,
            uid=uid,
            team_id=1,
            x=x,
            y=y,
            race_id=rid,
            hp_mult=4.0,
            override_hp=ov_hp,
            hero_boost=True,
        )
        u.attr = "28"  # 诺雅元素技转全队神幻
        units.append(u)
        if cname in SOUL_NAME_TO_PBID and soul is None:
            soul = SoulState(1, get_resonance_rule(SOUL_NAME_TO_PBID[cname]), owner_uid=uid)
    return units, soul


def check_hero_skill_condition(
    lineup: List[Tuple[str, Tuple[int, int]]],
    pets: Dict[str, Dict[str, Any]],
) -> Optional[str]:
    """校验队内英雄精灵是否满足完整英雄技门槛，满足则返回触发英雄名，否则返回 None。"""
    cnames = [cn for cn, _ in lineup]
    attrs = [pets[cn].get("attr", "") for cn in cnames]
    roles = [pets[cn].get("role", "") for cn in cnames]
    hero_descs, _ = _load_bwiki_hero_and_resonator_meta()

    bwiki_pets: Dict[str, Any] = {}
    bwiki_path = os.path.join(ROOT, "data", "bwiki_pets_skills.json")
    if os.path.exists(bwiki_path):
        try:
            with open(bwiki_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            bwiki_pets = raw.get("pets", raw) if isinstance(raw, dict) else {}
        except Exception:
            bwiki_pets = {}

    base_roles_set = ("神速", "神攻", "神盾", "神平衡", "神治疗")

    for cn in cnames:
        role = pets[cn].get("role", "")
        if "超级英雄" not in role and "元素英雄" not in role:
            continue
        if cn == "天鹰守域·阿瑞斯":
            ok_set = {"神草", "神水", "神火", "神无极"}
            matched = [a for a in attrs if a in ok_set]
            if len(matched) >= 4 and len(set(matched)) >= 3:
                return cn
        elif cn == "湮星天翼·碎空":
            if sum(1 for a in attrs if a in {"神幻", "神无极"}) >= 4:
                return cn
        elif cn == "御命龙皇·梵天":
            if sum(1 for a in attrs if a in {"神幻", "神无极"}) >= 5:
                return cn
        elif cn == "玄冕圣璨·无烬":
            if sum(1 for r in roles if "神平衡" in r) >= 5:
                return cn
        elif cn == "极睿知渊·哆啦":
            dream_kw = ("哆啦", "梦梦", "热血", "炼金", "爱心", "暗黑", "超能", "王者")
            if sum(1 for c in cnames if any(k in c for k in dream_kw)) >= 5:
                return cn
        else:
            hdesc = hero_descs.get(cn, "").replace("\n", " ")
            m_eff = re.search(r"技能效果：(.*)", hdesc)
            if not m_eff:
                continue
            eff = m_eff.group(1)
            if "触发" not in eff:
                # 无条件英雄技（如 苍啸八荒·天蛮王、神剑重锋·龙神）
                return cn
            cond = eff.split("触发")[0]
            ok = True

            # 1. 属性门槛：己阵使用神X、神Y精灵大于等于N位 [且包含神属性种类大于等于K种]
            m_attr = re.search(r"己阵使用((?:神[\u4e00-\u9fa5]+、?)+)精灵[大天]于等于(\d+)[位只]", cond)
            if m_attr:
                allowed = set(m_attr.group(1).split("、"))
                need_cnt = int(m_attr.group(2))
                matched = [a for a in attrs if a in allowed]
                if len(matched) < need_cnt:
                    ok = False
                m_kinds = re.search(r"包含神属性种类[大天]于等于(\d+)种", cond)
                if ok and m_kinds:
                    kinds_pool = [a for a in attrs if a.startswith("神")] if len(allowed) == 1 else matched
                    if len(set(kinds_pool)) < int(m_kinds.group(1)):
                        ok = False
            elif "神速" in cond or "神攻" in cond or "神盾" in cond or "神平衡" in cond:
                # 2. 职业门槛（支持多段且使用，如 神速>=2 且 神攻>=2、神攻>=3 且 基础职业种类>=3、神盾、神攻>=5）
                role_matches = re.findall(
                    r"((?:神速|神攻|神盾|神平衡)(?:、(?:神速|神攻|神盾|神平衡))*)精灵[大天]于等于(\d+)[位只]",
                    cond,
                )
                if not role_matches:
                    ok = False
                for r_str, n_str in role_matches:
                    allowed_r = set(r_str.split("、"))
                    cnt = sum(1 for r in roles if any(ar in r for ar in allowed_r))
                    if cnt < int(n_str):
                        ok = False
                        break
                m_rkinds = re.search(r"基础职业种类[大天]于等于(\d+)种", cond)
                if ok and m_rkinds:
                    found_base = {br for r in roles for br in base_roles_set if br in r}
                    if len(found_base) < int(m_rkinds.group(1)):
                        ok = False
            elif "灵初奇迹团队" in cond:
                m_mir = re.search(r"灵初奇迹团队精灵[大天]于等于(\d+)[位只]", cond)
                need_cnt = int(m_mir.group(1)) if m_mir else 5
                if sum(1 for c in cnames if "奇迹" in c) < need_cnt:
                    ok = False
            elif "灵初梦之队" in cond:
                m_drm = re.search(r"灵初梦之队精灵[大天]于等于(\d+)[位只]", cond)
                need_cnt = int(m_drm.group(1)) if m_drm else 5
                dream_kw = ("哆啦", "梦梦", "热血", "炼金", "爱心", "暗黑", "超能", "王者")
                if sum(1 for c in cnames if any(k in c for k in dream_kw)) < need_cnt:
                    ok = False
            elif "女性精灵" in cond:
                m_fem = re.search(r"女性精灵[大天]于等于(\d+)[位只]", cond)
                need_cnt = int(m_fem.group(1)) if m_fem else 4
                if sum(1 for c in cnames if _is_female_pet(c, bwiki_pets)) < need_cnt:
                    ok = False
            else:
                ok = False

            if ok:
                return cn
    return None


def is_strictly_valid_lineup(
    lineup: List[Tuple[str, Tuple[int, int]]],
    pets: Dict[str, Dict[str, Any]],
    lingchu_contracts: Dict[str, List[str]],
) -> bool:
    """实战合法性：严格1名通灵师（且全27位通灵师互斥） + 满足英雄技门槛 + 无重复 + 契约位合法"""
    cnames = {cn for cn, _ in lineup}
    if len(cnames) != len(lineup):
        return False
    if "万灵圣冕·究" in cnames and "万灵神冕·究" in cnames:
        return False
    if sum(1 for cn in cnames if cn in LONGZUN_AWAKENING_FP) > 2:
        return False
    if sum(1 for cn, _ in lineup if cn in ALL_LINGCHU_RESONATORS) > 1:
        return False
    if sum(1 for cn, _ in lineup if cn in SOUL_NAME_TO_PBID) != 1:
        return False
    if check_hero_skill_condition(lineup, pets) is None:
        return False
    if len(lineup) == 7:
        c_name = lineup[6][0]
        main6 = [cn for cn, _ in lineup[:6]]
        if not any(s in lingchu_contracts and c_name in lingchu_contracts[s] for s in main6):
            return False
    return True


def build_player_side(
    lineup: List[Tuple[str, Tuple[int, int]]],
    pets: Dict[str, Dict[str, Any]],
    cname_to_rid: Dict[str, int],
    *,
    full_stars: bool = False,
    bogaqiu_book: Optional[str] = None,
    use_swf_trial: bool = True,
) -> Tuple[List[Unit], Optional[SoulState]]:
    has_hero = any(
        "超级英雄" in pets[cn].get("role", "") or "元素英雄" in pets[cn].get("role", "")
        for cn, _ in lineup
    )
    active_hero = check_hero_skill_condition(lineup, pets) if full_stars else None
    team0: List[Unit] = []
    soul0: Optional[SoulState] = None
    for idx, (cname, (x, y)) in enumerate(lineup):
        uid = 101 + idx
        st = pets[cname]
        u = build_unit(
            cname,
            st,
            uid=uid,
            team_id=0,
            x=x,
            y=y,
            race_id=cname_to_rid.get(cname, 0),
            hero_boost=has_hero,
            full_stars=full_stars,
            use_swf_trial=use_swf_trial,
        )
        if idx >= 6:
            u.is_contract = True
        if active_hero == "天鹰守域·阿瑞斯":
            u.atk_boost = min(1.50, u.atk_boost + 0.30)
        elif active_hero == "湮星天翼·碎空":
            u.add_status(
                StatusInstance(
                    name="暴伤提升",
                    value=0.40,
                    tier=EffectTier.LINGCHU,
                    polarity="lingchu_pos",
                    remaining_turns=1,
                    timing_unit="big_round",
                )
            )
        if bogaqiu_book and "薄伽丘" in cname:
            u.flags.add(bogaqiu_book)
        team0.append(u)
        envoy_specs = {
            "终愿希望·夏因": ("无终轮回·正理", 6862, True),
            "终骸噬神·薄伽丘": ("万界寻观·塔梨", 7346, True),
            "恒规秩序·龙尊": ("恒规秩序·龙尊", 7356, False),
        }
        if cname in envoy_specs:
            comp_name, comp_rid, as_envoy = envoy_specs[cname]
            if comp_name in pets:
                comp = build_unit(
                    comp_name,
                    pets[comp_name],
                    uid=(190 + idx) if as_envoy else (210 + idx),
                    team_id=0,
                    x=x,
                    y=y,
                    race_id=comp_rid,
                    hero_boost=has_hero,
                    full_stars=full_stars,
                    use_swf_trial=use_swf_trial,
                )
                if as_envoy:
                    comp.is_envoy = True
                    comp.envoy_owner_uid = u.uid
                if active_hero == "天鹰守域·阿瑞斯":
                    comp.atk_boost = min(1.50, comp.atk_boost + 0.30)
                # The spirit enters before its body in the official cts roster.
                if comp_rid == 7356:
                    team0.insert(len(team0) - 1, comp)
                else:
                    team0.append(comp)
        if cname in SOUL_NAME_TO_PBID and soul0 is None:
            soul0 = SoulState(0, get_resonance_rule(SOUL_NAME_TO_PBID[cname]), owner_uid=uid)
    return team0, soul0


def evaluate_lineup(
    lineup: List[Tuple[str, Tuple[int, int]]],
    pets: Dict[str, Dict[str, Any]],
    cname_to_rid: Dict[str, int],
    elite_hp: float,
    seeds: List[int],
    *,
    full_stars: bool = False,
) -> Tuple[float, float, float, float]:
    """返回 (胜率, 平均敌方剩余总血量, 平均己方存活数, 平均回合数)"""
    ch = make_screenshot_transform_challenge()
    wins = 0
    sum_enemy_hp = 0.0
    sum_alive0 = 0.0
    sum_rounds = 0.0

    for sd in seeds:
        team0, soul0 = build_player_side(lineup, pets, cname_to_rid, full_stars=full_stars)
        team1, soul1 = build_enemy_side(pets, cname_to_rid, elite_hp)
        eng = BattleEngine(
            team0, team1, soul0, soul1,
            rng=random.Random(sd),
            challenge=ch,
        )
        log = eng.run()
        if log.winner == 0:
            wins += 1
        rem_hp = sum(max(0.0, u.hp) for u in eng.sides[1].units if u.alive)
        sum_enemy_hp += rem_hp
        sum_alive0 += len(eng.sides[0].alive_units())
        sum_rounds += log.big_rounds_played

    n = float(len(seeds))
    return wins / n, sum_enemy_hp / n, sum_alive0 / n, sum_rounds / n


def run_debug_diagnosis(
    lineup: List[Tuple[str, Tuple[int, int]]],
    pets: Dict[str, Dict[str, Any]],
    cname_to_rid: Dict[str, int],
    elite_hp: float,
    seed: int = 100,
    *,
    full_stars: bool = False,
) -> None:
    """对单场指定种子运行战局并输出逐大回合诊断信息"""
    ch = make_screenshot_transform_challenge()
    team0, soul0 = build_player_side(lineup, pets, cname_to_rid, full_stars=full_stars)
    team1, soul1 = build_enemy_side(pets, cname_to_rid, elite_hp)
    eng = BattleEngine(team0, team1, soul0, soul1, rng=random.Random(seed), challenge=ch)
    log = eng.run()

    elite = next(u for u in eng.sides[1].units if u.is_elite)
    non_elites = [u for u in eng.sides[1].units if not u.is_elite]
    alive_non_elites = [u for u in non_elites if u.alive]
    non_elite_hp = sum(max(0.0, u.hp) for u in alive_non_elites)

    # 统计每个大回合末的快照：利用 StepEvent 追踪精英连携次数与各大回合出手情况
    combo_events = 0
    for ev in log.steps:
        if ev.team_id == 1 and ev.actor_uid == 1 and not ev.fbs:
            combo_events += 1

    reason = (
        "己方通关"
        if log.winner == 0
        else ("己方团灭" if len(eng.sides[0].alive_units()) == 0 else "满3回合超时判负")
    )
    trans_name = "无"
    if elite.transformed_from is not None:
        trans_u = next((u for u in eng.sides[0].units if u.race_id == elite.transformed_from), None)
        trans_name = f"{trans_u.name}(rid={elite.transformed_from}, 职业={elite.role})" if trans_u else str(elite.transformed_from)

    print(f"=== 战局诊断 (seed={seed}) ===")
    print(f"结果: {reason} | 实际大回合={log.big_rounds_played} | 总步数={len(log.steps)}")
    print(
        f"终局状态: 精英剩血={max(0.0, elite.hp):,.0f}/{elite.hp_max:,.0f} | "
        f"敌方非精英存活={len(alive_non_elites)}/{len(non_elites)} (剩血={non_elite_hp:,.0f}) | "
        f"己方存活={len(eng.sides[0].alive_units())}/{len(eng.sides[0].units)}"
    )
    print(f"精英非首轮出手次数(含末位3回合与连携)={combo_events} | 精英最终变身={trans_name}")

    for br in range(1, log.big_rounds_played + 1):
        br_steps = [s for s in log.steps if s.big_round == br]
        p0_casts = sum(1 for s in br_steps if s.team_id == 0)
        p1_casts = sum(1 for s in br_steps if s.team_id == 1)
        elite_casts = sum(1 for s in br_steps if s.team_id == 1 and s.actor_uid == 1)
        dmg_to_elite = sum(
            h.to_hp for s in br_steps if s.team_id == 0 for h in s.hits if h.target == elite.name
        )
        dmg_to_player = sum(
            h.to_hp for s in br_steps if s.team_id == 1 for h in s.hits
        )
        print(
            f"  [大回合 {br}] 己方出手={p0_casts}次 | 敌方出手={p1_casts}次(含精英={elite_casts}次) | "
            f"对精英总伤={dmg_to_elite:,.0f} | 精英/敌方对我方总伤={dmg_to_player:,.0f}"
        )


def assign_heuristic_slots(
    chosen: List[str],
    pets: Dict[str, Dict[str, Any]],
    rng: random.Random,
    *,
    last_actor_speed_bias: bool = True,
    elite_row_bias: bool = True,
) -> List[Tuple[str, Tuple[int, int]]]:
    """
    站位启发：
    - 全体集中/护盾坦优先站前手位（小 y 靠前 x=0/1），保证在精英 3 轮末位回合前开出全体集中与灵盾；
    - 开启 elite_row_bias 时，敌方精英在 y=2，优先确保 y=2 至少分配 2~3 格，并把核心输出/通灵师优先放入 y=2 直击精英；
    - 若开启 last_actor_speed_bias，尽量把神速/低伤害辅助或高抗暴坦放到末位降低精英变身收益。
    """
    if elite_row_bias:
        row2 = [(x, 2) for x in range(3)]
        other_rows = [xy for xy in SLOTS_9 if xy[1] != 2]
        n_r2 = rng.choice((2, 3))
        slots = rng.sample(row2, n_r2) + rng.sample(other_rows, 6 - n_r2)
    else:
        slots = rng.sample(SLOTS_9, 6)

    if elite_row_bias:
        row2_slots = sorted([xy for xy in slots if xy[1] == 2], key=lambda xy: xy[0])
        front_slots = sorted([xy for xy in slots if xy[1] != 2], key=lambda xy: (xy[1], xy[0]))

        elite_strikers = {"万灵神冕·究", "恒规秩序·龙尊", "断界终湮·路因加德"}

        def striker_score(cn: str) -> Tuple[int, float]:
            if cn in elite_strikers:
                return (0, -pets[cn]["atk"])
            if cn in FOCUS_GUARD_NAMES or cn in TANK_GUARD_NAMES:
                return (3, -pets[cn]["atk"])
            return (1, -pets[cn]["atk"])

        by_strike = sorted(chosen, key=striker_score)
        row2_units = by_strike[: len(row2_slots)]
        rem_units = by_strike[len(row2_slots) :]

        def front_sort_key(cn: str) -> Tuple[int, float]:
            if cn in FOCUS_GUARD_NAMES:
                return (0, -pets[cn]["hp"])
            if cn in TANK_GUARD_NAMES:
                return (1, -pets[cn]["anti_crit_rate"])
            role = pets[cn].get("role", "")
            if last_actor_speed_bias and ("神速" in role or "神盾" in role):
                return (3, pets[cn]["atk"])
            return (2, -pets[cn]["atk"])

        rem_ordered = sorted(rem_units, key=front_sort_key)
        return list(zip(rem_ordered, front_slots)) + list(zip(row2_units, row2_slots))

    slots.sort(key=lambda xy: (xy[1], xy[0]))  # 按行动顺序从先到后

    def sort_key(cn: str) -> Tuple[int, float]:
        if cn in FOCUS_GUARD_NAMES:
            return (0, -pets[cn]["hp"])
        if cn in TANK_GUARD_NAMES:
            return (1, -pets[cn]["anti_crit_rate"])
        role = pets[cn].get("role", "")
        if last_actor_speed_bias and ("神速" in role or "神盾" in role):
            return (3, pets[cn]["atk"])
        return (2, -pets[cn]["atk"])

    ordered = sorted(chosen, key=sort_key)
    return list(zip(ordered, slots))


def format_grid(
    lineup: List[Tuple[str, Tuple[int, int]]],
    pets: Dict[str, Dict[str, Any]],
    *,
    mirror_left: bool = False,
) -> str:
    grid = {(x, y): "—" for x, y in SLOTS_9}
    for cname, (x, y) in lineup:
        short = cname.split("·")[-1]
        role = ""
        for r in ("神攻", "神盾", "神速", "神平衡"):
            if r in pets[cname].get("role", ""):
                role = r[1]
                break
        grid[(x, y)] = f"{short}({role})"
    col_order = range(2, -1, -1) if mirror_left else range(3)
    lines = []
    for y in range(3):
        lines.append("    " + " | ".join(f"{grid[(x, y)]:^12s}" for x in col_order))
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elite-hp", type=float, default=225_050_000.0, help="精英血量上限(战报实测2.2505亿)")
    ap.add_argument("--samples", type=int, default=500, help="初筛随机阵容数")
    ap.add_argument("--debug", action="store_true", help="打印 Top 1 阵容的逐大回合战局诊断")
    ap.add_argument("--full-stars", action="store_true", help="开启我方满配星神(气吞山河130气+星神面板)与英雄光环")
    ap.add_argument("--test-guide", action="store_true", help="仅实测攻略组 7 人阵容并退出")
    args = ap.parse_args()

    t0 = time.time()
    db = load_pet_stats()
    pets = db["pets"]
    cname_to_rid = resolve_race_map(pets, db["by_race_id"])

    if args.test_guide:
        mc_seeds = list(range(100, 120))
        wr, rem_hp, a0, rds = evaluate_lineup(
            GUIDE_LINEUP_7, pets, cname_to_rid, args.elite_hp, mc_seeds, full_stars=args.full_stars
        )
        print(f"=== 攻略组 7 人阵实测 (elite_hp={args.elite_hp:,.0f}, full_stars={args.full_stars}) ===")
        print(f"3回合胜率={wr*100:.1f}% | 敌阵平均剩血={rem_hp:,.0f} | 己方平均存活={a0:.1f}/7 | 平均大回合={rds:.2f}")
        print(format_grid(GUIDE_LINEUP_7, pets))
        if args.debug:
            run_debug_diagnosis(GUIDE_LINEUP_7, pets, cname_to_rid, args.elite_hp, seed=100, full_stars=args.full_stars)
        return

    pool = [
        cn for cn, st in pets.items()
        if not st.get("is_low_build") and get_handler_for_unit(0, cn) is not DEFAULT_HANDLER
    ]
    pool_set = set(pool)
    summon_path = os.path.join(ROOT, "data", "bwiki_summon_contracts.json")
    raw_contracts: Dict[str, List[str]] = {}
    if os.path.exists(summon_path):
        with open(summon_path, "r", encoding="utf-8") as sf:
            raw_contracts = json.load(sf).get("lingchu_contracts", {})
    raw_contracts.setdefault("断界终湮·路因加德", []).append("终湮魔誓·路因加德")
    lingchu_contracts: Dict[str, List[str]] = {
        s: [c for c in cs if c in pool_set]
        for s, cs in raw_contracts.items()
        if s in pool_set and any(c in pool_set for c in cs)
    }
    summoners_avail = list(lingchu_contracts.keys())

    resonators = [cn for cn in pool if cn in SOUL_NAME_TO_PBID]
    non_resonators = [cn for cn in pool if cn not in ALL_LINGCHU_RESONATORS]
    heroes = [
        cn for cn in pool
        if "超级英雄" in pets[cn].get("role", "") or "元素英雄" in pets[cn].get("role", "")
    ]
    tanks_avail = [cn for cn in TANK_GUARD_NAMES if cn in non_resonators]
    focus_avail = [cn for cn in FOCUS_GUARD_NAMES if cn in non_resonators]
    high_anti_crit = [cn for cn in non_resonators if pets[cn]["anti_crit_rate"] >= 1.8]
    burst_dps = [cn for cn in sorted(non_resonators, key=lambda c: -pets[c]["atk"])[:14]]
    core_res_avail = [cn for cn in CORE_RESONATORS if cn in resonators] or resonators
    core_hero_avail = [cn for cn in CORE_HEROES if cn in heroes and cn not in ALL_LINGCHU_RESONATORS]
    ctrl_avail = [cn for cn in CONTROL_SOUL_NAMES if cn in non_resonators]
    synergy_avail = [cn for cn in CORE_SYNERGY_NAMES if cn in non_resonators]

    rng = random.Random(20261129)
    candidates: List[List[Tuple[str, Tuple[int, int]]]] = []

    def build_valid_candidate(idx_sample: int) -> Optional[List[Tuple[str, Tuple[int, int]]]]:
        for _retry in range(12):
            chosen: List[str] = []
            mode = idx_sample % 4

            def add_unique(c: str) -> None:
                if c not in chosen and len(chosen) < 6:
                    # 严格保证通灵师唯一（含全部27位灵初通灵师互斥）
                    if c in ALL_LINGCHU_RESONATORS and any(x in ALL_LINGCHU_RESONATORS for x in chosen):
                        return
                    chosen.append(c)

            if rng.random() < 0.75 and core_res_avail:
                res_pick = rng.choice(core_res_avail)
            else:
                res_pick = rng.choice(resonators)
            add_unique(res_pick)

            hero_candidates = [h for h in heroes if h not in ALL_LINGCHU_RESONATORS] or heroes
            if rng.random() < 0.75 and core_hero_avail:
                hero_pick = rng.choice(core_hero_avail)
            else:
                hero_pick = rng.choice(hero_candidates)
            add_unique(hero_pick)

            # 超过一半样本尝试纳入合法灵初召唤师
            if summoners_avail and idx_sample % 2 == 0:
                s_cands = [s for s in summoners_avail if s not in ALL_LINGCHU_RESONATORS or s == res_pick]
                if s_cands:
                    add_unique(rng.choice(s_cands))

            # 按英雄技门槛定向筛选辅助/输出队友
            if hero_pick == "御命龙皇·梵天":
                pref_pool = [c for c in non_resonators if pets[c].get("attr") in {"神幻", "神无极"}]
            elif hero_pick == "湮星天翼·碎空":
                pref_pool = [c for c in non_resonators if pets[c].get("attr") in {"神幻", "神无极"}]
            elif hero_pick == "天鹰守域·阿瑞斯":
                pref_pool = [c for c in non_resonators if pets[c].get("attr") in {"神草", "神水", "神火", "神无极"}]
            elif hero_pick == "玄冕圣璨·无烬":
                pref_pool = [c for c in non_resonators if "神平衡" in pets[c].get("role", "")]
            else:
                pref_pool = non_resonators

            pref_set = set(pref_pool)
            pref_synergy = [c for c in synergy_avail if c in pref_set]
            pref_burst = [c for c in burst_dps if c in pref_set]

            if mode == 0:
                # 控魂速推阵：1~2 位控魂核 + 符合门槛的核心协同与高攻输出
                if ctrl_avail:
                    k_ctrl = rng.randint(1, min(2, len(ctrl_avail)))
                    for ct in rng.sample(ctrl_avail, k_ctrl):
                        add_unique(ct)
                mix_pool = list(dict.fromkeys(pref_synergy + pref_burst)) or pref_pool
                for d in rng.sample(mix_pool, min(4, len(mix_pool))):
                    add_unique(d)
            elif mode == 1:
                # 控魂 + 保命集中阵
                if ctrl_avail:
                    add_unique(rng.choice(ctrl_avail))
                guard_pool = list(dict.fromkeys(focus_avail + tanks_avail))
                if guard_pool:
                    add_unique(rng.choice(guard_pool))
                for d in rng.sample(pref_pool, min(4, len(pref_pool))):
                    add_unique(d)
            elif mode == 2:
                # 双坦抗暴消耗阵
                tank_mix = list(dict.fromkeys(tanks_avail + high_anti_crit))
                if tank_mix:
                    for ac in rng.sample(tank_mix, min(2, len(tank_mix))):
                        add_unique(ac)
                for d in rng.sample(pref_pool, min(4, len(pref_pool))):
                    add_unique(d)
            else:
                # mode == 3: 全量 171 灵初自由探索
                for d in rng.sample(pref_pool, min(4, len(pref_pool))):
                    add_unique(d)

            while len(chosen) < 6 and pref_pool:
                add_unique(rng.choice(pref_pool))
            while len(chosen) < 6:
                add_unique(rng.choice(non_resonators))

            lu = assign_heuristic_slots(
                chosen,
                pets,
                rng,
                last_actor_speed_bias=(idx_sample % 2 == 0),
                elite_row_bias=(mode != 3),
            )
            contract_opts = [
                c for s in chosen if s in lingchu_contracts
                for c in lingchu_contracts[s]
                if c not in chosen and (c not in ALL_LINGCHU_RESONATORS)
            ]
            if contract_opts:
                used_slots = {xy for _, xy in lu}
                free_slots = [xy for xy in SLOTS_9 if xy not in used_slots]
                if free_slots:
                    lu.append((rng.choice(contract_opts), rng.choice(free_slots)))

            if is_strictly_valid_lineup(lu, pets, lingchu_contracts):
                return lu
        return None

    for i in range(args.samples):
        cand = build_valid_candidate(i)
        if cand is not None:
            candidates.append(cand)

    # 第一阶段：单种子快筛
    scored: List[Tuple[Tuple[float, float, float], List[Tuple[str, Tuple[int, int]]]]] = []
    for lu in candidates:
        wr, rem_hp, a0, _ = evaluate_lineup(lu, pets, cname_to_rid, args.elite_hp, [42], full_stars=args.full_stars)
        scored.append(((wr, -rem_hp, a0), lu))

    scored.sort(key=lambda x: x[0], reverse=True)
    top20 = [lu for _, lu in scored[:20]]

    # 第二阶段：20 种子蒙特卡洛复测
    mc_seeds = list(range(100, 120))
    final_list = []
    for lu in top20:
        wr, rem_hp, a0, rds = evaluate_lineup(lu, pets, cname_to_rid, args.elite_hp, mc_seeds, full_stars=args.full_stars)
        final_list.append(((wr, -rem_hp, a0), wr, rem_hp, a0, rds, lu))

    final_list.sort(key=lambda x: x[0], reverse=True)

    # 第三阶段：Top 3 爬山精调（全员站位交换 + 严格合法单人替换）
    core_refine = [cn for cn in (CONTROL_SOUL_NAMES + CORE_SYNERGY_NAMES) if cn in pool_set]
    refine_pool = list(dict.fromkeys(core_refine + tanks_avail + burst_dps + resonators + heroes + summoners_avail))
    for idx in range(min(3, len(final_list))):
        best_key, best_wr, best_hp, best_a0, best_rds, best_lu = final_list[idx]
        best_lu = list(best_lu)
        n_units = len(best_lu)

        # 3a. 站位两两交换
        for i in range(n_units):
            for j in range(i + 1, n_units):
                trial = list(best_lu)
                trial[i] = (best_lu[i][0], best_lu[j][1])
                trial[j] = (best_lu[j][0], best_lu[i][1])
                wr, rem_hp, a0, rds = evaluate_lineup(trial, pets, cname_to_rid, args.elite_hp, mc_seeds, full_stars=args.full_stars)
                k = (wr, -rem_hp, a0)
                if k > best_key:
                    best_key, best_wr, best_hp, best_a0, best_rds, best_lu = k, wr, rem_hp, a0, rds, trial

        # 3b. 主阵 6 人严格合法单人替换
        for pos in range(min(6, n_units)):
            used = {cn for k_i, (cn, _) in enumerate(best_lu) if k_i != pos}
            slot_xy = best_lu[pos][1]
            for cand_cn in refine_pool:
                if cand_cn in used:
                    continue
                trial = list(best_lu)
                trial[pos] = (cand_cn, slot_xy)
                if not is_strictly_valid_lineup(trial, pets, lingchu_contracts):
                    continue
                wr, rem_hp, a0, rds = evaluate_lineup(trial, pets, cname_to_rid, args.elite_hp, mc_seeds, full_stars=args.full_stars)
                k = (wr, -rem_hp, a0)
                if k > best_key:
                    best_key, best_wr, best_hp, best_a0, best_rds, best_lu = k, wr, rem_hp, a0, rds, trial

        final_list[idx] = (best_key, best_wr, best_hp, best_a0, best_rds, best_lu)

    final_list.sort(key=lambda x: x[0], reverse=True)

    elapsed = time.time() - t0
    print(f"=== 挑战关自动配阵完成 (耗时 {elapsed:.2f}s | 严格合法样本 {len(candidates)} 组 + Top20×20局复测 + Top3爬山精调) ===")
    print(
        "敌阵配置: 1号魔霸天王 | 2号幻月绽星·诺雅 | 3号[精英]纯白伊甸·恩德"
        f"(HP={args.elite_hp:,.0f}, 双攻125万, 单回合承伤上限4500万) | 4号御命龙皇·梵天 | 5号殛灭战神·雷 | 7号造化凝时·弥娅\n"
    )

    for rank, (_k, wr, rem_hp, a0, rds, lu) in enumerate(final_list[:3], 1):
        contract_cn = lu[6][0] if len(lu) == 7 else None
        soul_cn = next((cn for cn, _ in lu if cn in SOUL_NAME_TO_PBID), "无")
        hero_cn = check_hero_skill_condition(lu, pets) or "无"
        names = [
            f"{cn}(契约召唤)" if cn == contract_cn else cn
            for cn, _ in sorted(lu, key=lambda it: (it[1][1], it[1][0]))
        ]
        print(f"【推荐阵容 #{rank}】({len(lu)}人出战) 3回合胜率={wr*100:.1f}% | 敌阵平均剩血={rem_hp:,.0f} | 己方平均存活={a0:.1f}只 | 平均大回合={rds:.2f}")
        print(f"  激活通灵师: {soul_cn} | 激活英雄技: {hero_cn}(已满足完整技能门槛)")
        print(f"  成员(按行动序): {' → '.join(names)}")
        print("  九宫格站位(左前→右后):")
        print(format_grid(lu, pets))
        print()

    if args.debug and final_list:
        run_debug_diagnosis(final_list[0][5], pets, cname_to_rid, args.elite_hp, seed=100, full_stars=args.full_stars)


if __name__ == "__main__":
    main()

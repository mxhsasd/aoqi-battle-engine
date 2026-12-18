from __future__ import annotations

import csv
import json
import os
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .challenge import (
    ChallengeRule,
    DEFAULT_ELITE_ATK,
    SHURE_ELITE_ATK,
    SHURE_ELITE_PIERCE_RATE,
    make_screenshot_transform_challenge,
    make_standard_elite_challenge,
)
from .models import Unit
from .buff_catalog import parse_initial_buff_ids as _parse_initial_buff_ids
from .soul import SoulState, get_resonance_rule

from .config import data_path
SKILL_TEXT_PATH = data_path("skill_text_path", "data/skill_text.json")
PET_STATS_PATH = data_path("pet_stats_path", "data/pet_stats_lingchu169.json")
CLIENT_RACE_STATS_PATH = data_path("client_race_stats_path", "data/client_tables/01_精灵种族值.csv")
CLIENT_SKIN_CONFIG_PATH = data_path("client_skin_config_path", "data/client_tables/14_皮肤配置表.csv")
CLIENT_IDENTITY_LINKS_PATH = data_path("client_identity_links_path", "data/client_tables/16_同源外观派生关系.csv")
BWIKI_SKILLS_PATH = data_path("bwiki_skills_path", "data/bwiki_pets_skills.json")
_SKILL_CACHE: Optional[Dict[str, Dict[str, Any]]] = None
_PET_STATS_CACHE: Optional[Dict[str, Any]] = None
_TRIAL_STATS_CACHE: Optional[Dict[str, Any]] = None
_CLIENT_RACE_STATS_CACHE: Optional[Dict[str, Dict[str, Any]]] = None
_CLIENT_SKIN_PARENT_CACHE: Optional[Dict[str, str]] = None
_CLIENT_SKIN_AMBIGUOUS_IDS: set[str] = set()
_CLIENT_SKIN_NAME_PARENTS_CACHE: Optional[Dict[str, tuple[str, ...]]] = None
_MAX_FP_CACHE: Optional[Dict[str, float]] = None

# Medians from the 154 canonical panels with nonzero values in each race column.
_RACE_STAT_MULTIPLIERS = {
    "hp": 20.156755893172217,
    "atk": 44.21529572510504,
    "def_val": 42.955624980649134,
    "speed": 1.0772190100402392,
}

_LEI_FALLBACK_STATS: Dict[str, Any] = {
    "role": "神攻",
    "hp": 3_212_526.0,
    "atk": 1_220_000.0,
    "patk": 1_220_000.0,
    "matk": 250_000.0,
    "def_val": 390_000.0,
    "pdef": 390_000.0,
    "mdef": 390_000.0,
    "speed": 1200.0,
    "crit_rate": 0.45,
    "anti_crit_rate": 0.05,
    "block_rate": 0.10,
    "hit_rate": 0.20,
    "dodge_rate": 0.05,
    "pierce_rate": 0.20,
    "enhance_point": 400.0,
    "resist_point": 264.0,
    "is_low_build": False,
}


def _norm_pet_name(name: str) -> str:
    return re.sub(r"^\[[^\]]+\]", "", (name or "").strip()).strip()


def load_pet_stats() -> Dict[str, Any]:
    global _PET_STATS_CACHE
    if _PET_STATS_CACHE is None:
        if os.path.exists(PET_STATS_PATH):
            with open(PET_STATS_PATH, "r", encoding="utf-8") as f:
                _PET_STATS_CACHE = json.load(f)
        else:
            _PET_STATS_CACHE = {"pets": {}, "by_race_id": {}, "alias_to_canonical": {}}
        override = data_path("stats_override_path", "data/pet_stats_overrides.json")
        if override.exists():
            extra = json.loads(override.read_text(encoding="utf-8-sig"))
            for key in ("pets", "by_race_id", "alias_to_canonical"):
                _PET_STATS_CACHE.setdefault(key, {}).update(extra.get(key, {}))
    return _PET_STATS_CACHE


def load_trial_stats() -> Dict[str, Any]:
    global _TRIAL_STATS_CACHE
    if _TRIAL_STATS_CACHE is None:
        trial_path = data_path("trial_all_lingchu_path", "data/trial_all_lingchu_components.json")
        if trial_path.exists():
            _TRIAL_STATS_CACHE = json.loads(trial_path.read_text(encoding="utf-8"))
        else:
            _TRIAL_STATS_CACHE = {}
    return _TRIAL_STATS_CACHE


def load_client_race_stats() -> Dict[str, Dict[str, Any]]:
    """Load and cache official race rows by race ID and normalized name."""
    global _CLIENT_RACE_STATS_CACHE
    if _CLIENT_RACE_STATS_CACHE is None:
        by_race_id: Dict[str, Any] = {}
        by_name: Dict[str, Any] = {}
        try:
            with open(CLIENT_RACE_STATS_PATH, "r", encoding="utf-8-sig", newline="") as stream:
                for row in csv.DictReader(stream):
                    race_id = str(row.get("种族ID", "")).strip()
                    name = _norm_pet_name(row.get("名称", ""))
                    if race_id:
                        by_race_id[race_id] = row
                    if name:
                        by_name[name] = row
        except FileNotFoundError:
            pass
        _CLIENT_RACE_STATS_CACHE = {"by_race_id": by_race_id, "by_name": by_name}
    return _CLIENT_RACE_STATS_CACHE


def lookup_client_race_record(race_id: int, name: str = "") -> Optional[Dict[str, Any]]:
    """Resolve an official race identity by ID, then by normalized official name."""
    rows = load_client_race_stats()
    row = rows["by_race_id"].get(str(race_id))
    return row or rows["by_name"].get(_norm_pet_name(name))


def load_client_skin_parents() -> Dict[str, str]:
    """Load official skin and workbook-verified same-source parent links."""
    global _CLIENT_SKIN_PARENT_CACHE, _CLIENT_SKIN_AMBIGUOUS_IDS, _CLIENT_SKIN_NAME_PARENTS_CACHE
    if _CLIENT_SKIN_PARENT_CACHE is None:
        candidates: Dict[str, set[str]] = {}
        name_parents: Dict[str, set[str]] = {}
        try:
            with open(CLIENT_SKIN_CONFIG_PATH, "r", encoding="utf-8-sig", newline="") as stream:
                for row in csv.DictReader(stream):
                    try:
                        configs = json.loads(row.get("availablePets") or "[]")
                    except (TypeError, json.JSONDecodeError):
                        continue
                    if not isinstance(configs, list):
                        continue
                    for config in configs:
                        if not isinstance(config, dict):
                            continue
                        race_id = str(config.get("raceId", "")).strip()
                        parent_id = str(config.get("raceIdNeed", "")).strip()
                        if race_id and parent_id and parent_id != "0":
                            candidates.setdefault(race_id, set()).add(parent_id)
                            skin_name = _norm_pet_name(row.get("name", ""))
                            if skin_name:
                                name_parents.setdefault(skin_name, set()).add(parent_id)
        except FileNotFoundError:
            pass
        try:
            with open(CLIENT_IDENTITY_LINKS_PATH, "r", encoding="utf-8-sig", newline="") as stream:
                for row in csv.DictReader(stream):
                    race_id = str(row.get("race_id", "")).strip()
                    parent_id = str(row.get("parent_race_id", "")).strip()
                    if race_id and parent_id and parent_id != "0":
                        candidates.setdefault(race_id, set()).add(parent_id)
        except FileNotFoundError:
            pass
        _CLIENT_SKIN_PARENT_CACHE = {
            race_id: next(iter(parent_ids))
            for race_id, parent_ids in candidates.items()
            if len(parent_ids) == 1
        }
        _CLIENT_SKIN_AMBIGUOUS_IDS = {
            race_id for race_id, parent_ids in candidates.items() if len(parent_ids) > 1
        }
        _CLIENT_SKIN_NAME_PARENTS_CACHE = {
            name: tuple(sorted(parent_ids)) for name, parent_ids in name_parents.items()
        }
    return _CLIENT_SKIN_PARENT_CACHE


_NON_SKIN_DERIVED_IDS: Optional[frozenset[int]] = None


def load_client_non_skin_derived_ids() -> frozenset[int]:
    """16_同源外观派生关系.csv 中 identity != "皮肤" 的派生子种族ID集合。

    这些是“旧版、召唤或其他派生”，机制与本体不同，禁止自动并入本体 handler。
    """
    global _NON_SKIN_DERIVED_IDS
    if _NON_SKIN_DERIVED_IDS is None:
        ids: set[int] = set()
        try:
            with open(CLIENT_IDENTITY_LINKS_PATH, "r", encoding="utf-8-sig", newline="") as stream:
                for row in csv.DictReader(stream):
                    if str(row.get("identity", "")).strip() == "皮肤":
                        continue
                    rid = str(row.get("race_id", "")).strip()
                    if rid.isdigit():
                        ids.add(int(rid))
        except FileNotFoundError:
            pass
        _NON_SKIN_DERIVED_IDS = frozenset(ids)
    return _NON_SKIN_DERIVED_IDS


def lookup_client_skin_parents_by_name(name: str) -> tuple[int, ...]:
    load_client_skin_parents()
    parent_ids = (_CLIENT_SKIN_NAME_PARENTS_CACHE or {}).get(_norm_pet_name(name), ())
    return tuple(int(parent_id) for parent_id in parent_ids if parent_id.isdigit())


def lookup_client_skin_parent(race_id: int, name: str = "") -> Optional[int]:
    parents = load_client_skin_parents()
    race_id_key = str(race_id)
    if race_id_key in _CLIENT_SKIN_AMBIGUOUS_IDS:
        return None
    parent_id = parents.get(race_id_key)
    if parent_id and parent_id.isdigit():
        return int(parent_id)
    candidates = lookup_client_skin_parents_by_name(name) if name else ()
    return candidates[0] if len(candidates) == 1 else None


def lookup_client_skin_ancestors(race_id: int, name: str = "") -> tuple[int, ...]:
    """Return the verified raceIdNeed chain, stopping at missing or ambiguous links."""
    parents = load_client_skin_parents()
    current = lookup_client_skin_parent(race_id, name)
    ancestors = []
    seen = {str(race_id)}
    while current is not None and str(current) not in seen:
        ancestors.append(current)
        seen.add(str(current))
        if str(current) in _CLIENT_SKIN_AMBIGUOUS_IDS:
            break
        parent = parents.get(str(current))
        current = int(parent) if parent and parent.isdigit() else None
    return tuple(ancestors)


def _client_race_panel(race_id: int, name: str) -> Optional[Dict[str, Any]]:
    rows = load_client_race_stats()
    row = rows["by_race_id"].get(str(race_id)) or rows["by_name"].get(_norm_pet_name(name))
    if row is None:
        return None

    def scaled(column: str, multiplier: float) -> float:
        return float(row.get(column) or 0.0) * multiplier

    def scaled_channel(special_column: str, base_column: str, multiplier: float) -> float:
        value = float(row.get(special_column) or 0.0)
        if value <= 0:
            value = float(row.get(base_column) or 0.0)
        return value * multiplier

    patk = scaled_channel("超物攻种族", "物攻种族", _RACE_STAT_MULTIPLIERS["atk"])
    matk = scaled_channel("超魔攻种族", "魔攻种族", _RACE_STAT_MULTIPLIERS["atk"])
    pdef = scaled_channel("超物防种族", "物防种族", _RACE_STAT_MULTIPLIERS["def_val"])
    mdef = scaled_channel("超魔防种族", "魔防种族", _RACE_STAT_MULTIPLIERS["def_val"])
    hp = scaled("生命种族", _RACE_STAT_MULTIPLIERS["hp"])
    speed = scaled("速度种族", _RACE_STAT_MULTIPLIERS["speed"])
    if not any((hp, patk, matk, pdef, mdef, speed)):
        return None
    return {
        "canonical_name": _norm_pet_name(row.get("名称", name)),
        "raw_name": row.get("名称", name),
        "role": "",
        "hp": hp,
        "patk": patk,
        "pdef": pdef,
        "matk": matk,
        "mdef": mdef,
        "atk": max(patk, matk),
        "def_val": max(pdef, mdef),
        "speed": speed,
        "crit_rate": float(row.get("暴击率") or 0.0),
        "anti_crit_rate": float(row.get("防暴率") or 0.0),
        "hit_rate": float(row.get("命中率") or 0.0),
        "dodge_rate": float(row.get("闪避率") or 0.0),
        "pierce_rate": float(row.get("破击率") or 0.0),
        "block_rate": float(row.get("格挡率") or 0.0),
        "is_low_build": False,
        "source": "official_race_table",
    }


def _has_client_combat_panel(row: Dict[str, Any]) -> bool:
    columns = (
        "生命种族", "物攻种族", "魔攻种族", "超攻种族", "物防种族", "魔防种族",
        "超防种族", "超物攻种族", "超魔攻种族", "超物防种族", "超魔防种族", "速度种族",
    )
    return any(float(row.get(column) or 0.0) > 0 for column in columns)


def lookup_pet_stats(race_id: int, name: str) -> Optional[Dict[str, Any]]:
    """Look up a panel without allowing shared-skill IDs to override official identity."""
    db = load_pet_stats()
    pets = db.get("pets", {})
    by_rid = db.get("by_race_id", {})
    aliases = db.get("alias_to_canonical", {})

    official = lookup_client_race_record(race_id, name)
    if official:
        official_name = _norm_pet_name(official.get("名称", ""))
        if official_name in pets:
            return pets[official_name]
        has_race_id_record = str(race_id) in load_client_race_stats()["by_race_id"]
        parent_ids = lookup_client_skin_ancestors(
            int(official["种族ID"]), "" if has_race_id_record else official_name
        )
        for candidate_id in parent_ids:
            parent = lookup_client_race_record(candidate_id)
            parent_name = _norm_pet_name(parent.get("名称", "")) if parent else ""
            if parent_name in pets:
                return pets[parent_name]
        if not _has_client_combat_panel(official):
            legacy_alias = aliases.get(official_name)
            if legacy_alias in pets:
                return pets[legacy_alias]
        if not parent_ids and not has_race_id_record and name:
            named_parents = lookup_client_skin_parents_by_name(name)
            for candidate_id in named_parents:
                parent = lookup_client_race_record(candidate_id)
                parent_name = _norm_pet_name(parent.get("名称", "")) if parent else ""
                if parent_name in pets:
                    return pets[parent_name]
        # A shared skill ID can put an unrelated panel canonical on this race ID.
        # Official identities without a verified panel continue to trial/race fallback.
    else:
        cname = by_rid.get(str(race_id))
        if cname and cname in pets:
            return pets[cname]

    n = _norm_pet_name(name)
    if n in pets and not official:
        return pets[n]

    cname2 = aliases.get(n)
    if cname2 and cname2 in pets and not official:
        return pets[cname2]

    skin_fallback = {
        6984: "殛灭战神·雷", 6985: "殛灭战神·雷", 6986: "殛灭战神·雷",
        6987: "殛灭战神·雷", 7433: "殛灭战神·雷",
    }
    fb_name = skin_fallback.get(race_id) or (
        "殛灭战神·雷" if ("殛战神女" in n or "殛灭战神" in n) else None
    )
    if fb_name and fb_name in pets:
        return pets[fb_name]
    if fb_name == "殛灭战神·雷":
        return dict(_LEI_FALLBACK_STATS)

    # 兜底读取 SWF 全灵初面板表（涵盖尚未录入 169 表的新灵初/皮肤）
    trial_db = load_trial_stats()
    t_entry = trial_db.get(str(race_id))
    if isinstance(t_entry, dict) and isinstance(t_entry.get("stats"), dict):
        st = t_entry["stats"]
        can_rid = str(t_entry.get("canonical_race_id", ""))
        can_entry = trial_db.get(can_rid) if can_rid else None
        can_official = lookup_client_race_record(int(can_rid)) if can_rid.isdigit() else None
        cname_t = _norm_pet_name(can_official.get("名称", "")) if can_official else ""
        cname_t = cname_t or (
            _norm_pet_name(can_entry.get("name", "")) if isinstance(can_entry, dict) else ""
        ) or _norm_pet_name(t_entry.get("name", name))
        patk = float(st.get("超物攻", 0.0))
        matk = float(st.get("超魔攻", 0.0))
        pdef = float(st.get("超物防", 0.0))
        mdef = float(st.get("超魔防", 0.0))
        return {
            "canonical_name": cname_t,
            "raw_name": t_entry.get("name", name),
            "role": str(t_entry.get("role") or (pets.get(cname_t, {}).get("role", "") if cname_t else "")),
            "hp": float(st.get("生命", 1_000_000.0)),
            "patk": patk,
            "pdef": pdef,
            "matk": matk,
            "mdef": mdef,
            "atk": max(patk, matk),
            "def_val": max(pdef, mdef),
            "speed": float(st.get("速度", 0.0)),
            "crit_rate": float(st.get("暴击率", 0.0)),
            "anti_crit_rate": float(st.get("防暴率", 0.0)),
            "hit_rate": float(st.get("命中率", 0.0)),
            "dodge_rate": float(st.get("闪避率", 0.0)),
            "pierce_rate": float(st.get("破击率", 0.0)),
            "block_rate": float(st.get("格挡率", 0.0)),
            "enhance_point": st.get("强化之力"),
            "resist_point": st.get("抵抗之力"),
            "is_low_build": False,
        }

    race_panel = _client_race_panel(race_id, official.get("名称", name) if official else name)
    if race_panel is not None:
        return race_panel
    return None


def _load_bwiki_max_fp() -> Dict[str, float]:
    global _MAX_FP_CACHE
    if _MAX_FP_CACHE is None:
        _MAX_FP_CACHE = {}
        if os.path.exists(BWIKI_SKILLS_PATH):
            with open(BWIKI_SKILLS_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            pets = data.get("pets", data) if isinstance(data, dict) else {}
            if isinstance(pets, dict):
                for pet_name, entry in pets.items():
                    if not isinstance(entry, dict):
                        continue
                    raw_fp = (entry.get("info") or {}).get("极限战斗力")
                    if raw_fp is not None:
                        m = re.search(r"\d+(?:\.\d+)?", str(raw_fp))
                        if m:
                            val = float(m.group(0))
                            _MAX_FP_CACHE[pet_name] = val
                            _MAX_FP_CACHE[_norm_pet_name(pet_name)] = val
    return _MAX_FP_CACHE


def lookup_max_fp(race_id: int, name: str) -> Optional[float]:
    """按皮肤 race_id/别名 -> 去前缀本体名 查找官方极限战斗力"""
    fp_map = _load_bwiki_max_fp()
    if not fp_map:
        return None
    n = _norm_pet_name(name)
    rid_alias = {
        7680: "至高王者·龙尊",
        6984: "殛灭战神·雷", 6985: "殛灭战神·雷", 6986: "殛灭战神·雷", 6987: "殛灭战神·雷", 7433: "殛灭战神·雷",
        6582: "无尽天命·我自不休", 6583: "无尽天命·我自不休",
        6847: "炎统焚寂·次元龙", 6848: "炎统焚寂·次元龙", 6849: "炎统焚寂·次元龙",
        6850: "炎统焚寂·次元龙", 6851: "炎统焚寂·次元龙", 6852: "炎统焚寂·次元龙",
        7606: "万血之冠·薇斯佩拉",
        7629: "万始归终·极",
        6877: "时朔天神·诺亚", 2947: "时朔天神·诺亚",
    }
    name_aliases = (
        ("绅士密令", "至高王者·龙尊"),
        ("殛战神女", "殛灭战神·雷"),
        ("殛灭战神", "殛灭战神·雷"),
        ("不休神女", "无尽天命·我自不休"),
        ("火次元", "炎统焚寂·次元龙"),
        ("月下玫瑰", "万血之冠·薇斯佩拉"),
        ("问道无生", "万始归终·极"),
        ("厨魂激燃", "时朔天神·诺亚"),
    )
    candidates: List[str] = []
    if race_id in rid_alias:
        candidates.append(rid_alias[race_id])
    for kw, target in name_aliases:
        if kw in n:
            candidates.append(target)
    candidates.extend([n, name])
    for key in candidates:
        if key in fp_map:
            return fp_map[key]
    return None


def load_skill_texts() -> Dict[str, Dict[str, Any]]:
    global _SKILL_CACHE
    if _SKILL_CACHE is None:
        if os.path.exists(SKILL_TEXT_PATH):
            with open(SKILL_TEXT_PATH, "r", encoding="utf-8") as f:
                _SKILL_CACHE = json.load(f).get("skills", {})
        else:
            _SKILL_CACHE = {}
    return _SKILL_CACHE


@dataclass
class ReplayBundle:
    path: str
    scene: str
    winner: int
    team0_units: List[Unit]
    team1_units: List[Unit]
    soul0: Optional[SoulState]
    soul1: Optional[SoulState]
    team0_speed: float
    team1_speed: float
    raw_br: Dict[str, Any]
    challenge: Optional[ChallengeRule] = None
    hero_skills: Dict[int, int] = field(default_factory=dict)  # 战报 players[0].hs
    applied_profile: Optional[Dict[str, Any]] = None


def _estimate_base_hp(raw_unit: Dict[str, Any], hero_count: int) -> float:
    """
    根据战报初始 maxHp 扣除已知超级英雄固定 +50000 血量加成，估算纯背包基础生命上限。
    实机战报已验证：昆吾/阿瑞斯/暗黑每有1个超级英雄技加 50000。
    """
    max_hp = float(raw_unit.get("maxHp", 1_000_000))
    deduct = hero_count * 50_000.0
    return max(1.0, max_hp - deduct)


def extract_reports(data: Any) -> List[Dict[str, Any]]:
    """Accept a raw report, response wrapper, replay export or export collection."""
    if isinstance(data, dict):
        if "or" in data and "fr" in data:
            return [data]
        if "br" in data:
            return extract_reports(data["br"])
        for key in ("reports", "records"):
            if key in data:
                return [r for item in data[key] for r in extract_reports(item)]
    raise ValueError("不支持的战报结构：需要 br、or/fr、reports 或 records")


def load_battle_from_replay(
    txt_path: str,
    report_index: int = 0,
    trial: bool = False,
    *,
    infer_trial_panels: bool = False,
    exact_report_index: bool = False,
) -> ReplayBundle:
    """读取战报构建 ReplayBundle。

    trial=True 时构建「试用角色专用」战斗：用 trial_all_lingchu_components.json
    的试用面板（swf_lingchu_set3）覆盖旧 pet_stats 表，并套用试用团队英雄光环。
    试用战报的 atk/破击/暴击/生命等面板与旧表不同，必须走这条路径才对得上伤害。
    infer_trial_panels=True 仅用于显式对照：保留常规判定，仅对开局阵容精确匹配的面板作推定。
    exact_report_index=True 按原始导出序号读取，不启用第 0 条战前快照的兼容替换。
    """
    if not os.path.exists(txt_path):
        alt_path = os.path.join(os.path.dirname(txt_path), "replays", os.path.basename(txt_path))
        if os.path.exists(alt_path):
            txt_path = alt_path
    with open(txt_path, "r", encoding="utf-8-sig") as f:
        reports = extract_reports(json.load(f))
    # 战前快照跳过：部分战报的 record 0 是「战前准备」帧（英雄加成尚未生效，
    # 总 maxHp 明显低于 record 1）。此时自动改用第一个战斗记录，否则血量偏低、
    # 行动数对不上（如回放33 阿瑞斯 4,234,463 → 应为 5,293,078）。
    if not exact_report_index and report_index == 0 and len(reports) > 1:
        def _total_maxhp(rep: Dict[str, Any]) -> float:
            try:
                return sum(
                    float(c.get("maxHp", 0))
                    for team in rep["or"]["team"]
                    for c in team["players"][0]["cts"]
                )
            except (KeyError, IndexError, TypeError):
                return 0.0
        if _total_maxhp(reports[0]) < _total_maxhp(reports[1]):
            report_index = 1
    br = reports[report_index]
    teams_units: Dict[int, List[Unit]] = {0: [], 1: []}
    souls: Dict[int, Optional[SoulState]] = {0: None, 1: None}
    speeds: Dict[int, float] = {0: 0.0, 1: 0.0}
    hero_skills: Dict[int, int] = {}

    skills_db = load_skill_texts()

    # 从首帧入场记录(orrt == 2)识别开局尚未进场的契约/召唤单位
    unentered_contract_keys: set[tuple[int, int]] = set()
    first_frames = br.get("fr") or []
    if first_frames and isinstance(first_frames[0], dict):
        for rec in first_frames[0].get("rl") or []:
            # 同一帧可能包含整场战斗。出手后的死亡/复生不属于开局快照。
            if rec.get("orrt", 1) == 1 and "cci" in rec and "si" in rec:
                break
            if rec.get("orrt") != 2:
                continue
            for tgt in rec.get("trl") or []:
                tn = tgt.get("tn") or {}
                if tn.get("ahp") == 0 and tn.get("avg") == 0:
                    tti = tgt.get("tti")
                    tci = tgt.get("tci")
                    if tti is not None and tci is not None:
                        unentered_contract_keys.add((int(tti), int(tci)))

    for team in br["or"]["team"]:
        tid = int(team["id"])
        player = team["players"][0]
        speeds[tid] = float(player.get("sp", 0))
        if int(player.get("hs") or 0) > 0:
            hero_skills[tid] = int(player["hs"])

        # 统计超级英雄技数量（raceId在技能库里含英雄技30xxxx的）
        hero_cnt = 0
        for c in player.get("cts", []):
            rid = int(c.get("raceId", 0))
            if f"30{rid}" in skills_db:
                hero_cnt += 1
        # 战报 players[0].hs 是当前生效的英雄技 id。皮肤/变体精灵的英雄技 id
        # 未必等于 30{raceId}（如 7260 无尽夏日·超神 → 307225 群星归寂），
        # 上述按 race 命中的启发式会漏判，导致整队缺失 +50000 面板 / 伤害提升25% /
        # 受伤降低20%。hs 非 0 时至少存在 1 个生效英雄技，补记 1。
        if hero_cnt == 0 and int(player.get("hs") or 0) > 0:
            hero_cnt = 1

        # BOSS（如乐蒂 id=1）通常不吃英雄技5w
        for c in player.get("cts", []):
            rid = int(c.get("raceId", 0))
            raw_name = c.get("name", f"pet_{rid}")
            max_hp = float(c.get("maxHp", 1_000_000))
            base_hp = max_hp if c.get("id") == 1 else _estimate_base_hp(c, hero_cnt)

            stats = lookup_pet_stats(rid, raw_name)
            flags: set[str] = set()
            if stats is not None:
                flags.add("stats_loaded")
                if stats.get("source") == "official_race_table":
                    flags.add("stats_race_table")
                est_atk = float(stats["atk"])
                est_def = float(stats["def_val"])
                if stats.get("is_low_build") and base_hp > float(stats["hp"]) * 2.0:
                    scale = min(100.0, base_hp / max(1.0, float(stats["hp"])))
                    est_atk *= scale
                    est_def *= scale
                    flags.add("stats_scaled")
                unit_kw: Dict[str, Any] = {
                    "atk": est_atk,
                    "def_val": est_def,
                    "role": str(stats.get("role", "")),
                    "patk": float(stats.get("patk", 0.0)) * (est_atk / max(1.0, float(stats["atk"]))),
                    "pdef": float(stats.get("pdef", 0.0)) * (est_def / max(1.0, float(stats["def_val"]))),
                    "matk": float(stats.get("matk", 0.0)) * (est_atk / max(1.0, float(stats["atk"]))),
                    "mdef": float(stats.get("mdef", 0.0)) * (est_def / max(1.0, float(stats["def_val"]))),
                    "speed": float(stats["speed"]),
                    "crit_rate": float(stats["crit_rate"]),
                    "anti_crit_rate": float(stats["anti_crit_rate"]),
                    "base_crit_rate": float(stats["crit_rate"]),
                    "base_anti_crit_rate": float(stats["anti_crit_rate"]),
                    "base_block_rate": float(stats["block_rate"]),
                    "hit_rate": float(stats["hit_rate"]),
                    "dodge_rate": float(stats["dodge_rate"]),
                    "pierce_rate": float(stats["pierce_rate"]),
                    "block_rate": float(stats["block_rate"]),
                    "hero_atk_boost": hero_cnt > 0,
                    "hero_dmg_red": hero_cnt > 0,
                    "from_replay": True,
                    "flags": flags,
                }
                if rid == 7356:
                    unit_kw["role"] = ""
                if stats.get("enhance_point") is not None:
                    unit_kw["enhance_point"] = float(stats["enhance_point"])
                if stats.get("resist_point") is not None:
                    rp = float(stats["resist_point"])
                    unit_kw["resist_point"] = rp
                    unit_kw["resist_base"] = rp
            else:
                # 未命中面板表时回退粗估
                unit_kw = {"atk": max(150_000.0, base_hp * 0.25), "from_replay": True, "flags": {"stats_missing"}}

            u = Unit(
                uid=int(c["id"]),
                race_id=rid,
                name=raw_name,
                team_id=tid,
                # 官方战报坐标 x=横排(0上/1中/2下), y=纵列(0前/1中/2后)，与引擎 (x=列, y=行) 转置对齐
                x=int(c.get("y", 0)),
                y=int(c.get("x", 0)),
                attr=str(c.get("attr", "27")),
                gender=str(c.get("gender") or c.get("sex") or ""),
                fight_power=lookup_max_fp(rid, raw_name) or (float(player.get("fp", 0)) / max(1, len(player.get("cts", [])))),
                is_contract=bool(c.get("ics", False)),
                is_envoy=bool(c.get("icr", False) and rid != 7356),
                has_summon_on_cast_starwheel=(
                    bool(c.get("ics", False))
                    and (tid, int(c["id"])) in unentered_contract_keys
                ),
                is_phantom=bool(c.get("ias", False)),
                base_hp_max=base_hp,
                hp_max=max_hp,
                hp=float(c.get("hp", max_hp)),
                # cts.shp is a lineup snapshot value, not the combat-entry state.
                # Official round records show the runtime shield as ashp; replay
                # snapshots with nonzero shp commonly enter combat at ashp=0.
                shield_att=0.0,
                vigour=int(c.get("vigour", 130)),
                skill_ids={key: int(value) for key, value in (
                    ("normal", c.get("nskill")),
                    ("super", str(c.get("uskills", "")).split(",")[0]))
                    if value is not None and str(value).isdigit() and int(value) > 0},
                initial_buff_ids=_parse_initial_buff_ids(c.get("bfs")),
                **unit_kw,
            )
            teams_units[tid].append(u)

        # 通用绑定神使(is_envoy / icr=True)到同格的非神使携神者
        owner_by_pos = {
            (u.x, u.y): u
            for u in teams_units[tid]
            if not u.is_envoy and not u.is_contract and not u.is_phantom
        }
        for u in teams_units[tid]:
            if u.is_envoy and u.envoy_owner_uid is None and (u.x, u.y) in owner_by_pos:
                u.envoy_owner_uid = owner_by_pos[(u.x, u.y)].uid

        ppbf = player.get("ppbf") or {}
        if ppbf:
            pbid = int(ppbf.get("pbid", 0))
            mp = int(ppbf.get("mp", 12))
            cp = int(ppbf.get("cp", 0))
            rule = get_resonance_rule(pbid, threshold=mp)
            # 查找通灵师实体 uid（按 pbid 对应 raceId 或队中通灵师）
            owner_uid = None
            for u in teams_units[tid]:
                if f"80{u.race_id}" in skills_db or (pbid % 10000 == u.race_id):
                    owner_uid = u.uid
                    break
            souls[tid] = SoulState(team_id=tid, rule=rule, points=cp, owner_uid=owner_uid)

    scene = br["or"].get("sn", "")
    challenge: Optional[ChallengeRule] = None
    if scene == "superbaihuround":
        elite_boss = next((u for u in teams_units[1] if u.uid == 1), None)
        has_ende_elite = any(
            u.uid == 1 and u.hp_max >= 100_000_000 and u.race_id in (166196, 166852, 166932)
            for u in teams_units[1]
        )
        has_big_elite = any(u.uid == 1 and u.hp_max >= 100_000_000 for u in teams_units[1])
        if has_ende_elite:
            is_shure = bool(
                elite_boss
                and (
                    elite_boss.race_id == 166932
                    or (elite_boss.hp_max >= 200_000_000 and "修尔" in elite_boss.name)
                )
            )
            challenge = make_screenshot_transform_challenge(
                elite_atk=SHURE_ELITE_ATK if is_shure else DEFAULT_ELITE_ATK,
                elite_pierce_rate=SHURE_ELITE_PIERCE_RATE if is_shure else None,
                transformed_attack_floor=is_shure,
            )
        elif has_big_elite:
            challenge = make_standard_elite_challenge("superbaihuround_elite", max_big_rounds=3)

    bundle = ReplayBundle(
        path=txt_path,
        scene=scene,
        winner=int(br.get("win", 0)),
        team0_units=teams_units[0],
        team1_units=teams_units[1],
        soul0=souls[0],
        soul1=souls[1],
        team0_speed=speeds[0],
        team1_speed=speeds[1],
        raw_br=br,
        challenge=challenge,
        hero_skills=hero_skills,
    )
    if trial:
        # 试用角色专用引擎：套用试用面板（swf_lingchu_set3）+ 试用团队英雄光环。
        from .profiles import apply_profile
        apply_profile(bundle, {
            "label": "试用角色专用引擎：trial_all_lingchu 面板 + 试用英雄光环",
            "stats_source": "swf_lingchu_set3",
            "duola_rules": "local_legacy",
            "trial_damage_pool": True,
        })
    elif infer_trial_panels:
        from .trial_stats import apply_matching_replay_defaults
        apply_matching_replay_defaults(bundle, lookup_pet_stats)
    return bundle

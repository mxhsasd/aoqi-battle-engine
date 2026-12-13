# -*- coding: utf-8 -*-
"""工作台核心业务层：Web API 与 CLI 共用的唯一入口。

职责：
  1. 精灵库（pet_stats + trial 组建）检索；
  2. 战报列表 / 加载 / 官方 vs 引擎逐行动对比；
  3. 九宫格摆阵 + 多 seed 胜率模拟；
  4. 自动破阵：后台线程池异步搜索，可轮询进度与实时 Top-5。

所有战斗相关调用都走既有模块：
  engine.data_loader / engine.replay_compare / engine.runner
  tools.solve_challenge / tools.solve_pvp
本文件不含任何数值与结算公式。
"""
from __future__ import annotations

import glob
import json
import os
import random
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine import replay_compare as RC
from engine.data_loader import (
    extract_reports,
    load_battle_from_replay,
    load_pet_stats,
)
from engine.models import Unit
from engine.runner import BattleEngine, LONGZUN_AWAKENING_FP, LONGZUN_AWAKENING_RID_FP
from tools.solve_challenge import (
    CORE_HEROES,
    CORE_RESONATORS,
    SLOTS_9,
    _get_swf_trial_builds,
    assign_heuristic_slots,
    build_player_side,
    check_hero_skill_condition,
    resolve_race_map,
)
from tools.solve_pvp import (
    ALL_LINGCHU_RESONATORS,
    PVP_ENEMY_LINEUP,
    _apply_verified_multipliers,
    load_real_pvp_enemy_data,
)

# ---------------------------------------------------------------- 常量
DEFAULT_REPLAY_DIRS: Tuple[str, ...] = (
    "F:/奥奇传说/replays",
    "F:/奥奇传说",
    "C:/keqi/config64/brush",
)
REPLAY_GLOBS: Tuple[str, ...] = ("战斗回放*.json", "战斗回放*.txt")
DEFAULT_BASE_SEED = 42
SOLVE_MAX_WORKERS = 4
SIM_MAX_WORKERS = 4
MAX_SIM_SEEDS = 60

PET_DB = {}
CNAME_TO_RID: Dict[str, int] = {}
SWF_BUILDS: Dict[str, Dict[str, Any]] = {}
_LIB_LOCK = threading.Lock()

_ENGINE_CACHE: Dict[Tuple[str, Any], Tuple[float, Any]] = {}
_CACHE_LOCK = threading.Lock()


# ---------------------------------------------------------------- 初始化
def ensure_library() -> None:
    """惰性加载精灵库（进程内只做一次）。"""
    if PET_DB:
        return
    with _LIB_LOCK:
        if PET_DB:
            return
        db = load_pet_stats()
        PET_DB.update(db)
        CNAME_TO_RID.update(resolve_race_map(db["pets"], db["by_race_id"]))
        try:
            SWF_BUILDS.update(_get_swf_trial_builds())
        except Exception:  # trial 组建缺失时退化为空表
            SWF_BUILDS.clear()


def _pets() -> Dict[str, Dict[str, Any]]:
    ensure_library()
    return PET_DB["pets"]


# ---------------------------------------------------------------- 战报
def list_replays(dirs: Sequence[str] = DEFAULT_REPLAY_DIRS) -> List[Dict[str, Any]]:
    """扫描战报文件，返回 [{path,name,dir,size,mtime,report_count}]。"""
    seen: Dict[str, Dict[str, Any]] = {}
    for d in dirs:
        if not d or not os.path.isdir(d):
            continue
        for pattern in REPLAY_GLOBS:
            for path in glob.glob(os.path.join(d, pattern)):
                key = os.path.abspath(path)
                if key in seen:
                    continue
                try:
                    stat = os.stat(path)
                except OSError:
                    continue
                entry = {
                    "path": path,
                    "name": os.path.basename(path),
                    "dir": d,
                    "size": int(stat.st_size),
                    "mtime": int(stat.st_mtime),
                    "report_count": _count_reports(path),
                }
                seen[key] = entry
    items = list(seen.values())
    items.sort(key=lambda it: (it["dir"], it["name"]))
    return items


def _count_reports(path: str) -> int:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return len(extract_reports(data))
    except Exception:
        return 0


def _load_bundle(path: str, report_index: int, trial: bool = False):
    bundle = load_battle_from_replay(path, int(report_index), trial=trial)
    with _CACHE_LOCK:
        _ENGINE_CACHE.clear()
    return bundle


# ---------------------------------------------------------------- 精灵库
def list_pets(
    query: str = "",
    *,
    attr: str = "",
    role: str = "",
    only_handler: bool = False,
    limit: int = 400,
) -> List[Dict[str, Any]]:
    """精灵库检索。返回可布阵用的最小字段集。"""
    pets = _pets()
    from engine.skills.registry import DEFAULT_HANDLER, get_handler_for_unit

    q = (query or "").strip()
    out: List[Dict[str, Any]] = []
    for name, st in pets.items():
        if attr and str(st.get("attr", "")) != attr:
            continue
        if role and role not in str(st.get("role", "")):
            continue
        if q and q not in name and q not in str(st.get("canonical_name", "")):
            continue
        if only_handler and get_handler_for_unit(0, name) is DEFAULT_HANDLER:
            continue
        out.append(
            {
                "name": name,
                "race_id": int(CNAME_TO_RID.get(name, 0)),
                "attr": st.get("attr", ""),
                "role": st.get("role", ""),
                "hp": _num(st.get("hp")),
                "atk": _num(st.get("atk")),
                "def_val": _num(st.get("def_val")),
                "speed": _num(st.get("speed")),
                "is_low_build": bool(st.get("is_low_build")),
                "in_trial": str(CNAME_TO_RID.get(name, "")) in SWF_BUILDS,
            }
        )
    out.sort(key=lambda it: (-it["atk"], it["name"]))
    return out[: int(limit)]


def _num(v: Any) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def pet_facets() -> Dict[str, List[str]]:
    pets = _pets()
    attrs = sorted({str(st.get("attr", "")) for st in pets.values() if st.get("attr")})
    roles = sorted({str(st.get("role", "")) for st in pets.values() if st.get("role")})
    return {"attrs": attrs, "roles": roles, "count": len(pets)}


def suggest_pool(limit: int = 30) -> List[str]:
    """默认「常用高战/灵初池」：非低配 + 有专用 handler，按 atk 排序。"""
    from engine.skills.registry import DEFAULT_HANDLER, get_handler_for_unit

    pets = _pets()
    names = [
        cn
        for cn, st in pets.items()
        if not st.get("is_low_build") and get_handler_for_unit(0, cn) is not DEFAULT_HANDLER
    ]
    names.sort(key=lambda cn: -_num(pets[cn].get("atk")))
    return names[: int(limit)]


# ---------------------------------------------------------------- 九宫格
def _grid_payload(units: Sequence[Unit], team_id: int) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for u in units:
        rows.append(
            {
                "uid": int(u.uid),
                "name": u.name,
                "race_id": int(u.race_id),
                "team_id": int(team_id),
                "x": int(u.x),
                "y": int(u.y),
                "hp": _num(u.hp),
                "hp_max": _num(u.hp_max),
                "atk": _num(u.atk),
                "speed": _num(u.speed),
                "vigour": _num(u.vigour),
                "is_envoy": bool(getattr(u, "is_envoy", False)),
                "is_contract": bool(getattr(u, "is_contract", False)),
                "flags": sorted(str(f) for f in u.flags),
            }
        )
    return rows


# ---------------------------------------------------------------- 战报对比
def compare_replay(
    path: str,
    report_index: int = 0,
    seed: Optional[int] = None,
    *,
    trial: bool = False,
) -> Dict[str, Any]:
    """官方 vs 引擎逐行动对比。"""
    seed_used = DEFAULT_BASE_SEED if seed is None else int(seed)
    bundle = _load_bundle(path, report_index, trial=trial)
    res = RC.compare_bundle(bundle, seed_used, None)
    if not isinstance(res, dict):
        res = {"official_trace": getattr(res, "official_trace", []) or [],
               "engine_trace": getattr(res, "engine_trace", []) or []}

    official_trace = list(res.get("official_trace") or [])
    engine_trace = list(res.get("engine_trace") or [])
    n = max(len(official_trace), len(engine_trace))
    timeline: List[Dict[str, Any]] = []
    first_div = None
    for i in range(n):
        off = official_trace[i] if i < len(official_trace) else None
        eng = engine_trace[i] if i < len(engine_trace) else None
        row = {
            "index": i,
            "official": _trace_row(off),
            "engine": _trace_row(eng),
            "divergent": _row_differs(off, eng),
            "same_skill": bool(
                off and eng and off.get("skill_id") == eng.get("skill_id")
                and off.get("actor") == eng.get("actor")
            ),
        }
        if row["divergent"] and first_div is None:
            first_div = i
        timeline.append(row)

    fd = res.get("first_divergence")
    return {
        "path": path,
        "report_index": int(report_index),
        "seed": seed_used,
        "trial": bool(trial),
        "winner_matches": bool(res.get("winner_matches", False)),
        "official_winner": res.get("official_winner"),
        "engine_winner": res.get("engine_winner"),
        "first_divergence": fd,
        "first_divergent_action": first_div,
        "profile": res.get("profile") or {},
        "stats_provenance": res.get("stats_provenance", ""),
        "missing_stats": res.get("missing_stats") or [],
        "coverage": dict(res.get("coverage") or {}),
        "team0": _grid_payload(bundle.team0_units, 0),
        "team1": _grid_payload(bundle.team1_units, 1),
        "scene": res.get("scene") or getattr(bundle, "scene", "") or "",
        "report_count": _count_reports(path),
        "timeline": timeline,
        "action_count": {"official": len(official_trace), "engine": len(engine_trace)},
    }


def _row_differs(off: Any, eng: Any) -> bool:
    """逐行动差异判定。

    官方帧只记录「本回合受到伤害的单位」的 state_after（是局部快照），
    引擎 trace 是全量快照 + 额外的 effect_log 字段。因此只有以下三类算差异：
      1. skill_id / actor 不同（行动者或技能不同）；
      2. targets 的 key 序列或 hp_damage / shield_damage / crit / block / hit 不同；
      3. 官方记录到的单位 hp / vigour 与引擎值不同。
    只在引擎侧出现的单位不参与判定（官方没记 = 无信息）。
    """
    if off is None or eng is None:
        return off is not eng
    if off.get("skill_id") != eng.get("skill_id"):
        return True
    if off.get("actor") != eng.get("actor"):
        return True
    if _target_keys(off) != _target_keys(eng):
        return True
    if _target_numbers(off) != _target_numbers(eng):
        return True
    so = off.get("state_after") or {}
    se = eng.get("state_after") or {}
    for key, ov in so.items():
        ev = se.get(key)
        if not isinstance(ov, dict) or not isinstance(ev, dict):
            continue
        for field in ("hp", "vigour"):
            if field in ov and field in ev:
                if round(float(ov[field]), 2) != round(float(ev[field]), 2):
                    return True
    return False


def _target_keys(trace: Dict[str, Any]) -> List[str]:
    out = []
    for t in trace.get("targets") or []:
        if isinstance(t, dict):
            out.append(str(t.get("key", "")))
        else:
            out.append(str(t))
    return out


def _target_numbers(trace: Dict[str, Any]) -> List[Tuple[Any, ...]]:
    out = []
    for t in trace.get("targets") or []:
        if not isinstance(t, dict):
            out.append((str(t),))
            continue
        out.append(
            tuple(
                round(float(t.get(f) or 0.0), 2) if isinstance(t.get(f), (int, float)) else t.get(f)
                for f in ("hp_damage", "shield_damage")
            )
            + (bool(t.get("crit")), bool(t.get("block")), bool(t.get("hit")))
        )
    return out


def _trace_row(trace: Any) -> Optional[Dict[str, Any]]:
    if trace is None:
        return None
    if isinstance(trace, dict):
        return trace
    out: Dict[str, Any] = {}
    for key in (
        "skill_id",
        "actor",
        "targets",
        "effect_fields",
        "state_after",
        "location",
        "hits",
        "team_id",
    ):
        if hasattr(trace, key):
            val = getattr(trace, key)
            out[key] = val
    return out


# ---------------------------------------------------------------- 九宫格模拟
def _normalize_lineup(lineup: Any) -> List[Tuple[str, Tuple[int, int]]]:
    """接受 [{"name","x","y"}...] 或 [{"cname","slot":[x,y]}...] 或 [[name,x,y]]。"""
    pets = _pets()
    out: List[Tuple[str, Tuple[int, int]]] = []
    seen_slots = set()
    seen_names = set()
    for item in lineup or []:
        if isinstance(item, dict):
            name = str(item.get("name") or item.get("cname") or "").strip()
            x = item.get("x")
            y = item.get("y")
            slot = item.get("slot")
            if slot is not None and len(slot) == 2:
                x, y = slot[0], slot[1]
        elif isinstance(item, (list, tuple)) and len(item) >= 3:
            name, x, y = str(item[0]), item[1], item[2]
        else:
            continue
        if not name or name not in pets:
            continue
        try:
            x, y = int(x), int(y)
        except (TypeError, ValueError):
            continue
        if (x, y) not in SLOTS_9 or (x, y) in seen_slots:
            continue
        if name in seen_names:
            continue
        seen_slots.add((x, y))
        seen_names.add(name)
        out.append((name, (x, y)))
    return out


def _enemy_side_from_replay(
    path: Optional[str], report_index: Optional[int], *, trial: bool = False
):
    """从战报一键导入敌阵（team1）。"""
    if not path:
        return None
    bundle = _load_bundle(path, int(report_index or 0), trial=trial)
    team = bundle.team1_units
    speed = bundle.team1_speed
    soul = bundle.soul1
    import copy

    return copy.deepcopy(team), copy.deepcopy(soul), speed


def _resolve_hero_skill_id(
    lineup: Optional[Sequence[Tuple[str, Tuple[int, int]]]],
    pets: Dict[str, Dict[str, Any]],
) -> Optional[int]:
    """优先选择满足条件的英雄技；条件结算由战斗引擎按实时单位属性处理。"""
    if not lineup:
        return None
    valid = [(cn, pos) for cn, pos in lineup if cn in pets]
    if not valid:
        return None
    hero_cn = check_hero_skill_condition(valid, pets)
    if not hero_cn:
        hero_cn = next(
            (
                cn
                for cn, _ in valid
                if "超级英雄" in str(pets[cn].get("role", ""))
                or "元素英雄" in str(pets[cn].get("role", ""))
            ),
            None,
        )
    if not hero_cn:
        return None
    rid = int(CNAME_TO_RID.get(hero_cn, 0) or 0)
    return (300000 + rid) if rid > 0 else None


def _apply_trial_rules(
    units: Sequence[Unit],
    hero_skill_id: Optional[int],
) -> None:
    """在 trial=True 下对齐 replay_compare 的试用减伤池与试用英雄光环。"""
    has_lingchu_hero = hero_skill_id is not None and 300000 <= int(hero_skill_id) < 400000
    for u in units:
        if hasattr(u, "atk_boost"):
            u.atk_boost = 0.0
        flags = getattr(u, "flags", None)
        if flags is None:
            continue
        flags.add("trial_damage_pool")
        if not has_lingchu_hero:
            continue
        if "trial_hero_aura_applied" in flags or "trial_hero_306486_applied" in flags:
            continue
        for field in ("patk", "matk", "pdef", "mdef"):
            setattr(u, field, getattr(u, field) + 50000)
        u.atk = max(u.patk, u.matk)
        u.def_val = max(u.pdef, u.mdef)
        u.hero_atk_boost = True
        u.hero_dmg_red = True
        flags.add("trial_hero_aura_applied")


def _default_enemy(*, trial: bool = False):
    pets = _pets()
    return load_real_pvp_enemy_data(pets, CNAME_TO_RID, trial=trial)


def _is_longzun_awakening(cn: str) -> bool:
    return (
        cn in LONGZUN_AWAKENING_FP
        or CNAME_TO_RID.get(cn, 0) in LONGZUN_AWAKENING_RID_FP
        or "龙尊" in cn
        or "断界终湮" in cn
        or "初启神源" in cn
        or "我自不休" in cn
    )


def _is_resonator(cn: str, pets: Dict[str, Any]) -> bool:
    return cn in ALL_LINGCHU_RESONATORS or "通灵" in str(pets.get(cn, {}).get("role", ""))


def _play_one(
    lineup: Sequence[Tuple[str, Tuple[int, int]]],
    seed: int,
    enemy_path: Optional[str],
    enemy_index: Optional[int],
    *,
    enemy_lineup: Optional[Sequence[Tuple[str, Tuple[int, int]]]] = None,
    trial: bool = False,
    collect_log: bool = False,
) -> Dict[str, Any]:
    """跑一局。返回 winner / rounds / 剩余血量 / 可选日志。"""
    pets = _pets()
    use_full_stars = bool(enemy_lineup) and not trial
    with _LIB_LOCK:
        u0, s0 = build_player_side(
            list(lineup),
            pets,
            CNAME_TO_RID,
            full_stars=use_full_stars,
            bogaqiu_book=("书灵:阿特拉斯" if use_full_stars else None),
            use_swf_trial=trial,
        )
    if not trial:
        for u in u0:
            u.vigour = 0 if u.race_id == 7356 else 50 if "万灵神冕·究" in u.name else 130
    _apply_verified_multipliers(u0)

    hero_skills: Dict[int, int] = {}
    hs0 = _resolve_hero_skill_id(lineup, pets)
    if hs0 is not None:
        hero_skills[0] = hs0

    if enemy_lineup:
        enemy = _build_enemy_from_lineup(enemy_lineup, trial=trial)
        hs1 = _resolve_hero_skill_id(enemy_lineup, pets)
        if hs1 is not None:
            hero_skills[1] = hs1
    elif enemy_path:
        enemy = _enemy_side_from_replay(enemy_path, enemy_index, trial=trial)
        bundle = _load_bundle(enemy_path, int(enemy_index or 0), trial=trial)
        if 1 in bundle.hero_skills:
            hero_skills[1] = int(bundle.hero_skills[1])
    else:
        enemy = _default_enemy(trial=trial)
    if enemy is None or not enemy[0]:
        enemy = _default_enemy(trial=trial)
    if len(enemy) > 3 and 1 in enemy[3]:
        hero_skills[1] = int(enemy[3][1])
    u1, s1, spd1 = enemy[:3]

    if trial:
        _apply_trial_rules(u0, hero_skills.get(0))
        _apply_trial_rules(u1, hero_skills.get(1))

    team0_speed = sum(
        float(getattr(u, "speed", 0.0) or 0.0)
        for u in u0
        if not getattr(u, "is_contract", False)
        and not getattr(u, "is_envoy", False)
        and getattr(u, "race_id", 0) != 7356
        and not getattr(u, "is_summon", False)
    )

    eng = BattleEngine(
        u0,
        u1,
        s0,
        s1,
        team0_speed=team0_speed,
        team1_speed=spd1,
        challenge=None,
        hero_skills=hero_skills,
        rng=random.Random(int(seed)),
        duola_rules="local_legacy",
    )
    log = eng.run()
    hp0 = sum(max(0.0, u.hp) for u in u0)
    hp1 = sum(max(0.0, u.hp) for u in u1)
    alive0 = sum(1 for u in u0 if u.hp > 0)
    alive1 = sum(1 for u in u1 if u.hp > 0)
    row = {
        "seed": int(seed),
        "winner": int(getattr(log, "winner", -1)),
        "rounds": int(getattr(log, "big_rounds_played", 0)),
        "first_team": int(getattr(log, "first_team", 0)),
        "team0_hp_left": round(hp0),
        "team1_hp_left": round(hp1),
        "team0_alive": alive0,
        "team1_alive": alive1,
        "steps": len(getattr(log, "steps", []) or []),
    }
    if collect_log:
        row["log"] = _step_log(log, u0, u1)
    return row


def _step_log(log: Any, u0: Sequence[Unit], u1: Sequence[Unit]) -> List[Dict[str, Any]]:
    name_map = {int(u.uid): u.name for u in list(u0) + list(u1)}
    out: List[Dict[str, Any]] = []
    for st in getattr(log, "steps", []) or []:
        hits = []
        for h in getattr(st, "hits", []) or []:
            if isinstance(h, dict):
                hits.append(h)
                continue
            hits.append(
                {
                    "target": getattr(h, "target_uid", None),
                    "target_name": name_map.get(int(getattr(h, "target_uid", -1) or -1), ""),
                    "to_hp": round(_num(getattr(h, "to_hp", 0.0))),
                    "to_shield": round(_num(getattr(h, "to_shield", 0.0))),
                    "crit": bool(getattr(h, "is_crit", False)),
                    "block": bool(getattr(h, "is_block", False)),
                    "dodged": bool(getattr(h, "dodged", False)),
                    "immune": bool(getattr(h, "immune", False)),
                    "kind": str(getattr(h, "kind", "")),
                }
            )
        out.append(
            {
                "big_round": int(getattr(st, "big_round", 0)),
                "team_id": int(getattr(st, "team_id", 0)),
                "actor": int(getattr(st, "actor_uid", 0)),
                "actor_name": getattr(st, "actor_name", "") or name_map.get(int(getattr(st, "actor_uid", 0)), ""),
                "skill_id": getattr(st, "skill_id", None),
                "is_super": bool(getattr(st, "is_super", False)),
                "notes": list(getattr(st, "notes", []) or []),
                "hits": hits,
            }
        )
    return out


def simulate(
    lineup: Any,
    *,
    seeds: int = 1,
    base_seed: int = DEFAULT_BASE_SEED,
    enemy_lineup: Any = None,
    enemy_replay: Optional[str] = None,
    enemy_report_index: Optional[int] = None,
    detail_seed: Optional[int] = None,
    trial: bool = False,
) -> Dict[str, Any]:
    """九宫格多 seed 胜率模拟。enemy_lineup 为空时用官方 PVP 满配敌阵。"""
    seed_n = max(1, min(MAX_SIM_SEEDS, int(seeds or 1)))
    seed_list = [int(base_seed) + i for i in range(seed_n)]
    player = _normalize_lineup(lineup)
    if not player:
        raise ValueError("己方阵容为空或名字不在精灵库中")

    enemy_norm = _normalize_lineup(enemy_lineup) if enemy_lineup else []
    if enemy_norm:
        enemy_path, enemy_idx = None, None
    else:
        enemy_path, enemy_idx = enemy_replay, enemy_report_index

    def play(seed: int, *, collect_log: bool = False):
        return _play_one(
            player,
            seed,
            enemy_path,
            enemy_idx,
            enemy_lineup=enemy_norm or None,
            trial=trial,
            collect_log=collect_log,
        )

    if seed_n == 1:
        rows = [play(seed_list[0], collect_log=True)]
    else:
        with ThreadPoolExecutor(max_workers=min(SIM_MAX_WORKERS, seed_n)) as pool:
            rows = list(pool.map(play, seed_list))

    wins = sum(1 for r in rows if r["winner"] == 0)
    rounds = [r["rounds"] for r in rows if r["rounds"] > 0]
    # 详情局：始终给一局带逐行动日志的完整战报，便于前端展开单局
    detail_seed_used = seed_list[0] if detail_seed is None else int(detail_seed)
    detail = play(detail_seed_used, collect_log=True)
    for row in rows:
        if row["seed"] == detail_seed_used:
            row.pop("log", None)

    return {
        "player_lineup": [{"name": n, "x": s[0], "y": s[1]} for n, s in player],
        "enemy_source": "lineup" if enemy_norm else ("replay" if enemy_path else "default"),
        "trial": bool(trial),
        "seeds": seed_list,
        "games": rows,
        "win_rate": round(wins / float(len(rows)), 4),
        "wins": wins,
        "losses": len(rows) - wins,
        "avg_rounds": round(sum(rounds) / float(len(rounds)), 2) if rounds else 0.0,
        "detail": detail,
    }


# ---------------------------------------------------------------- 自动破阵
_JOBS: Dict[str, Dict[str, Any]] = {}
_JOB_LOCK = threading.Lock()
_JOB_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="solve")


def _job_new(payload: Dict[str, Any]) -> str:
    job_id = uuid.uuid4().hex[:12]
    with _JOB_LOCK:
        _JOBS[job_id] = {
            "job_id": job_id,
            "status": "queued",
            "trial": bool(payload.get("trial", False)),
            "progress": 0.0,
            "evaluated": 0,
            "budget": int(payload.get("iterations", 60)),
            "elapsed": 0.0,
            "top": [],
            "error": None,
            "created_at": time.time(),
            "payload": payload,
            "cancelled": False,
        }
    return job_id


def solve_start(
    *,
    enemy_lineup: Any = None,
    enemy_replay: Optional[str] = None,
    enemy_report_index: Optional[int] = None,
    pool: Optional[Sequence[str]] = None,
    exclude: Optional[Sequence[str]] = None,
    iterations: int = 60,
    time_limit: float = 120.0,
    verify_seeds: int = 5,
    search_seeds: int = 2,
    base_seed: int = DEFAULT_BASE_SEED,
    trial: bool = False,
) -> Dict[str, Any]:
    """启动异步破阵搜索，立即返回 job_id。"""
    payload = {
        "enemy_lineup": enemy_lineup or [],
        "enemy_replay": enemy_replay,
        "enemy_report_index": enemy_report_index,
        "pool": list(pool or []),
        "exclude": list(exclude or []),
        "iterations": max(1, int(iterations)),
        "time_limit": max(1.0, float(time_limit)),
        "verify_seeds": max(1, min(30, int(verify_seeds))),
        "search_seeds": max(1, min(10, int(search_seeds))),
        "base_seed": int(base_seed),
        "trial": bool(trial),
    }
    job_id = _job_new(payload)
    _JOB_POOL.submit(_solve_worker, job_id)
    return {"job_id": job_id}


def solve_cancel(job_id: str) -> Dict[str, Any]:
    with _JOB_LOCK:
        job = _JOBS.get(job_id)
        if job is None:
            return {"ok": False, "error": "job_not_found"}
        job["cancelled"] = True
    return {"ok": True, "job_id": job_id}


def solve_status(job_id: str) -> Dict[str, Any]:
    with _JOB_LOCK:
        job = _JOBS.get(job_id)
        if job is None:
            return {"ok": False, "error": "job_not_found"}
        view = {
            k: v
            for k, v in job.items()
            if k not in ("payload", "cancelled")
        }
    view["ok"] = True
    return view


def _solve_worker(job_id: str) -> None:
    def patch(**kw):
        with _JOB_LOCK:
            if job_id in _JOBS:
                _JOBS[job_id].update(kw)

    try:
        with _JOB_LOCK:
            payload = dict(_JOBS[job_id]["payload"])
        patch(status="running")
        started = time.time()
        pets = _pets()

        enemy_norm = _normalize_lineup(payload["enemy_lineup"])
        if enemy_norm:
            enemy_arg = (None, None)
        else:
            enemy_arg = (payload["enemy_replay"], payload["enemy_report_index"])

        all_names = [
            cn
            for cn, st in pets.items()
            if not st.get("is_low_build")
        ]
        pool_names = [c for c in (payload["pool"] or []) if c in pets] or all_names
        excluded = set(payload["exclude"] or [])
        pool_names = [c for c in pool_names if c not in excluded]
        if len(pool_names) < 1:
            raise ValueError("可选精灵池为空（检查勾选与排除）")

        rng = random.Random(payload["base_seed"])
        iterations = payload["iterations"]
        time_limit = payload["time_limit"]
        search_seeds = payload["search_seeds"]
        verify_seeds = payload["verify_seeds"]

        ranked: List[Tuple[Tuple[float, float], Dict[str, Any]]] = []
        evaluated = 0
        for i in range(iterations):
            with _JOB_LOCK:
                if _JOBS.get(job_id, {}).get("cancelled"):
                    patch(status="cancelled", elapsed=round(time.time() - started, 2))
                    return
            if time.time() - started > time_limit:
                break
            size = rng.choice((3, 4, 5, 6))
            size = min(size, len(pool_names))
            chosen: List[str] = []
            lz_cnt = 0
            res_cnt = 0
            for cn in rng.sample(pool_names, len(pool_names)):
                if _is_longzun_awakening(cn):
                    if lz_cnt >= 2:
                        continue
                    lz_cnt += 1
                if _is_resonator(cn, pets):
                    if res_cnt >= 1:
                        continue
                    res_cnt += 1
                chosen.append(cn)
                if len(chosen) >= size:
                    break
            if not chosen:
                continue
            lineup = assign_heuristic_slots(chosen, pets, rng)
            if not lineup:
                continue
            wr_seed = [payload["base_seed"] + 1000 + s for s in range(search_seeds)]
            try:
                verdicts = [
                    _play_one(
                        lineup,
                        sd,
                        *enemy_arg,
                        enemy_lineup=enemy_norm or None,
                        trial=payload["trial"],
                    )
                    for sd in wr_seed
                ]
            except Exception:
                continue
            evaluated += 1
            wins = sum(1 for v in verdicts if v["winner"] == 0)
            rem = sum(v["team1_hp_left"] for v in verdicts) / float(len(verdicts))
            key = (wins / float(len(verdicts)), -rem)
            ranked.append(
                (
                    key,
                    {
                        "lineup": [{"name": n, "x": s[0], "y": s[1]} for n, s in lineup],
                        "search_win_rate": round(key[0], 4),
                        "enemy_hp_left": round(rem),
                        "enemy_alive": round(
                            sum(v["team1_alive"] for v in verdicts) / float(len(verdicts)), 2
                        ),
                    },
                )
            )
            if evaluated % 5 == 0 or i == iterations - 1:
                top = sorted(ranked, key=lambda kv: kv[0], reverse=True)[:5]
                patch(
                    evaluated=evaluated,
                    progress=round(min(1.0, (i + 1) / float(iterations)), 4),
                    elapsed=round(time.time() - started, 2),
                    top=[dict(t[1]) for t in top],
                )

        ranked.sort(key=lambda kv: kv[0], reverse=True)
        final: List[Dict[str, Any]] = []
        for key, cand in ranked[:5]:
            vseeds = [payload["base_seed"] + 2000 + s for s in range(verify_seeds)]
            # _play_one 只接受 (name, (x, y)) 元组序列；必须在复验之前构造
            lineup_again = [
                (item["name"], (int(item["x"]), int(item["y"])))
                for item in cand["lineup"]
            ]
            vs = []
            for sd in vseeds:
                try:
                    vs.append(
                        _play_one(
                            lineup_again,
                            sd,
                            *enemy_arg,
                            enemy_lineup=enemy_norm or None,
                            trial=payload["trial"],
                        )
                    )
                except Exception as exc:  # 单局失败不丢弃整条候选
                    vs.append(
                        {
                            "winner": -1,
                            "team1_hp_left": 0,
                            "team1_alive": 0,
                            "error": f"{type(exc).__name__}: {exc}",
                        }
                    )
            wins = sum(1 for v in vs if v["winner"] == 0)
            cand = dict(cand)
            cand["verify_errors_msgs"] = [v["error"] for v in vs if v.get("error")]
            cand["verify_seeds"] = vseeds
            cand["verify_win_rate"] = round(wins / float(len(vs)), 4) if vs else 0.0
            cand["verify_games"] = len(vs)
            cand["verify_errors"] = sum(1 for v in vs if v.get("error"))
            final.append(cand)
        final.sort(key=lambda c: (-c.get("verify_win_rate", 0.0), c.get("enemy_hp_left", 0)))
        patch(
            status="done",
            progress=1.0,
            evaluated=evaluated,
            elapsed=round(time.time() - started, 2),
            top=final,
        )
    except Exception as exc:  # 后台任务不能静默
        patch(status="error", error=f"{type(exc).__name__}: {exc}")


def _build_enemy_from_lineup(
    lineup: Sequence[Tuple[str, Tuple[int, int]]], *, trial: bool = False
):
    pets = _pets()
    with _LIB_LOCK:
        units, soul = build_player_side(
            list(lineup),
            pets,
            CNAME_TO_RID,
            full_stars=not trial,
            bogaqiu_book=None,
            use_swf_trial=trial,
        )
    for u in units:
        u.uid += 100
        u.team_id = 1
        if getattr(u, "envoy_owner_uid", None) is not None:
            u.envoy_owner_uid += 100
        if u.race_id == 7356:
            u.vigour = 0
        elif not trial:
            u.vigour = 50 if "万灵神冕·究" in u.name else 130
    if soul is not None:
        soul.team_id = 1
        soul.owner_uid += 100
    _apply_verified_multipliers(units)
    return units, soul, None


# ---------------------------------------------------------------- 顶层面板
def overview() -> Dict[str, Any]:
    pets = pet_facets()
    replays = list_replays()
    return {
        "pet_count": pets["count"],
        "attrs": pets["attrs"],
        "roles": pets["roles"],
        "replay_count": len(replays),
        "replay_dirs": [d for d in DEFAULT_REPLAY_DIRS],
        "default_enemy": [{"name": n, "x": s[0], "y": s[1]} for n, s in PVP_ENEMY_LINEUP],
        "core_heroes": list(CORE_HEROES),
        "core_resonators": list(CORE_RESONATORS),
        "slots": [[x, y] for (x, y) in SLOTS_9],
    }


def replay_detail(path: str, report_index: int = 0, *, trial: bool = False) -> Dict[str, Any]:
    bundle = _load_bundle(path, report_index, trial=trial)
    return {
        "path": path,
        "report_index": int(report_index),
        "report_count": _count_reports(path),
        "scene": getattr(bundle, "scene", "") or "",
        "official_winner": getattr(bundle, "winner", None),
        "team0": _grid_payload(bundle.team0_units, 0),
        "team1": _grid_payload(bundle.team1_units, 1),
    }
